"""Read-only, bounded Teach Mode observations. Never use these IDs to click."""
import re
from collections.abc import Mapping
from functools import lru_cache
from urllib.parse import urlsplit, urlunsplit


# These aliases are explicit, first-party lobby hosts already used by the
# checked-in integrations. Never infer aliases from a suffix (including www).
_VERIFIED_ALIASES = {
    "reelzappy": ("www.reelzappy.com",),
    "sportzino": ("www.sportzino.com",),
    "zula": ("zulacasino.com",),
    "jumbo": ("www.jumbo88.com",),
    "cashoomo": ("www.cashoomo.com",),
}
# A game-named route can be a catalogued lobby. Only its exact path is
# accepted, not game detail/launch URLs under it.
_GAME_LOBBIES = {("jumbo", "/games"), ("spree", "/slots")}
# Anonymous, known navigation surfaces. Unknown alphanumeric paths can still
# be private slugs, so never send them to the dashboard as observed routes.
_COMMON_ROUTES = frozenset((
    "/", "/app", "/app/lobby", "/casino", "/casino/home", "/casino/lobby", "/home",
    "/lobby", "/main", "/public-lobby/lobby", "/promotion", "/promotions",
    "/promotions/promo", "/promotions/promo/daily-bonus", "/promotions/promo/daily-login-bonus",
    "/promotions/promo/login-bonus", "/promotions/daily-bonus", "/promotions/daily-login-bonus",
    "/bonus", "/bonuses", "/daily-bonus", "/login-bonus", "/reward", "/rewards",
    "/rewards/active", "/rewards/daily", "/rewards/daily-bonus", "/challenges",
    "/get-coins", "/coin-store", "/store", "/store/features", "/daily-reward",
))
_SITE_ROUTES = {"spinpals": frozenset(("/user/store",))}



def _catalog_entry(entry):
    note = entry.get("note", "")
    if entry["id"] == "stake" or re.search(r"prohibits? automated", note, re.I):
        return frozenset(), "manual_only", note or "This site prohibits automated claims."
    origin = urlsplit(entry.get("url") or "")
    if entry.get("mode") == "legacy" or not origin.hostname or origin.scheme != "https":
        return frozenset(), "unavailable", note or "No verified HTTPS lobby is available."
    if entry.get("mode") == "tracker":
        return frozenset(), "unavailable", note or "No running adapter can provide a sample."
    return (frozenset((origin.hostname, *_VERIFIED_ALIASES.get(entry["id"], ()))), "passive",
            note or "Samples only from an existing supported adapter run.")


@lru_cache(maxsize=1)
def _catalog():
    # dashboard imports Teach Mode during initialization. Resolve the checked-in
    # catalog only when called at runtime, never as teach_capture imports.
    from dashboard.catalog import CATALOG
    return {
        entry["id"]: (_catalog_entry(entry), entry["name"], urlsplit(entry.get("url") or "").path or "/")
        for entry in CATALOG
    }


class _SiteMapping(Mapping):
    def __getitem__(self, key):
        spec, label, _ = _catalog()[key]
        return label, spec[0]

    def __iter__(self):
        return iter(_catalog())

    def __len__(self):
        return len(_catalog())


