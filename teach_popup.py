"""Read-only detector for a single, harmless promotional close affordance.

A returned target is never clicked here. The caller must enforce its own
profile/approval rules and obtain a fresh scan on the same browser immediately
before a native close. A priced ad is not permission to spin or buy anything.
"""
import json
import re


_KINDS = {"promo", "paid_wheel_offer"}
_CLOSE = {"close": "close", "dismiss": "dismiss", "×": "close", "✕": "close", "✖": "close"}
# Persist stable generic marketing words, never account greetings, prices,
# free-form third-party copy, or control/selector metadata.
_TITLE_WORDS = frozenset("""
a all an and anniversary autumn best big bonus break chance christmas coin coins
daily day days deal deals early event exclusive extra fall featured first flash for
free friday giveaway golden grand happy holiday hourly huge last limited lobby lucky
may mega midweek monthly more new news next night now of offer offers only our pack
party pop promo promotion promotions prize prizes reward rewards sale season special
spin spins spring summer surprise sweep sweeps the this time today tomorrow top
update valentines vip weekend weekly welcome wheel win winter with your
""".split())
_TITLE_CUE = re.compile(r"\b(?:offer|promo(?:tion)?s?|event|sale|bonus|wheel|deal|news|update)\b")


def _title_key(title):
    if not isinstance(title, str) or len(title) > 75:
        raise ValueError("Expected a bounded generic promotional title.")
    normalized = " ".join(title.lower().replace("’","'").strip().rstrip("!").split())
    if normalized in {"santa's gift trail","gift trail"}:
        return normalized
    if (not re.fullmatch(r"[a-z '-]+", normalized) or not _TITLE_CUE.search(normalized)
            or not all(word in _TITLE_WORDS for word in re.findall(r"[a-z]+", normalized))
            or len(re.findall(r"[a-z]+", normalized)) > 9):
        raise ValueError("The promotion has no recognized nonpersonal title.")
    return normalized


def popup_key(sample):
    """Canonical key for a descriptive match only; never encodes a DOM target."""
    from teach_capture import SITES, safe_page
    if not isinstance(sample, dict) or set(sample) - {"url", "title", "close_label", "kind", "target", "panel", "document_key"}:
        raise ValueError("Invalid promotional observation.")
    url, kind, close = (sample.get(k) for k in ("url", "kind", "close_label"))
    if (not isinstance(url, str) or not any(safe_page(site, url) == url for site in SITES)
            or not isinstance(kind, str) or kind not in _KINDS
            or not isinstance(close, str) or close.strip().lower() not in _CLOSE):
        raise ValueError("Unrecognized promotional observation.")
    return json.dumps([url, _title_key(sample.get("title")), _CLOSE[close.strip().lower()], kind],
                      ensure_ascii=True, separators=(",", ":"))


