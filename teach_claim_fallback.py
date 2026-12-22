"""One-use fallback for an exact, replayed free daily reward.

Adapters call this only at their explicit no-collect-dispatched boundary, in
their ordinary signed-in browser. It never navigates or performs a retry.
"""
import hashlib
import json
import re
from time import monotonic, sleep, time, time_ns
from uuid import uuid4

from claim_engine import evaluate, replay, validate_profile
from teach_capture import READ_VISIBLE, _browser_url, catalog_rows, safe_page, sanitize
from teach_adapter_policy import allows


ELIGIBLE = ("reelzappy", "sportzino", "zula", "americanluck", "funrize", "cashoomo", "realprize", "lonestar")
RUN_ID = re.compile(r"([0-9]{19})-[a-f0-9]{32}\Z")
FREE = re.compile(r"^(?:collect|claim)(?: (?:my|your|the))?(?: (?:free|daily))*"
                  r"(?: (?:bonus|reward|prize|coins))?(?: now)?$")
DAILY = re.compile(r"\b(?:daily (?:check[ -]?in|login|bonus|reward|prize|gift|free coins)|"
                   r"free daily (?:coins|bonus|reward|prize))\b")
MAX_APPROVAL_AGE = 7 * 86400
PREVIEW_NOTES = {
    "dara":"The current wheel flow is not eligible as free daily Collect; Teach will never press Spin.",
    "sweepico":"The current adapter does not independently verify a fresh daily receipt.",
    "chipnwin":"A changed or missing button is not sufficient proof of a successful daily claim.",
    "scarletsands":"The adapter does not isolate a verified no-click exit and a fresh daily receipt.",
    "stormrush":"A countdown alone is not a fresh successful daily receipt.",
    "rollingriches":"The adapter can enter alternate click paths before reporting a missed reward.",
}


def _config(data, site):
    if site not in ELIGIBLE:
        raise ValueError("This adapter does not have a verified no-click fallback checkpoint.")
    if not data.get("capture_enabled"):
        raise ValueError("Enable captures first.")
    if not allows(data,site):
        raise ValueError("Adapter only is active for this site.")
    try:
        profile = validate_profile(data["profiles"].get(site))
    except ValueError:
        raise ValueError("Teach the daily reward card and exact free Collect button first.") from None
    if safe_page(site,profile["url"]) != profile["url"]:
        raise ValueError("Use the exact site and reward page from a capture.")
    rules = profile["rules"]
    reward = rules["reward"]
    if (len(reward)!=1 or reward[0]["role"] not in {"heading","dialog","region"} or
            not DAILY.search(reward[0]["label"]) or any(r["role"]!="button" or
            not FREE.fullmatch(r["label"]) or r.get("scope")!=reward[0]["label"] for r in rules["claim"])):
        raise ValueError("Teach one explicitly daily reward card and its exact native free Collect control.")
    cases = data.get("fixtures",{}).get(site,[])
    expected = {c.get("expected",{}).get("state") for c in cases
                if c.get("observation",{}).get("url")==profile["url"]}
    if "ready" not in expected or not expected.intersection({"unavailable","unknown","blocked"}):
        raise ValueError("Save a Ready example and a same-page non-ready example, then pass replay.")
    if not replay(profile,cases)["passed"]:
        raise ValueError("The current profile must pass every saved replay case.")
    if not data.get("reports",{}).get(site,{}).get("passed"):
        raise ValueError("Run replay for the current profile before enabling.")
    signature = hashlib.sha256(json.dumps([profile,cases],sort_keys=True,
                                ensure_ascii=True,separators=(",",":")).encode()).hexdigest()
    # Adapter-specific explicit daily receipt is normally available on a
    # separate overlay. Only an exact, scoped taught receipt is additional proof.
    live_rules={**rules, "success":[r for r in rules.get("success",[]) if
                r["role"]=="status" and r["label"]=="reward received" and r.get("scope")==reward[0]["label"]]}
    return {**profile,"rules":live_rules},signature


def readiness(data,site):
    try:
        _config(data,site)
    except (ValueError,TypeError,KeyError,AttributeError) as e:
        return {"ready":False,"reason":str(e) if isinstance(e,ValueError) else "Replay evidence is invalid."}
    return {"ready":True,"reason":"Ready for a one-use, owner-approved fallback."}