SITES = _SiteMapping()
STAGES = frozenset(("popup", "before", "after", "locked", "unknown", "sample", "finish"))
REVIEW_CODES = frozenset(("protected", "paid", "manual_play"))
PROTECTED = re.compile(
    r"(?:^|/)(?:captcha|verification|verify|kyc|checkout|cashier|deposit|pay(?:ment)?|"
    r"redeem|withdraw(?:al)?|wallet|account|profile|settings|security|two-factor|"
    r"log-?in|sign-?(?:in|up)|register|oauth|callback|api|graphql)(?:/|$)", re.I,
)
ROUTINE_AUTH = re.compile(r"(?:^|/)(?:log-?in|sign-?in|oauth|callback)(?:/|$)", re.I)
PAID_PATH = re.compile(
    r"(?:^|/)(?:checkout|cashier|deposit|pay(?:ment)?|redeem|withdraw(?:al)?|bet|wager)(?:/|$)", re.I,
)
GAME_PATH = re.compile(r"(?:^|/)(?:play|games?|slots?|launch|table|sportsbook)(?:/|$)", re.I)
PRIVATE = re.compile(r"[@:/\\]|\d|[^\x20-\x7e]")
ROLE = frozenset(("button", "heading", "dialog", "status", "region", "text"))
SAFE_COPY = re.compile(
    r"\b(?:daily|bonus|reward|collect|claim|close|skip|dismiss|later|continue|ready|"
    r"congratulations|claimed|received|locked|available|promotion|offer|store|"
    r"balance|wallet|coins?|sweeps|next|deal|news|wheel|remove|cancel|event|sale|pack|no thanks|not now|maybe later)\b", re.I,
)
PAID_CONTROL = re.compile(
    r"\b(?:buy|pay|purchase|deposit|wager|bet|checkout|redeem|cash out|withdraw)\b", re.I,
)
PLAY_CONTROL = re.compile(r"\b(?:spin|play|deal|stake)(?: now| again)?\b", re.I)
SECRET_COPY = re.compile(
    r"\b(?:password|passcode|sign.in|log.in|secret|account id|confirm identity|"
    r"verification|captcha|credit card|security check|payment details|checkout)\b", re.I,
)


def catalog_rows():
    return [{"id": key, "label": label, "capture_mode": spec[1], "note": spec[2]}
            for key, (spec, label, _) in _catalog().items()]


def _route(site, value):
    if site not in SITES or not isinstance(value, str) or len(value) > 2048:
        return None
    if any(ord(ch) <= 32 or ord(ch) == 127 for ch in value) or "\\" in value:
        return None
    try:
        url = urlsplit(value)
        host = url.hostname
        if (url.scheme != "https" or host not in SITES[site][1] or url.username is not None
                or url.password is not None or url.port not in (443, None)):
            return None
        return host, url.path or "/"
    except ValueError:
        return None


def safe_page(site, value):
    first_party = _route(site, value)
    if not first_party:
        return None
    host, path = first_party
    route = path.rstrip("/").lower() or "/"
    catalog_path = _catalog()[site][2].rstrip("/").lower() or "/"
    # Keep only simple anonymous lobby/rewards paths, never query or fragment.
    if (len(path) > 100 or not re.fullmatch(r"/[a-zA-Z/_-]*", path) or "//" in path
            or PROTECTED.search(path) or PAID_PATH.search(path)
            or (GAME_PATH.search(path) and (site, route) not in _GAME_LOBBIES)
            or (route != catalog_path and route not in _COMMON_ROUTES
                and route not in _SITE_ROUTES.get(site, ()))):
        return None
    return urlunsplit(("https", host, path, "", ""))


def _route_stop(site, value):
    # Record only a static catalog lobby and a fixed stop code. Never serialize
    # the actual payment, account, game, or authentication path (or query).
    first_party = _route(site, value)
    if not first_party:
        return None
    host, path = first_party
    if PAID_PATH.search(path):
        reason = "paid"
    elif PROTECTED.search(path):
        if ROUTINE_AUTH.search(path) and not re.search(r"(?:captcha|verification|verify|kyc|security|two-factor)(?:/|$)",path,re.I):
            return None
        reason = "protected"
    elif GAME_PATH.search(path) and (site, path.rstrip("/").lower()) not in _GAME_LOBBIES:
        reason = "manual_play"
    else:
        return None
    lobby = safe_page(site, urlunsplit(("https", host, _catalog()[site][2], "", "")))
    return ({"url": lobby, "blocked": True, "elements": [], "review_code": reason}
            if lobby else None)


