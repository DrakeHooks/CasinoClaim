"""Read-only, bounded Teach Mode observations. Never use these IDs to click."""
import re
from urllib.parse import urlsplit, urlunsplit


SITES = {
    "reelzappy": ("Reel Zappy", frozenset(("reelzappy.com", "www.reelzappy.com"))),
    "sportzino": ("Sportzino", frozenset(("sportzino.com", "www.sportzino.com"))),
    "zula": ("Zula", frozenset(("zulacasino.com", "www.zulacasino.com"))),
}
STAGES = frozenset(("popup", "before", "after", "locked", "unknown"))
PROTECTED = re.compile(
    r"(?:^|/)(?:captcha|verification|verify|kyc|checkout|cashier|deposit|pay(?:ment)?|"
    r"redeem|play|games?|account|profile|settings|log-?in|sign-?(?:in|up))(?:/|$)", re.I,
)
PRIVATE = re.compile(r"[@:/\\]|\d|[^\x20-\x7e]")
ROLE = frozenset(("button", "heading", "dialog", "status", "region", "text"))
SAFE_COPY = re.compile(
    r"\b(?:daily|bonus|reward|collect|claim|close|skip|dismiss|later|continue|ready|"
    r"congratulations|claimed|received|locked|available|promotion|offer|store|"
    r"balance|wallet|coins?|sweeps|next|remove|cancel|event|sale|pack|no thanks|not now|maybe later)\b", re.I,
)


def safe_page(site, value):
    if site not in SITES or not isinstance(value, str) or len(value) > 2048:
        return None
    try:
        url = urlsplit(value)
        host = url.hostname
        if (url.scheme != "https" or host not in SITES[site][1] or url.username is not None
                or url.password is not None or url.port not in (443, None)):
            return None
        # A route is not an account identifier or an arbitrary link. Reject any
        # encoded/unusual or personal paths; never keep query strings/fragments.
        path = url.path or "/"
        if (len(path) > 100 or not re.fullmatch(r"/[a-zA-Z/_-]*", path) or "//" in path
                or PROTECTED.search(path)):
            return None
        return urlunsplit(("https", host, path, "", ""))
    except ValueError:
        return None


def _label(value):
    if not isinstance(value, str) or len(value) > 140:
        return ""
    value = " ".join(value.split())
    if value in {"×", "✕", "✖", "X", "x"}:
        return "Close"
    return value if not PRIVATE.search(value) and SAFE_COPY.search(value) else ""


def sanitize(site, page, raw):
    """Persist only constrained labels and fresh ephemeral IDs, never selectors or DOM."""
    page = safe_page(site, page)
    if not page or not isinstance(raw, dict):
        return None
    if raw.get("blocked") is True:
        return {"url": page, "blocked": True, "elements": []}
    if not isinstance(raw.get("elements"), list):
        return None
    result = []
    for item in raw["elements"][:80]:
        if not isinstance(item, dict) or type(item.get("visible")) is not bool or not item["visible"]:
            continue
        role = item.get("role")
        if not isinstance(role, str) or role not in ROLE:
            continue
        label = _label(item.get("label"))
        scope = _label(item.get("scope"))
        if not label:
            continue
        result.append({
            "id": f"e{len(result)+1}", "role": role, "label": label, "scope": scope,
            "visible": True, "enabled": item.get("enabled") is True,
        })
    return {"url": page, "blocked": False, "elements": result}