def state(data):
    entries={}
    for site,row in data.get("claim_fallbacks",{}).items():
        public={k:row.get(k) for k in ("status","last_result","enabled_at")}
        if row["status"]=="active":
            if not data.get("capture_enabled") or not allows(data,site):
                public["status"]="paused"
            else:
                try:
                    if (_config(data,site)[1]!=row["signature"] or
                            time()-row["enabled_at"]>MAX_APPROVAL_AGE):
                        public.update(status="stale",last_result="approval_changed_or_expired")
                except (ValueError,TypeError,KeyError):
                    public.update(status="stale",last_result="approval_changed_or_expired")
        entries[site]=public
    coverage={}
    for item in catalog_rows():
        site=item["id"]
        if site in ELIGIBLE:
            mode,reason="live","The adapter has a no-click checkpoint and an explicit daily receipt verifier."
        elif item["capture_mode"]=="passive":
            mode,reason="preview",PREVIEW_NOTES.get(site,
                "The adapter does not yet prove both no prior click and a fresh daily receipt.")
        else:
            mode=item["capture_mode"]
            reason=item["note"]
        coverage[site]={"mode":mode,"reason":reason}
    return {"eligible_sites":list(ELIGIBLE), "enrollments":entries, "coverage":coverage,
            "readiness":{site:readiness(data,site) for site in ELIGIBLE}}