def _label(value):
    if not isinstance(value, str) or len(value) > 140:
        return ""
    value = " ".join(value.split())
    if re.fullmatch(r"(?:santa['’]s )?gift trail", value, re.I):
        return "Gift Trail"
    if value in {"×", "✕", "✖", "X", "x"}:
        return "Close"
    if SECRET_COPY.search(value) or PAID_CONTROL.search(value):
        return ""
    if re.search(r"\balready (?:claimed|collected)\b", value, re.I):
        return "Already claimed"
    if re.search(r"\bnext (?:daily )?(?:reward|bonus)(?: in)?\b", value, re.I):
        return "Next reward"
    if re.search(r"\b(?:congratulations|reward received|bonus received|successfully claimed)\b", value, re.I):
        return "Reward received"
    if re.search(r"\b(?:hello|welcome back|dear|good morning|good afternoon)\b", value, re.I):
        return ""
    return value if not PRIVATE.search(value) and SAFE_COPY.search(value) else ""


def sanitize(site, page, raw, *, boxes=None):
    """Persist only constrained labels and fresh ephemeral IDs, never selectors or DOM."""
    page = safe_page(site, page)
    if not page or not isinstance(raw, dict):
        return None
    review_code = raw.get("review_code")
    if raw.get("blocked") is True or (isinstance(review_code, str) and review_code in REVIEW_CODES):
        if not isinstance(review_code, str) or review_code not in REVIEW_CODES:
            review_code = "protected"
        return {"url": page, "blocked": True, "elements": [], "review_code": review_code}
    if not isinstance(raw.get("elements"), list):
        return None
    result = []
    for item in raw["elements"][:80]:
        if not isinstance(item, dict) or type(item.get("visible")) is not bool or not item["visible"]:
            continue
        role = item.get("role")
        if not isinstance(role, str) or role not in ROLE:
            continue
        text = item.get("label")
        if not isinstance(text, str):
            continue
        # Financial/play controls are represented by fixed labels and are
        # never candidates. A separately recognized wallet has no amount.
        unsafe = item.get("unsafe") is True
        if role == "button" and (text == "Paid action" or PAID_CONTROL.search(text[:140])):
            label, unsafe = "Paid action", True
        elif role == "button" and (text == "Manual play action" or PLAY_CONTROL.search(text[:140])):
            label, unsafe = "Manual play action", True
        else:
            label = _label(text)
        scope = _label(item.get("scope"))
        if not label:
            continue
        row = {
            "id": f"e{len(result)+1}", "role": role, "label": label,
            "scope": scope if not unsafe else "", "visible": True,
            "enabled": item.get("enabled") is True and not unsafe,
        }
        if unsafe:
            row["unsafe"] = True
        # Image geometry is private viewer metadata, never matcher input.
        bounds = item.get("bounds")
        if (boxes is not None and not unsafe and isinstance(bounds, list) and len(bounds) == 4
                and all(type(n) is int for n in bounds)):
            left, top, right, bottom = bounds
            if 0 <= left < right <= 10000 and 0 <= top < bottom <= 10000:
                boxes[row["id"]] = bounds
        result.append(row)
    capture = {"url": page, "blocked": False, "elements": result}
    if type(raw.get("dialog_count")) is int and 0 <= raw["dialog_count"] <= 80:
        capture["dialog_count"] = raw["dialog_count"]
    return capture