READ_VISIBLE = r"""
const expected = arguments[0];
if (location.origin + location.pathname !== expected) return null;
const visible = e => !!e && !!e.getClientRects().length &&
    !e.closest('[hidden],[inert],[aria-hidden=true]') &&
    getComputedStyle(e).visibility === 'visible' &&
    (!e.checkVisibility || e.checkVisibility({opacityProperty:true,visibilityProperty:true}));
const limited = (s,n=116) => String(s||'').replace(/\s+/g,' ').trim().slice(0,n+1);
const fields = 'input[type=password], input[autocomplete=one-time-code], input[autocomplete^=cc-], iframe[title*=captcha i], #challenge-form';
const dialogs = 'dialog[open],[role=dialog],[role=alertdialog],[aria-modal=true],.modal,.popup,.rag-popup,.promo-modal,.app-dialog,[class$="-dialog"]';
const headings = 'h1,h2,h3,h4,h5,h6,[role=heading]';
const headingsOrTitle = headings + ', [class*="title" i]';
const controls = 'button,[role=button]';
const cleanLabel = e => limited(e.getAttribute('aria-label') || e.getAttribute('title') || e.innerText);
const danger = /\b(checkout|order summary|payment details|confirm purchase|payment method|verification code|human verification|verify (?:your )?(?:identity|age|location|account)|responsible (?:gaming|play)|self.exclusion|security check|terms (?:have changed|of use have changed))\b/i;
const layers = [...document.querySelectorAll(dialogs)].filter(visible);
if ([...document.querySelectorAll(fields)].some(visible) || layers.some(e=>danger.test(limited(e.innerText,800))))
    return {blocked:true,elements:[]};
const scopeFor = (e, include) => {
    for (let a = include ? e : e.parentElement, i=0; a && i<7 && a!==document.body; a=a.parentElement,i++) {
        if (!a.matches(dialogs+',article,section,[role=region],[class*="bonus-card" i],[class*="reward-card" i]')) continue;
        if (!visible(a)) continue;
        const title = [...a.querySelectorAll(headingsOrTitle)].slice(0,24)
            .find(h=>h!==e && !h.closest(controls) && visible(h));
        const label = limited(a.getAttribute('aria-label') || (title && cleanLabel(title)));
        if (label) return label;
    }
    return '';
};
const result = [];
const add = (role,label,scope,e) => {
    if (result.length>=80 || !label || label.length>116 || !visible(e)) return;
    let enabled = true;
    if (role==='button') {
        const r=e.getBoundingClientRect();
        const hit=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2);
        enabled = !!hit && e.contains(hit) && getComputedStyle(e).pointerEvents!=='none' &&
            !e.closest(':disabled,[disabled],[aria-disabled=true],.is-disabled');
    }
    result.push({role,label,scope,visible:true,enabled});
};
for (const panel of layers.slice(0,12)) {
    const name=scopeFor(panel,true);
    add('dialog',name,'',panel);
}
for (const el of [...document.querySelectorAll(headingsOrTitle)].slice(0,240)) {
    if (!el.closest(controls)) add('heading',cleanLabel(el),scopeFor(el,false),el);
}
for (const el of [...document.querySelectorAll(controls)].slice(0,200)) {
    if (!el.closest('form')) add('button',cleanLabel(el),scopeFor(el,false),el);
}
for (const el of [...document.querySelectorAll('[role=status],[role=alert], [class*="countdown" i], [class*="wallet" i],[class*="currency-switch" i]')].slice(0,70)) {
    const label=cleanLabel(el);
    // No wallet amounts or timer values get stored; only a semantic marker.
    if (/\b(next (?:reward|bonus)(?: in)?|already (?:claimed|collected))\b/i.test(label))
        add('status',/^already/i.test(label) ? 'Already claimed' : 'Next reward',scopeFor(el,false),el);
    else if (el.matches('[class*="wallet" i],[class*="currency-switch" i]') && /\b(?:SC|sweeps)\b/i.test(label))
        add('status','Sweeps wallet',scopeFor(el,false),el);
    else if (/\b(congratulations|received|claimed)\b/i.test(label)) add('status',label,scopeFor(el,false),el);
}
return {blocked:false,elements:result};
"""


def observe(browser, site, stage, legacy_outcome=None, run=None):
    """Best effort. Call only from sites already running an authorized adapter."""
    try:
        import os
        from dashboard.teach import store_for
        if not os.getenv("DASHBOARD_PASSWORD") or stage not in STAGES:
            return
        store = store_for(os.getenv("DASHBOARD_STATE_PATH", "dashboard-state.json"))
        if not store.capture_enabled:
            return
        current = safe_page(site, browser.get_current_url())
        if not current:
            return
        observation = sanitize(site, current, browser.execute_script(READ_VISIBLE, current))
        if observation:
            store.enqueue(site, stage, observation, legacy_outcome, run)
    except Exception:
        # Instrumentation must never change a live adapter's result or retries.
        return