# This script returns the element reference itself using WebDriver
# serialization; it never calls click, dispatches events, navigates, submits
# forms, extracts input values, dismisses any overlay, or pokes browser state.
SCAN_PROMO = r"""
const expected = arguments[0];
const samePage = () => location.origin + location.pathname === expected;
const docKey = () => String(performance.timeOrigin) + ':' +
    (window.navigation && window.navigation.currentEntry ? window.navigation.currentEntry.key : '');
if (!samePage()) return null;
const first = (root, selector, limit) => Array.prototype.slice.call(root.querySelectorAll(selector), 0, limit);
const visibility = el => {
    if (!el || !el.getClientRects().length || el.closest('[hidden],[inert],[aria-hidden=true]')) return false;
    const style = getComputedStyle(el);
    return style.visibility === 'visible' && style.display !== 'none' &&
        (!el.checkVisibility || el.checkVisibility({opacityProperty:true,visibilityProperty:true}));
};
const text = (value, cap=450) => String(value || '').replace(/\s+/g, ' ').trim().slice(0, cap);
const copy = el => text(el.getAttribute('aria-label') || el.getAttribute('title') || el.innerText);
const heading = 'h1,h2,h3,h4,h5,h6,[role=heading]';
const modal = 'dialog[open],[role=dialog],[role=alertdialog],[aria-modal=true],.modal,.popup,.rag-popup,.promo-modal';
const protectNodes = 'input[type=password],input[autocomplete=one-time-code],input[autocomplete^=cc-],iframe[title*=captcha i],iframe[src*=captcha i],#challenge-form';
const protect = /\b(?:captcha|human verification|verify (?:that )?you are human|verification required|security check|security challenge|unusual traffic|checking your browser|access denied|not available in your|restricted location|location required|enable location|identity verification|age verification|(?:verify|confirm) (?:your )?(?:identity|age|location|account)|must be at least \d{2}|date of birth|phone number|account settings|enter your password|log in|sign in|reset password|terms (?:have changed|of use)|accept terms|cookie consent|responsible (?:gaming|play)|self.exclusion)\b/i;
const transaction = /\b(?:checkout|order summary|confirm(?: your)? (?:purchase|payment|order|bet|wager)|payment method|payment details|billing address|card number|credit card|cvv|transaction|cashier|deposit funds|withdraw(?:al)?|redeem (?:offer|prize|coins)|confirm redemption)\b/i;
const activeGame = /\b(?:active wager|place (?:a |your )?bet|bet amount|current bet|wager amount|bet size|spin cost|per spin|per bet|cash out|auto ?spin|auto ?play|reels? in progress|spin in progress|game in progress|game round|play history|bet history|paylines|payout table|win lines|credit balance|remaining spins|spins remaining|spin again|roll again|feature in progress|potential payout|adjust (?:your )?stake)\b/i;
const ad = /\b(?:promotion|limited[ -]time|special (?:offer|deal)|exclusive offer|sponsored|promo(?:tional)? offer|featured offer|offer|sale|deal|save today|flash event|seasonal event|bonus event|new promotion)\b/i;
const wheel = /\b(?:wheel|spins?|spinner)\b/i;
const price = /(?:[$€£]\s*\d{1,4}(?:[.,]\d{2})?\b|\b\d{1,4}(?:[.,]\d{2})?\s*(?:USD|CAD|EUR|GBP)\b)/i;
const sensitive = first(document,protectNodes,121);
if (sensitive.length > 120 || sensitive.some(visibility)) return null;
const headingNodes = first(document,heading,101);
if (headingNodes.length > 100) return null;
const primary = headingNodes.filter(visibility).map(copy);
if (primary.some(t=>protect.test(t) || transaction.test(t) || activeGame.test(t))) return null;
// Private form fields and live game markers are never treated as promotional
// overlays. Only observable rendered state is checked, not game logic.
const activeNodes = '[data-wager-active="true"],[data-game-active="true"],[data-game-state="playing" i],[data-game-state="in-progress" i],iframe[title*=game i],iframe[title*=slot i],iframe[title*=wheel i],input[name*=wager i],input[name=bet i]';
const gameNodes = first(document,activeNodes,81);
if (gameNodes.length > 80 || gameNodes.some(visibility)) return null;
const possible = first(document,modal,121);
if (possible.length > 120) return null;
const dialogs = possible.filter(visibility);
if (dialogs.length !== 1) return null; // never guess which overlay is foreground
const panel = dialogs[0];
const surface = text(panel.innerText,1001);
if (!surface || surface.length > 1000 ||
    protect.test(surface) || transaction.test(surface) || activeGame.test(surface)) return null;
const fields = first(panel,'input,select,textarea,iframe,canvas,video',36);
if (fields.length > 35 || fields.some(visibility)) return null;
const panelHeadings = first(panel,heading,21);
if (panelHeadings.length > 20) return null;
const titled = panelHeadings.filter(visibility).map(copy).filter(Boolean);
const attrTitle = text(panel.getAttribute('aria-label'),76);
const title = attrTitle || (titled.length === 1 ? titled[0] : '');
const normalizedTitle = title.toLowerCase().replace(/’/g,"'").replace(/!+$/,'').trim();
const giftPromo = /^(?:santa's )?gift trail$/.test(normalizedTitle) &&
    /\b(?:unwrap|gift tier|for)\b/i.test(surface) && price.test(surface);
if (!ad.test(surface) && !giftPromo) return null;
const titleWords = new Set(TITLE_WORDS);
const words = normalizedTitle.match(/[a-z]+/g) || [];
if (!title || title.length > 75 || !/^[a-z '-]+$/.test(normalizedTitle) || !words.length ||
    words.length > 9 || (!giftPromo && (!words.every(t=>titleWords.has(t)) ||
    !/\b(?:offer|promo(?:tion)?s?|event|sale|bonus|wheel|deal|news|update)\b/.test(normalizedTitle)))) return null;
const isWheel = wheel.test(surface);
const pricedWheel = isWheel && price.test(surface);
// A wheel promotion with spin/play controls must have an explicit priced
// marketing offer; a free or active wheel needs human handling.
const buttonNodes = first(panel,'button',101);
if (buttonNodes.length > 100) return null;
const buttons = buttonNodes.filter(visibility);
const isAction = /^\s*(?:spin|play|roll|deal)(?: now)?\s*$/i;
if (isWheel && !pricedWheel && buttons.some(b=>isAction.test(copy(b)))) return null;
const normalizeClose = raw => {
    const label = text(raw,32).toLowerCase();
    if (['close','×','✕','✖'].includes(label)) return 'Close';
    return label === 'dismiss' ? 'Dismiss' : '';
};
const matches = [];
for (const b of buttons) {
    if (b.form || b.closest('form,a,[role=link]') || b.matches(':disabled,[aria-disabled=true]') ||
        b.hasAttribute('form') || b.hasAttribute('formaction') || b.hasAttribute('href') ||
        b.hasAttribute('data-href') || b.hasAttribute('data-url') || b.hasAttribute('data-target') ||
        b.hasAttribute('popovertarget') || b.hasAttribute('commandfor') ||
        (b.hasAttribute('type') && b.getAttribute('type').toLowerCase() !== 'button')) continue;
    const label = normalizeClose(copy(b));
    if (!label) continue;
    const displayed = text(b.innerText,32);
    // A contradictory CTA under a Close aria label is not a close button.
    if (displayed && !normalizeClose(displayed)) continue;
    const titleLabel = b.getAttribute('title');
    if (titleLabel && !normalizeClose(titleLabel)) continue;
    const clickCode = b.getAttribute('onclick') || '';
    if (/\b(?:fetch|location|submit|open|navigate|assign|replace|purchase|buy|spin|play|verify)\b/i.test(clickCode)) continue;
    if (getComputedStyle(b).pointerEvents === 'none') continue;
    const r = b.getBoundingClientRect();
    const cx = r.left + r.width/2, cy = r.top + r.height/2;
    if (cx < 0 || cy < 0 || cx >= innerWidth || cy >= innerHeight) continue;
    const hit = document.elementFromPoint(cx,cy);
    if (!hit || !b.contains(hit)) continue;
    matches.push([b,label]);
}
if (matches.length !== 1 || !samePage()) return null;
return {url:expected,title,close_label:matches[0][1],kind:pricedWheel?'paid_wheel_offer':'promo',
        target:matches[0][0],panel,document_key:docKey()};
""".replace("TITLE_WORDS", json.dumps(sorted(_TITLE_WORDS)), 1)


