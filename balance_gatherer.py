# CasinoClaim: best-effort, read-only SC observations from existing sessions.

from contextlib import contextmanager
import logging
import math
import time
from urllib.parse import urlsplit

LOG = logging.getLogger(__name__)
_MAX_SC = 100_000_000
_sources = {}
_sink = None

# Different site names used in Discord are not different wallets.
_COMMAND_KEYS = {"fortunewins": "fortunecoins", "zulacasino": "zula", "luckyparty": "luckparty"}
_PRIVATE_BROWSERS = frozenset({
    "americanluck", "fortunecoins", "luckparty", "modo", "sportzino", "spree",
    "winbonanza", "yaycasino", "zula",
})

# ───────────────────────────────────────────────────────────
# Visible, first-party balance candidates
# ───────────────────────────────────────────────────────────

_PAGE_GUARD = r"""
const expected = arguments[0];
if (location.protocol !== 'https:' || (location.port && location.port !== '443') ||
    location.hostname.replace(/^www\./,'') !== expected ||
    /\/(?:login|log-in|sign-?in|register|sign-?up|auth|checkout|payment|deposit|verification|reset-password)(?:\/|$)/i.test(location.pathname)) return null;
const visible = node => {
    if (!node || !node.getClientRects().length || node.closest('[hidden],[inert],[aria-hidden="true"]')) return false;
    if (typeof node.checkVisibility === 'function' && !node.checkVisibility({checkOpacity:true,checkVisibilityCSS:true})) return false;
    const style = getComputedStyle(node);
    return style.display !== 'none' && style.visibility === 'visible' && style.opacity !== '0';
};
const clean = value => String(value || '').replace(/\s+/g, ' ').trim();
const nodes = (root, selector) => [...root.querySelectorAll(selector)];
const text = node => clean(node.innerText);
const visibleOne = selector => nodes(document, selector).some(visible);
const authHeader = 'header,nav,[role="banner"],[data-testid*="wallet" i],[data-testid*="balance" i],' +
    '[class*="user-balance" i],[class*="wallet-balance" i],[class*="wallet" i]';
const pageTitle = document.title || '';
if (/^(?:just a moment|access denied|403 forbidden|security verification)\b/i.test(pageTitle) ||
    visibleOne('#challenge-form,input[type="password"],input[autocomplete="one-time-code"]')) return null;
const danger = /\b(?:buy|purchase|checkout|order summary|payment method|add funds|deposit|bonus|offer|minimum|maximum|pending|wagers?|prize|package|payout|reward)\b/i;
const modalSelector = 'dialog[open],[role="dialog"],[aria-modal="true"]';
const unsafeModal = nodes(document,modalSelector).some(el => visible(el) &&
    /\b(?:checkout|payment method|order summary|verify (?:that )?you are human|sign in to your account|log in to your account)\b/i.test(text(el).slice(0,1600)));
if (unsafeModal) return null;
const buttons = 'button,[role="button"],a,[role="tab"],[role="radio"]';
const name = el => clean(el.getAttribute('aria-label') || text(el) || el.getAttribute('title'));
const topControls = nodes(document, authHeader).slice(0,40).flatMap(el=>nodes(el, buttons).slice(0,80)).filter(visible);
const signedOut = topControls.some(el=>/^(?:log ?in|sign ?in|sign ?up|register|join now)$/i.test(name(el)));
const signedIn = topControls.some(el=>/^(?:(?:open |my |user )?(?:profile|account|account menu|user menu)|log ?out|sign ?out)$/i.test(name(el))) ||
    visibleOne('[data-testid="user-menu"],[data-testid="profile-menu"],[data-testid="account-menu"]');
if (signedOut && !signedIn) return null;
"""

