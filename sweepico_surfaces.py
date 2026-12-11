"""Read Sweepico's Daily Login unlock and account entries without UI changes."""

import re
import time

from selenium.common.exceptions import WebDriverException


DAILY_LOGIN_XPATH = "/html/body/div[1]/div/div/main/div/div[1]/div[4]/div/div[7]/div/div/div/div/div[2]"
SWEEPICO_OBSERVATION = r"""
const [task, xpath] = arguments;
if (location.protocol !== 'https:' || (location.port && location.port !== '443') ||
    !['sweepico.com', 'www.sweepico.com'].includes(location.hostname)) return {state:'protected'};
const clean = v => String(v ?? '').replace(/\s+/g, ' ').trim();
const shown = e => e && e.getClientRects().length &&
    !e.closest('[hidden],[inert],[aria-hidden="true"]') &&
    e.checkVisibility?.({checkOpacity:true,checkVisibilityCSS:true}) !== false &&
    getComputedStyle(e).visibility === 'visible';
const all = (root, selector) => [...root.querySelectorAll(selector)].filter(shown);
const words = e => clean(e.innerText);
const gate = /^(?:just a moment|access denied|(?:403 )?forbidden|security verification|sorry, you have been blocked|verify (?:that )?you are human|please verify (?:that )?you are human|(?:identity|location) verification|checkout|order summary|payment (?:details|method))\b/i;
if (gate.test(document.title) ||
    all(document, 'input[type=password],input[autocomplete=one-time-code],input[autocomplete^=cc-],'+
       '#challenge-form,iframe[title*=captcha i],iframe[src*="challenges.cloudflare.com" i]').length ||
    all(document, 'h1,h2,h3,[role=alert],[role=dialog]').some(e => gate.test(words(e))))
    return {state:'protected'};
const modal = 'dialog,[role=dialog],[aria-modal=true],.modal,.popup';

if (task === 'wallet') {
    if (!/^\/(?:lobby|promotions)?\/?$/.test(location.pathname)) return {state:'missing'};
    const signIn = '[data-tid=header-login-btn],[data-testid=header-login-btn]';
    if (all(document, signIn).length) return {state:'protected'};
    const header = 'header,[role=banner],nav,.balance-switcher,[data-tid=balance-switcher],[data-testid=balance-switcher]';
    const exact = '[data-tid=show-balance-entries],[data-testid=show-balance-entries]';
    const amount = v => {
        const match = clean(v).match(/^(?:(?:sc|sweeps coins|entries)\s*:?\s*)?(\d+|\d{1,3}(?:,\d{3})+)(\.\d{1,2})?(?:\s*(?:sc|entries|sweeps coins))?$/i);
        if (!match) return null;
        const n = Number(match[1].replace(/,/g,'')+(match[2]||''));
        return n <= 1e8 ? n : null;
    };
    const values = new Set();
    const consider = e => {
        if (e.closest(modal)) return;
        const n = amount(words(e));
        if (n !== null) values.add(n);
    };
    const icon = 'img[alt=entries i],img[alt="sweeps coins" i],img[src*="/balance/entries.svg"]';
    for (const node of all(document, exact)) {
        if (node.closest(header) || node.closest('#entries-container')) consider(node);
    }
    // If the test ID changes, demand a currency icon/label inside the
    // account switcher. Promo amounts and the GC row are never candidates.
    for (const row of all(document, '#entries-container,.prize.entries,[role=option],[role=menuitem]')) {
        if (!row.matches('#entries-container') && !row.closest(header)) continue;
        if (!all(row, icon).length && !/^(?:entries|sweeps coins|sc)$/i.test(clean(row.getAttribute('aria-label'))))
            continue;
        const marked = all(row, '.number,[data-balance]');
        for (const n of marked.length ? marked : all(row, 'span,div').filter(e => !e.firstElementChild)) consider(n);
    }
    return values.size === 1 ? {state:'ready',value:[...values][0]} :
        {state:values.size ? 'conflict' : 'missing'};
}
if (task !== 'timer' || !/^\/promotions\/?$/i.test(location.pathname)) return {state:'missing'};

const next = /^next in\s*[:–-]?\s*/i;
const parse = text => {
    if (!next.test(text)) return null;
    const raw = text.replace(next,'').replace(/\s/g,'');
    const hms = raw.match(/^(\d{1,2})h(\d{1,2})m(\d{1,2})s$/i) ||
        raw.match(/^(\d{1,2}):([0-5]\d):([0-5]\d)$/);
    if (!hms) return null;
    const [h,m,s] = hms.slice(1).map(Number);
    if (!(h || m || s) || h > 24 || m > 59 || s > 59 || (h === 24 && (m || s))) return null;
    return [h,m,s].map(n => String(n).padStart(2,'0')).join(':');
};
const daily = /^daily login$/i;
const action = '[data-tid=promo-btn-daily-login],[data-testid=promo-btn-daily-login]';
const candidates = new Set();
const pathNode = document.evaluate(xpath, document, null, XPathResult.FIRST_ORDERED_NODE_TYPE, null).singleNodeValue;
const main = document.querySelector('main,[role=main]');
if (!main) return {state:'missing'};
for (const heading of all(main, 'h1,h2,h3,h4,h5,[role=heading],div,span,p,strong').filter(e => daily.test(words(e)))) {
    if (heading.closest(modal)) continue;
    for (let card=heading.parentElement, depth=0; card && card !== main && depth<10; card=card.parentElement, depth++) {
        const copy = words(card);
        // Don't climb out into the promotions grid and borrow a neighbor's clock.
        if (copy.length > 650 || /\b(?:daily playback|bonus reactor|invite friends|personal offer|welcome back|vip status)\b/i.test(copy)) break;
        if (all(card,'h1,h2,h3,h4,h5,[role=heading]').some(h => !daily.test(words(h)))) break;
        const buttons = all(card,'button,[role=button]');
        if (buttons.length > 2) break;
        const claimed = buttons.some(b => /^claimed$/i.test(words(b)) ||
            (b.matches(action) && b.matches(':disabled,[aria-disabled=true],.disabled')));
        const active = buttons.some(b => /^(?:collect|claim)(?: now| daily (?:login|bonus|reward))?$/i.test(words(b)) &&
            !b.matches(':disabled,[aria-disabled=true],.disabled'));
        if (active) break;
        if (!claimed) continue;
        const probes = all(card,'[role=timer],time,.timer-value-fixed,[data-countdown],div,span,p,small').slice(0,220);
        if (shown(pathNode) && card.contains(pathNode)) probes.unshift(pathNode);
        const found = new Set();
        for (const probe of probes) {
            if (probe.closest(modal)) continue;
            const value = parse(words(probe)) || parse(clean(probe.getAttribute('aria-label')));
            if (value) found.add(value);
        }
        if (found.size) {
            for (const value of found) candidates.add(value);
            break; // Prefer the smallest self-contained Daily Login card.
        }
        if (card.matches('article,section,[data-tid^="promo-card"]')) break;
    }
}
return candidates.size === 1 ? {state:'ready',value:[...candidates][0]} :
    {state:candidates.size ? 'conflict' : 'missing'};
"""


def _observe(driver, task):
    try:
        row = driver.execute_script(SWEEPICO_OBSERVATION, task, DAILY_LOGIN_XPATH)
    except WebDriverException:
        return {}
    return row if isinstance(row, dict) else {}


def read_daily_login_countdown(driver):
    row = _observe(driver, "timer")
    value = row.get("value")
    if (row.get("state") == "ready" and isinstance(value, str) and
            re.fullmatch(r"(?:[01][0-9]|2[0-4]):[0-5][0-9]:[0-5][0-9]", value) and
            "00:00:00" < value <= "24:00:00"):
        return value
    return None


def read_entries_wallet(driver, *, pause=time.sleep):
    """Require two consecutive readings to avoid recording a hydration placeholder."""
    previous = None
    state = "missing"
    for attempt in range(6):
        if attempt:
            pause(0.25)
        row = _observe(driver, "wallet")
        state = row.get("state", "missing")
        if state == "protected":
            break
        value = row.get("value") if state == "ready" else None
        if type(value) not in (int, float) or not 0 <= value <= 100_000_000:
            value = None
        if value is not None and value == previous:
            return value, "ready"
        previous = value
    return None, state if state in {"protected", "conflict"} else "missing"