def set_enabled(data,site,enabled):
    if site not in ELIGIBLE:
        raise ValueError("Live Collect fallback is unavailable for this adapter.")
    entries=data["claim_fallbacks"]
    previous=entries.get(site,{})
    if previous.get("status") in {"reserved","held"}:
        raise ValueError("A fallback may already have been sent. No new attempt is authorized.")
    if not enabled:
        if previous:
            previous.update(status="disabled")
        return
    _,signature=_config(data,site)
    now=time_ns()
    entries[site]={"id":uuid4().hex,"signature":signature,"status":"active",
                   "enabled_ns":now,"enabled_at":now//10**9,"last_result":None}


def current(data,site,run):
    match=RUN_ID.fullmatch(run) if isinstance(run,str) else None
    row=data.get("claim_fallbacks",{}).get(site)
    if (not match or not row or row.get("status")!="active" or row.get("last_run")==run or
            not row["enabled_ns"] < int(match[1]) <= row["enabled_ns"]+MAX_APPROVAL_AGE*10**9):
        return None
    try:
        profile,signature=_config(data,site)
    except (ValueError,TypeError,KeyError):
        return None
    return (row["id"],profile) if signature==row["signature"] else None


def reserve(data,site,run,approval,token):
    allowed=current(data,site,run)
    if not allowed or allowed[0]!=approval:
        return None
    data["claim_fallbacks"][site].update(status="reserved",token=token,last_run=run)
    return token


def dispatch_valid(data,site,token):
    row=data.get("claim_fallbacks",{}).get(site)
    if not row or row.get("status")!="reserved" or row.get("token")!=token:
        return False
    try:
        return _config(data,site)[1]==row["signature"]
    except (ValueError,TypeError,KeyError):
        return False


def finish(data,site,token,result):
    if result not in {"claimed","unverified","changed_before_click"}:
        return False
    row=data["claim_fallbacks"].get(site)
    if not row or row.get("status")!="reserved" or row.get("token")!=token:
        return False
    row.pop("token",None)
    row.update(status={"claimed":"used","unverified":"held","changed_before_click":"active"}[result],
               last_result=result)
    return True


def recover(data):
    for row in data["claim_fallbacks"].values():
        if row.get("status")=="reserved":
            row.pop("token",None)
            row.update(status="held",last_result="unverified")


# The native scanner and passive recognition must independently agree. No
# annotation, captured ID, CSS supplied by the user, or text becomes an action.
BOUND = r"""
const [url, title, labels] = arguments;
if (location.href!==url || document.visibilityState==='hidden') return null;
const visible = e => {
  const r=e.getBoundingClientRect();
  return r.width>0 && r.height>0 && !e.closest('[hidden],[inert],[aria-hidden=true]') &&
         getComputedStyle(e).visibility==='visible' &&
         (!e.checkVisibility || e.checkVisibility({opacityProperty:true,visibilityProperty:true}));
};
const txt = v => String(v||'').replace(/\s+/g,' ').trim().toLowerCase();
const copy = e => txt(e.getAttribute('aria-label') || e.getAttribute('title') || e.innerText);
const unsafe = /\b(?:captcha|verification|verify (?:your|you are)|confirm (?:your )?(?:identity|age|payment|purchase)|security check|checking your browser|access denied|sign in|log in|restricted location|terms (?:of use|have changed)|responsible (?:gaming|play)|self.exclusion|checkout|payment|buy|purchase|deposit|redeem|withdraw|spins?|wager|bet|play now|game in progress)\b/i;
const danger = [...document.querySelectorAll('input[type=password],input[autocomplete^=cc-],input[autocomplete=one-time-code],iframe[title*=captcha i],iframe[src*=captcha i],#challenge-form,[data-wager-active=true],[data-game-active=true]')];
if (danger.length>100 || danger.some(visible)) return null;
const headings='h1,h2,h3,h4,h5,h6,[role=heading],[class*="title" i]';
const headingHits=[...document.querySelectorAll(headings)];
if (headingHits.length>700) return null;
const modal='dialog[open],[role=dialog],[role=alertdialog],[aria-modal=true],.modal,.popup,.rag-popup,.promo-modal,.app-dialog,[class$="-dialog"],.modal-daily-bonus,.modal-daily-bonus-claim,#daily_prize_popup';
const dailyPanels='.modal-daily-bonus,.modal-daily-bonus-claim,#daily_prize_popup,.daily-prize-card,[data-testid="daily-prize"],.daily-bonus,.daily-bonus-card,.daily-bonus-box-wrap,.daily-bonus-container,.coin-store-serial-daily-bonus,.coin-store-progressive-daily-bonus,[data-testid="new-daily-bonus"],[data-testid="daily-bonus-card"],[data-sentry-component="DailyBonusCard"],[data-sentry-component="DailyBonusBox"]';
const rewards=modal+',article,section,[role=region],[class*="bonus-card" i],[class*="reward-card" i],'+dailyPanels;
const dialogs=[...document.querySelectorAll(modal)].filter(visible);
const leaves=dialogs.filter(d=>!dialogs.some(child=>child!==d && d.contains(child)));
const protection=/\b(?:captcha|checkout|order summary|payment (?:details|method)|confirm (?:your )?(?:purchase|payment|identity|age|location)|verification|security check|access denied|sign in to your account|responsible (?:gaming|play)|self.exclusion|active wager|game in progress)\b/i;
if (leaves.length>1 || dialogs.some(e=>protection.test((e.innerText||'').slice(0,4000)))) return null;
const containers=new Set();
const named = h => visible(h) && copy(h)===title && !h.closest('button,form,[role=button],a');
for (const h of headingHits) {
    if (!named(h)) continue;
    const section=h.parentElement?.closest(rewards);
    if (section) containers.add(section);
}
const nativeCards=[...document.querySelectorAll(dailyPanels)];
if (nativeCards.length>60) return null;
for (const card of nativeCards) {
    if (visible(card) && [...card.querySelectorAll(headings+',div,span,p,strong,b,[aria-label]')].slice(0,100)
        .some(named)) containers.add(card);
}
if (leaves.length===1 && copy(leaves[0])===title) containers.add(leaves[0]);
const unique=[...containers].filter(c=>![...containers].some(other=>other!==c && c.contains(other)));
if (unique.length!==1) return null;
const panel=unique[0];
if (leaves.length===1 && !leaves[0].contains(panel) && !panel.contains(leaves[0])) return null;
const words=(panel.innerText||'').slice(0,4001);
if (!words || words.length>4000 || unsafe.test(words) ||
    /(?:[$€£]\s*\d|\b(?:priced|subscription|card number|billing|for purchase)\b)/i.test(words) ||
    [...panel.querySelectorAll('form,input,textarea,iframe,canvas,video,object,embed')].some(visible)) return null;
const nodes=[...panel.querySelectorAll('button,[role=button],a[href]')].filter(visible);
if (nodes.length>50 || nodes.some(n=>unsafe.test(copy(n)) || unsafe.test(txt(n.innerText)))) return null;
const relevant=nodes.filter(b=>labels.includes(copy(b)));
if (relevant.length!==1) return null;
const b=relevant[0];
if (!b.matches('button') || b.form || b.closest('form,[role=link],a,[inert],fieldset[disabled]') ||
    b.matches(':disabled,[aria-disabled=true]') ||
    b.getAttributeNames().some(k=>['form','formaction','href','data-href','data-url','popovertarget','commandfor','data-target'].includes(k)) ||
    (b.hasAttribute('type') && txt(b.getAttribute('type'))!=='button') ||
    (b.innerText.trim() && !labels.includes(txt(b.innerText))) ||
    /\b(?:fetch|location|submit|open|navigate|assign|replace|purchase|buy|spin|play|verify)\b/i.test(b.getAttribute('onclick')||'')) return null;
const r=b.getBoundingClientRect();
const hit=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2);
if (!hit || !b.contains(hit) || getComputedStyle(b).pointerEvents==='none') return null;
return {button:b,panel,label:copy(b),doc:String(performance.timeOrigin)+':'+
    (window.navigation && window.navigation.currentEntry ? window.navigation.currentEntry.key : '')};
"""

DOC = """return location.href===arguments[0] ? String(performance.timeOrigin)+':'+
 (window.navigation && window.navigation.currentEntry ? window.navigation.currentEntry.key : '') : null;"""


def _passive(browser,site,url):
    if _browser_url(browser)!=url:
        return None
    return sanitize(site,url,browser.execute_script(READ_VISIBLE,url))


def _candidate(browser,site,profile):
    url=profile["url"]
    rules=profile["rules"]
    prior=_passive(browser,site,url)
    if not prior:
        return None
    decision=evaluate(profile,prior)
    if decision["state"]!="ready" or any(
            e["role"]=="status" and e["scope"].casefold()==rules["reward"][0]["label"] and
            e["label"].casefold() in {"reward received","already claimed","next reward"}
            for e in prior["elements"]):
        return None
    element=next(e for e in prior["elements"] if e["id"]==decision["claim_id"])
    raw=browser.execute_script(BOUND,url,rules["reward"][0]["label"],[r["label"] for r in rules["claim"]])
    if not isinstance(raw,dict):
        return None
    target,owner=raw.get("button"),raw.get("panel")
    doc,btn,panel=raw.get("doc"),getattr(target,"id",None),getattr(owner,"id",None)
    if (not all(isinstance(x,str) and x.isprintable() and 0<len(x)<=256 for x in (doc,btn,panel))
            or btn==panel or not callable(getattr(target,"click",None)) or
            element["label"].casefold()!=raw.get("label")):
        return None
    return (doc,btn,panel,raw["label"]), target, prior


def _bound_approval(browser,site):
    from teach_capture import _capture_store
    from teach_hooks import current_adapter_run
    run=current_adapter_run(site,browser)
    store=_capture_store(site) if run and site in ELIGIBLE else None
    config=store.claim_fallback_profile(site,run) if store else None
    return run,store,config


def fallback_available(browser,site):
    """Return false without touching the browser if not armed for this run."""
    try:
        return _bound_approval(browser,site)[2] is not None
    except Exception:
        return False


def fallback_collect(browser,site,*,verify_receipt=None):
    """Return None (no dispatch), claimed (verified), or unverified (never retry)."""
    try:
        run,store,config=_bound_approval(browser,site)
        if config is None:
            return None
        approval,profile=config
        if verify_receipt is None and not profile["rules"].get("success"):
            return None
        if verify_receipt is not None and not callable(verify_receipt):
            return None
        start=monotonic()
        before=_candidate(browser,site,profile)
        again=_candidate(browser,site,profile) if before else None
        if (not again or again[0]!=before[0] or
                (verify_receipt is not None and verify_receipt() is not False) or
                browser.execute_script(DOC,profile["url"])!=again[0][0] or monotonic()-start>5):
            return None
        token=store.reserve_claim_fallback(site,run,approval)
        if token is None:
            return None
    except Exception:
        return None
    try:
        final=_candidate(browser,site,profile)
        if (not final or final[0]!=before[0] or
                (verify_receipt is not None and verify_receipt() is not False) or
                browser.execute_script(DOC,profile["url"])!=final[0][0] or monotonic()-start>5 or
                not store.claim_fallback_dispatch_allowed(site,token)):
            store.finish_claim_fallback(site,token,"changed_before_click")
            return None
    except Exception:
        try:
            store.finish_claim_fallback(site,token,"changed_before_click")
        except Exception:
            pass
        return None
    result="unverified"
    try:
        final[1].click()
        for delay in (0,.35,.65,1,1.5,2):
            if delay:
                sleep(delay)
            if browser.execute_script(DOC,profile["url"]) != final[0][0]:
                break
            current_obs=_passive(browser,site,profile["url"])
            if not current_obs or current_obs.get("blocked"):
                break
            verified = (verify_receipt() is True if verify_receipt is not None else
                        evaluate(profile,current_obs,final[2])["state"]=="claimed")
            if verified and browser.execute_script(DOC,profile["url"])==final[0][0]:
                result="claimed"
                break
    except Exception:
        pass
    try:
        return result if store.finish_claim_fallback(site,token,result) else "unverified"
    except Exception:
        return "unverified"