_VISIBLE_BALANCES = _PAGE_GUARD + r"""
const sc = '(?:SC|sweep(?:s|stakes)? coins?)';
const num = '((?:\\d{1,3}(?:,\\d{3})+|\\d{1,9})(?:\\.\\d{1,2})?)';
const separator = '\\s*(?::|–|—|\\s)\\s*';
const redeem = '(?:redeemable(?: balance)?(?: ' + sc + ')?|available (?:to redeem|for redemption)(?: ' + sc + ')?|cashable(?: ' + sc + ')?)';
const account = '(?:(?:total |account |current |available )?' + sc + '(?: (?:account |total )?balance)|' +
    '(?:(?:account|total|current|wallet) )?balance(?: (?:in )?' + sc + ')?)';
const scRe = new RegExp('\\b' + sc + '\\b','i');
const gcRe = /\b(?:GC|gold coins?)\b/i;
const kindRules = {
    balance: new RegExp('^' + account + '$','i'),
    redeemable: new RegExp('^' + redeem + '(?: balance)?$','i'),
};
const inlineRules = {
    balance: new RegExp('^' + account + separator + '(?:' + sc + '\\s*)?' + num + '(?:\\s*' + sc + ')?$','i'),
    redeemable: new RegExp('^' + redeem + '(?: balance)?' + separator + '(?:' + sc + '\\s*)?' + num + '(?:\\s*' + sc + ')?$','i'),
};
const amountOnly = new RegExp('^(?:' + sc + '\\s*)?' + num + '(?:\\s*' + sc + ')?$','i');
const currencyIcon = 'img[alt],img[title],svg[aria-label],[role="img"][aria-label]';
const iconText = el => nodes(el,currencyIcon).filter(visible).map(x=>clean(x.getAttribute('alt')||x.getAttribute('aria-label')||x.getAttribute('title'))).join(' ');
const explicitSC = (el, value) => scRe.test(value + ' ' + iconText(el) + ' ' +
    clean(el.getAttribute('data-currency')) + ' ' + clean(el.getAttribute('aria-label')));
const promoted = el => !!el.closest('[data-testid*="product" i],[data-testid*="offer" i],' +
    '[data-testid*="reward" i],[class*="coin-store-reward" i],[class*="coin-store-package" i],form');
const wallet = 'header,nav,[role="banner"],[data-testid*="wallet" i],[data-testid*="balance" i],' +
    '[class*="wallet" i],[class*="balance" i],[data-currency]';
const scope = el => el.closest(wallet);
const bounded = el => {
    const t = text(el);
    return t.length>0 && t.length<=150 ? t : '';
};
const rows = {balance:[],redeemable:[]};
const emit = (key, match, score) => {
    if (!match) return;
    const n = Number(match[1].replace(/,/g,''));
    if (Number.isFinite(n) && n>=0 && n<=100000000 && (n!==0 || signedIn || score>=90)) rows[key].push([n,score]);
};
const roots = nodes(document,wallet).filter(visible).slice(0,120);
const entries = new Set(roots);
for (const root of roots) {
    for (const el of nodes(root,'div,span,p,dd,dt,label,output,strong,b,small,button,[aria-label],[data-testid]').slice(0,500)) {
        entries.add(el);
        if (entries.size >= 3000) break;
    }
    if (entries.size >= 3000) break;
}
for (const el of entries) {
    if (!visible(el) || promoted(el)) continue;
    const value=bounded(el), aria=clean(el.getAttribute('aria-label')), title=clean(el.getAttribute('title'));
    const ref=clean(el.getAttribute('aria-labelledby'));
    const party=ref && !ref.includes(' ') ? document.getElementById(ref) : null;
    const related=party && scope(el)===scope(party) ? clean(party.textContent).slice(0,100) : '';
    const index = clean(el.getAttribute('data-testid')).toLowerCase();
    const symbols = value + ' ' + iconText(el) + ' ' + aria;
    for (const key of ['balance','redeemable']) {
        for (const content of [value,aria,title]) {
            if (!content || content.length>150 || (gcRe.test(content) && !scRe.test(content))) continue;
            const m=inlineRules[key].exec(content);
            // "Redeemable 12 USD" fails the numeric grammar; an unqualified
            // Redeemable 12 also needs independent SC evidence in its row.
            if (m && (scRe.test(content) || explicitSC(el, symbols))) emit(key,m,100);
        }
        const labelled = [value,aria,title,related].some(x=>kindRules[key].test(x));
        const testid = key==='redeemable' ? /^(?:sc-)?(?:redeemable|cashable)(?:-sc)?-balance$/i :
            /^(?:sc-balance|sweeps?-coins?-balance|total-sc|account-sc-balance|sc-wallet-balance)$/i;
        if (testid.test(index) && (index.includes('sc') || index.includes('sweep') || explicitSC(el,symbols))) {
            emit(key, amountOnly.exec(value), 95);
        }
        if (!labelled) continue;
        if (kindRules[key].test(related) && (scRe.test(related) || explicitSC(el,symbols)))
            emit(key,amountOnly.exec(value),94);
        if ([aria,title].some(x=>kindRules[key].test(x)) && explicitSC(el,symbols))
            emit(key,amountOnly.exec(value),94);
        // Adjacent amount: stay in the same small wallet row, never pair
        // against an entire header or a neighboring currency/wallet.
        const parent=el.parentElement;
        if (!parent || !scope(parent) || parent.matches('header,nav,[role="banner"]')) continue;
        const peers = [el.nextElementSibling];
        if (parent.tagName==='DL' || el.tagName==='DT') peers.push(parent.querySelector('dd'));
        for (const peer of new Set(peers.filter(Boolean))) {
            if (!visible(peer) || promoted(peer) || gcRe.test(text(peer) + ' ' + iconText(peer))) continue;
            if (scRe.test(value+' '+aria+' '+title) || explicitSC(peer,text(peer)) ||
                (explicitSC(parent, '') && !gcRe.test(text(parent)+' '+iconText(parent)))) {
                emit(key,amountOnly.exec(bounded(peer)),92);
            }
        }
    }
    // Compact header readout with a real currency icon, e.g. SC [0.65].
    // Never turn a plain, unlabeled number, GC, or a coin-store price into SC.
    if (!signedIn || !value || danger.test(value) || danger.test(aria) ||
        /redeemable|cashable|available (?:to redeem|for redemption)/i.test(symbols) ||
        !explicitSC(el,symbols) || gcRe.test(symbols)) continue;
    if ((el.closest('header,nav,[role="banner"]') || scope(el)) &&
        !el.matches('header,nav,aside,[role="banner"]') &&
        (scRe.test(value) || scRe.test(iconText(el)) || scRe.test(clean(el.getAttribute('data-currency'))))) {
        emit('balance', amountOnly.exec(value), 75);
    }
}
const results = {};
for (const [key, candidates] of Object.entries(rows)) {
    if (!candidates.length) continue;
    const top = Math.max(...candidates.map(([,score])=>score));
    const peers = [...new Set(candidates.filter(([,score])=>score>=top-8).map(([value])=>value))];
    if (peers.length===1) results[key]=peers[0];
}
return results;
"""