# Reuse the exact same no-access/no-game guard in post-close verification.
# A vanished selector or failed candidate scan alone never proves dismissal.
CLOSED_PROMO = SCAN_PROMO.split("const possible =", 1)[0] + r"""
const previousKey = arguments[1], previousPanel = arguments[2];
if (docKey() !== previousKey) return false;
if (previousPanel && previousPanel.isConnected && visibility(previousPanel)) return false;
const dialogs = first(document,modal,121);
return dialogs.length <= 120 && !dialogs.some(visibility) && samePage() && docKey() === previousKey;
"""


def scan_popup(browser, site):
    """Read only an allowlisted page; return a validated observation or None."""
    from teach_capture import _browser_url, safe_page
    try:
        current = safe_page(site, _browser_url(browser))
        if not current:
            return None
        result = browser.execute_script(SCAN_PROMO, current)
        if (not isinstance(result, dict) or result.get("url") != current
                or result.get("target") is None or result.get("panel") is None
                or not isinstance(result.get("document_key"), str)
                or not result["document_key"] or len(result["document_key"]) > 100):
            return None
        # No recorded selector or JS task description can bypass this schema.
        popup_key(result)
        return result
    except Exception:
        return None


def popup_closed(browser, site, before):
    """Verify disappearance of the original panel on the same safe document."""
    from teach_capture import _browser_url, safe_page
    try:
        popup_key(before)
        url = safe_page(site, _browser_url(browser))
        doc_key, panel = before.get("document_key"), before.get("panel")
        if (not url or url != before["url"] or not isinstance(doc_key, str)
                or not doc_key or len(doc_key) > 100 or panel is None):
            return False
        try:
            return browser.execute_script(CLOSED_PROMO, url, doc_key, panel) is True
        except Exception as exc:
            # WebDriver refuses to deserialize a detached element. Only that
            # specific condition allows a separate, fresh no-overlay check.
            from selenium.common.exceptions import StaleElementReferenceException
            if not isinstance(exc, StaleElementReferenceException):
                return False
            return browser.execute_script(CLOSED_PROMO, url, doc_key, None) is True
    except Exception:
        return False