READ_VISIBLE = r"""
const expected = arguments[0];
const dialogOnly = arguments[1] === true;
const onExpectedPage = () => location.origin + location.pathname === expected;
if (!onExpectedPage()) return null;
const first = (root, selector, limit) => Array.prototype.slice.call(root.querySelectorAll(selector),0,limit);
const visible = e => !!e && !!e.getClientRects().length &&
    !e.closest('[hidden],[inert],[aria-hidden=true]') &&
    getComputedStyle(e).visibility === 'visible' &&
    (!e.checkVisibility || e.checkVisibility({opacityProperty:true,visibilityProperty:true}));
const limited = (s,n=116) => String(s||'').replace(/\s+/g,' ').trim().slice(0,n+1);
const protectedFields = 'input[autocomplete=one-time-code], iframe[title*=captcha i], #challenge-form';
const paymentFields = 'input[autocomplete^=cc-], iframe[title*=payment i]';
const dialogs = 'dialog[open],[role=dialog],[role=alertdialog],[aria-modal=true],.modal,.popup,.rag-popup,.promo-modal,.app-dialog,[class$="-dialog"],.modal-daily-bonus,.modal-daily-bonus-claim,#daily_prize_popup';
const headings = 'h1,h2,h3,h4,h5,h6,[role=heading]';
const headingsOrTitle = headings + ', [class*="title" i]';
const controls = 'button,[role=button]';
const dailyPanels = '.modal-daily-bonus,.modal-daily-bonus-claim,#daily_prize_popup,.daily-prize-card,[data-testid="daily-prize"],.daily-bonus,.daily-bonus-card,.daily-bonus-box-wrap,.daily-bonus-container,.coin-store-serial-daily-bonus,.coin-store-progressive-daily-bonus,[data-testid="new-daily-bonus"],[data-testid="daily-bonus-card"],[data-sentry-component="DailyBonusCard"],[data-sentry-component="DailyBonusBox"]';
const dailyTitle = /^(?:(?:progressive|serial) )?daily (?:login )?(?:bonus|rewards?|prize)[!.]?$/i;
const dailyHeading = panel => first(panel,headingsOrTitle+',div,span,p,strong,b,[aria-label]',90)
    .find(h=>!h.closest(controls+',a,form') && visible(h) && dailyTitle.test(cleanLabel(h)));

const cleanLabel = e => limited(e.getAttribute('aria-label') || e.getAttribute('title') || e.innerText);
const stop = code => onExpectedPage() ? {blocked:true,review_code:code,elements:[]} : null;
const protectedCue = /\b(?:access denied|captcha|checking your browser|unusual traffic|human verification|verify (?:that )?you are human|verification code|identity verification|age verification|location verification|verify (?:your )?(?:identity|age|location|account)|responsible (?:gaming|play)|self.exclusion|security (?:challenge|check)|terms (?:have changed|of use have changed))\b/i;
const paidCue = /\b(?:checkout|order summary|payment details|confirm purchase|payment method|place (?:a )?bet|bet amount|spin cost|paid spin|buy (?:more |extra )?spins?)\b/i;
const wagerCue = /(?:\b(?:wager|bet|price|cost)\b|[$€£]\s*\d|\d[\d., ]*\s+(?:SC|GC|coins?)\s*(?:per|to play))/i;
const playCue = /\b(?:wheel|spin(?:ner)?|scratch card|slots?|table game|manual play|game in progress)\b/i;
const paidControl = /\b(?:buy|pay|purchase|deposit|wager|bet|checkout|redeem|cash out|withdraw)\b/i;
const playControl = /\b(?:spin|play|deal|stake)(?: now| again)?\b/i;
const nodes = first(document,dialogs,81);
const layers = nodes.filter(visible);
if (dialogOnly && !layers.length) return null;
const prominent = first(document,headings,40).filter(visible).map(cleanLabel);
const layerCopy = layers.slice(0,12).map(e => limited(e.innerText,600));
if (first(document,protectedFields,80).some(visible) ||
    prominent.some(t=>protectedCue.test(t)) || layerCopy.some(t=>protectedCue.test(t)))
    return stop('protected');
if (first(document,paymentFields,80).some(visible) || prominent.some(t=>paidCue.test(t)) || layerCopy.some(t=>paidCue.test(t)))
    return stop('paid');
if (first(document,'input[type=password]',20).some(visible)) return null;
const manualLayer = layers.slice(0,12).some((panel,i) => {
    const t = layerCopy[i];
    if (!playCue.test(t)) return false;
    return first(panel,controls,45).some(c=>visible(c) && playControl.test(cleanLabel(c)));
});
const manualSurface = prominent.some(t=>playCue.test(t)) &&
    first(document,controls,100).some(c=>visible(c) && /^\s*(?:spin|deal)(?: now| again)?\s*$/i.test(cleanLabel(c)));
if (manualLayer || manualSurface) {
    if (layerCopy.some(t=>playCue.test(t) && wagerCue.test(t)) ||
        prominent.some(t=>playCue.test(t) && wagerCue.test(t))) return stop('paid');
    return stop('manual_play');
}
const scopeFor = (e, include) => {
    for (let a = include ? e : e.parentElement, i=0; a && i<7 && a!==document.body; a=a.parentElement,i++) {
        if (!a.matches(dialogs+',article,section,[role=region],[class*="bonus-card" i],[class*="reward-card" i],'+dailyPanels)) continue;
        if (!visible(a)) continue;
        const title = (a.matches(dailyPanels) && dailyHeading(a)) || [...a.querySelectorAll(headingsOrTitle)].slice(0,24)
            .find(h=>h!==e && !h.closest(controls) && visible(h));
        const label = limited(a.getAttribute('aria-label') || (title && cleanLabel(title)));
        if (label) return label;
    }
    return '';
};
const result = [];
const add = (role,label,scope,e,unsafe=false) => {
    if (result.length>=80 || !label || label.length>116 || !visible(e)) return;
    let enabled = true;
    if (role==='button' && !unsafe) {
        const r=e.getBoundingClientRect();
        const hit=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2);
        enabled = !!hit && e.contains(hit) && getComputedStyle(e).pointerEvents!=='none' &&
            !e.closest(':disabled,[disabled],[aria-disabled=true],.is-disabled');
    }
    const rect=e.getBoundingClientRect();
    const fraction=n=>Math.round(Math.max(0,Math.min(n,1))*10000);
    const bounds=[fraction(rect.left/innerWidth),fraction(rect.top/innerHeight),
                  fraction(rect.right/innerWidth),fraction(rect.bottom/innerHeight)];
    result.push({role,label,scope,visible:true,enabled:enabled && !unsafe,unsafe,bounds});
};
for (const panel of layers.slice(0,12)) {
    const name=scopeFor(panel,true);
    add('dialog',name,'',panel);
}
const dailyHeads = new Set();
for (const card of first(document,dailyPanels,50)) {
    if (!visible(card)) continue;
    const title = dailyHeading(card);
    if (title) dailyHeads.add(title);
}
for (const el of dailyHeads) {
    if ([...dailyHeads].some(h=>h!==el && el.contains(h) && cleanLabel(h)===cleanLabel(el))) continue;
    add('heading',cleanLabel(el),scopeFor(el,false),el);
}
for (const el of first(document,headingsOrTitle,240)) {
    if (el.closest(controls + ',form') ||
        [...dailyHeads].some(h=>cleanLabel(h)===cleanLabel(el) && (h.contains(el) || el.contains(h)))) continue;
    add('heading',cleanLabel(el),scopeFor(el,false),el);
}
for (const el of first(document,controls,200)) {
    if (el.closest('form')) continue;
    const label=cleanLabel(el), scope=scopeFor(el,false);
    if (paidControl.test(label)) add('button','Paid action','',el,true);
    else if (playControl.test(label)) add('button','Manual play action','',el,true);
    else add('button',label,scope,el);
}
for (const el of first(document,'[role=status],[role=alert], [class*="countdown" i], [class*="wallet" i],[class*="currency-switch" i]',70)) {
    if (el.closest('form')) continue;
    const label=cleanLabel(el);
    // No wallet amounts or timer values get stored; only a semantic marker.
    if (/\b(next (?:reward|bonus)(?: in)?|already (?:claimed|collected))\b/i.test(label))
        add('status',/^already/i.test(label) ? 'Already claimed' : 'Next reward',scopeFor(el,false),el);
    else if (el.matches('[class*="wallet" i],[class*="currency-switch" i]') && /\b(?:SC|sweeps)\b/i.test(label))
        add('status','Sweeps wallet',scopeFor(el,false),el);
    else if (/\b(congratulations|received|claimed)\b/i.test(label)) add('status',label,scopeFor(el,false),el);
}
return onExpectedPage() ? {blocked:false,elements:result,dialog_count:nodes.length > 80 ? null : layers.length} : null;
"""