# Zula's display selector is optional. Only a recognized pair of currency
# controls with a known selected side may be clicked, after the claim flow.
# There is no generic clicking, discovery of private endpoints, or navigation.
_ZULA_TOGGLE = _PAGE_GUARD + r"""
if (expected !== 'zulacasino.com' || !signedIn) return null;
if (nodes(document, modalSelector).some(visible)) return null;
const groups = nodes(document,
    '[data-testid*="currency-switch" i],[data-testid*="currency-toggle" i],[data-testid*="coin-switch" i],' +
    '[class*="currency-switch" i],[class*="currency-toggle" i],[class*="coin-switch" i],' +
    'header [role="tablist"],header [role="radiogroup"],nav [role="tablist"],nav [role="radiogroup"]');
const code = el => {
    const n = clean(name(el) || (el.querySelector('img[alt]')?.getAttribute('alt'))).toLowerCase();
    if (/^(?:sc|sweep(?:s|stakes)? coins?)$/.test(n)) return 'sc';
    if (/^(?:gc|gold coins?)$/.test(n)) return 'gc';
    return '';
};
const pressed = el => ['aria-selected','aria-checked','aria-pressed'].some(attr=>el.getAttribute(attr)==='true') ||
    el.matches('[data-state="active"],[data-state="checked"],[data-selected="true"],.is-active,.active');
const pairs=[];
for (const group of groups) {
    if (!visible(group) || group.closest('form') || !group.closest(authHeader)) continue;
    const controls=nodes(group,'button,[role="tab"],[role="radio"]').filter(el=>
        visible(el) && !el.disabled && el.getAttribute('aria-disabled')!=='true' && !el.closest('a,form') &&
        (!el.hasAttribute('type') || el.getAttribute('type')==='button'));
    if (controls.length!==2) continue;
    const sc=controls.find(el=>code(el)==='sc'), gc=controls.find(el=>code(el)==='gc');
    if (sc && gc && pressed(sc)!==pressed(gc) && !pairs.some(row=>row.sc===sc && row.gc===gc))
        pairs.push({sc,gc,selected:pressed(sc)?'sc':'gc'});
}
return pairs.length===1 ? pairs[0] : null;
"""


def _hostname(lobby_url):
    try:
        url = urlsplit(lobby_url or "")
        if url.scheme == "https" and url.port in (None, 443) and not (url.username or url.password):
            return (url.hostname or "").removeprefix("www.")
    except (TypeError, ValueError):
        pass
    return ""


def read_visible_balances(driver, lobby_url):
    """Read only visible account totals on this casino's verified HTTPS origin."""
    hostname = _hostname(lobby_url)
    if not hostname or driver is None:
        return {}
    try:
        amounts = driver.execute_script(_VISIBLE_BALANCES, hostname)
    except Exception:
        return {}
    if not isinstance(amounts, dict):
        return {}
    return {key: value for key, value in amounts.items()
            if key in {"balance", "redeemable"} and type(value) in (int, float)
            and 0 <= value <= _MAX_SC and math.isfinite(value)}