def _capture_store(site):
    import os
    if not SITES.get(site, (None, ()))[1] or not os.getenv("DASHBOARD_PASSWORD"):
        return None
    from dashboard.teach import store_for
    store = store_for(os.getenv("DASHBOARD_STATE_PATH", "dashboard-state.json"))
    return store if store.capture_enabled else None


def capture_enabled(site):
    """Fast gate for passive hooks; does not touch a browser or make I/O requests."""
    try:
        return _capture_store(site) is not None
    except Exception:
        return False


def _browser_url(browser):
    # SeleniumBase uses get_current_url(); ordinary webdriver exposes a
    # current_url property instead. Neither fallback opens a page.
    getter = getattr(browser, "get_current_url", None)
    return getter() if callable(getter) else getattr(browser, "current_url", None)


def read_dialog(browser, site):
    """Fresh passive dialog evidence, not a source of native click targets."""
    try:
        current = safe_page(site, _browser_url(browser))
        return sanitize(site,current,browser.execute_script(READ_VISIBLE,current,True)) if current else None
    except Exception:
        return None


def observe(browser, site, stage, legacy_outcome=None, run=None, *, dialog_only=False):
    """Return whether a bounded observation from an existing run was enqueued."""
    try:
        if stage not in STAGES or browser is None:
            return False
        store = _capture_store(site)
        if store is None:
            return False
        location = _browser_url(browser)
        current = safe_page(site, location)
        if current:
            raw = (browser.execute_script(READ_VISIBLE, current, True) if dialog_only else
                   browser.execute_script(READ_VISIBLE, current))
            boxes = {}
            observation = sanitize(site, current, raw, boxes=boxes)
        else:
            observation = None if dialog_only else _route_stop(site, location)
        if not observation:
            return False
        capture_args = {}
        # Allow an image of a lobby paid advertisement only when it is inside
        # a visible dialog; the separate image guard rejects checkout and live games.
        can_visual = current and location == current and (not observation.get("blocked") or
                     (dialog_only and observation.get("review_code") == "paid"))
        ticket = getattr(store, "visual_ticket", None)
        if can_visual and ticket is not None:
            epoch = ticket()
            if epoch is not None:
                from teach_visual import screen
                try:
                    if payload := screen(browser, current, popup_only=dialog_only,
                                         paid_ad=observation.get("review_code") == "paid"):
                        repeated = (browser.execute_script(READ_VISIBLE,current,True) if dialog_only else
                                    browser.execute_script(READ_VISIBLE,current))
                        after_boxes = {}
                        if sanitize(site, current, repeated, boxes=after_boxes) == observation:
                            # Omit moving markers rather than pointing at the wrong control.
                            stable = {k:v for k,v in boxes.items() if after_boxes.get(k) == v}
                            capture_args["visual"] = (epoch, payload, stable)
                except Exception:
                    # Image failure cannot discard already-collected text evidence.
                    pass
        accepted = bool(store.enqueue(site, stage, observation, legacy_outcome, run, **capture_args))
        if accepted:
            from teach_hooks import seen_capture
            seen_capture(site, browser)
        return accepted
    except Exception:
        # Instrumentation must never change a live adapter's result or retries.
        return False


def note_gap(site, run):
    """Record a bounded missing observation without contacting or opening a site."""
    try:
        store = _capture_store(site)
        return bool(store and store.enqueue(site, "gap", None, run=run))
    except Exception:
        return False