def _toggle(driver):
    try:
        result = driver.execute_script(_ZULA_TOGGLE, "zulacasino.com")
    except Exception:
        return None
    if isinstance(result, dict) and result.get("selected") in {"sc", "gc"}:
        return result
    return None


_ZULA_CLOSE_STORE = _PAGE_GUARD + r"""
if (expected !== 'zulacasino.com' || !signedIn) return null;
const roots = nodes(document, modalSelector + ',[data-sentry-component="CoinStoreDialog"],.new-coin-store-dialog')
    .filter(el=>visible(el) && /\bcoin store\b/i.test(text(el)) && /\bdaily bonus\b/i.test(text(el)));
const choices = [...new Set(roots.flatMap(root=>nodes(root,'button').filter(el=>
    visible(el) && !el.disabled && !el.closest('form,a') && el.getAttribute('aria-disabled')!=='true' &&
    (!el.hasAttribute('type') || el.getAttribute('type')==='button') &&
    /^(?:close(?: (?:coin store|dialog))?|×|✕)$/i.test(name(el)))))];
return choices.length===1 ? choices[0] : null;
"""


def _close_zula_store(driver):
    """Close only Zula's positively identified Coin Store, after its job."""
    try:
        button = driver.execute_script(_ZULA_CLOSE_STORE, "zulacasino.com")
        if button is not None:
            button.click()
            return True
    except Exception:
        pass
    return False


def _read_zula_sc_view(driver, lobby_url, *, pause=time.sleep):
    """Temporarily select SC, verify the selected state, then restore GC."""
    before = _toggle(driver)
    reopened_header = False
    if not before and _close_zula_store(driver):
        reopened_header = True
        # A store scroller can keep the underlying header inert. Wait at
        # most 750 ms for its ordinary close animation before reading it.
        for _ in range(3):
            pause(0.25)
            before = _toggle(driver)
            if before:
                break
    if not before:
        return read_visible_balances(driver, lobby_url) if reopened_header else {}
    if before["selected"] == "sc":
        return read_visible_balances(driver, lobby_url)
    if before.get("sc") is None:
        return {}
    values = {}
    try:
        before["sc"].click()
        # React may switch the selected tab before updating the wallet. Prefer
        # the most recent stable reading from the selected view, not the first.
        last = None
        for _ in range(4):
            pause(0.25)
            changed = _toggle(driver)
            reading = (read_visible_balances(driver, lobby_url)
                       if changed and changed["selected"] == "sc" else {})
            if reading and reading == last:
                values = reading
            else:
                values = {}
            last = reading
    except Exception:
        pass
    finally:
        after = _toggle(driver)
        if after and after["selected"] == "sc" and after.get("gc") is not None:
            try:
                after["gc"].click()
            except Exception:
                LOG.debug("[Balances] Zula currency display could not be restored")
    # A top-level SC number is not automatically a redeemable balance.
    return values


# ───────────────────────────────────────────────────────────
# Run integration / persistence
# ───────────────────────────────────────────────────────────

def configure_balance_gatherer(catalog, sink):
    """Enable observations only while the private dashboard is active."""
    global _sources, _sink
    _sources = {row["id"]: row["url"] for row in catalog if row.get("url") and row.get("mode") in {"auto", "command"}}
    _sink = sink


def manual_balance_site(command):
    name = getattr(command, "name", "")
    return _COMMAND_KEYS.get(name, name)


def capture_balance(site, driver, *, allow_display_switch=False):
    lobby = _sources.get(site)
    sink = _sink
    if not lobby or sink is None or driver is None:
        return
    try:
        values = read_visible_balances(driver, lobby)
        if allow_display_switch and site == "zula" and len(values) < 2:
            switched = _read_zula_sc_view(driver, lobby)
            values.update(switched)
        if values:
            sink(site, **values)
    except Exception as error:
        # Telemetry is never allowed to change the claim result or fail a job.
        LOG.warning("[Balances] %s observation skipped (%s)", site, type(error).__name__)


def capture_shared_balance(site, driver):
    if site not in _PRIVATE_BROWSERS:
        capture_balance(site, driver)


def capture_browser_balance(site, browser, *, allow_display_switch=False):
    if _sink is not None and site in _sources:
        try:
            capture_balance(site, browser.driver, allow_display_switch=allow_display_switch)
        except Exception as error:
            LOG.debug("[Balances] %s browser unavailable (%s)", site, type(error).__name__)


@contextmanager
def balance_browser(browser_manager, site):
    """Observe the same authenticated SeleniumBase window before it closes."""
    with browser_manager as browser:
        try:
            yield browser
        finally:
            capture_browser_balance(site, browser, allow_display_switch=(site == "zula"))
