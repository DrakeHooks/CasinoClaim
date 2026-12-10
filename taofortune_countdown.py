"""Read the first-party Tao Fortune Daily Streak clock without clicking."""

import re

from selenium.common.exceptions import WebDriverException

TAO_COUNTDOWN_DOM = r"""
if (location.protocol !== 'https:' || (location.port && location.port !== '443') ||
    !['taofortune.com','www.taofortune.com'].includes(location.hostname) ||
    !/^\/(?:[a-z]{2}(?:-[a-z]{2})?\/)?(?:promotions\/?|lobby\/?)?$/i.test(location.pathname)) return null;

const clean = value => String(value || '').replace(/\s+/g, ' ').trim();
const words = el => clean(el.innerText ?? el.textContent);
const all = (root, sel) => [...root.querySelectorAll(sel)];
const visible = el => {
    if (!el.getClientRects().length ||
        el.closest('[hidden],[inert],[aria-hidden="true"]')) return false;
    for (let p = el; p && p !== document.body; p = p.parentElement) {
        const css = getComputedStyle(p);
        if (css.visibility !== 'visible' || css.display === 'none' || Number(css.opacity) === 0) return false;
    }
    return true;
};
const painted = el => {
    if (!visible(el)) return false;
    const b = el.getBoundingClientRect();
    const x = b.left + b.width / 2, y = b.top + b.height / 2;
    const hit = document.elementFromPoint(x, y);
    return !!hit && (el.contains(hit) || (hit.contains(el) && getComputedStyle(el).pointerEvents === 'none'));
};
const gate = '#challenge-form,input[type="password"],input[autocomplete="one-time-code"],' +
    'iframe[src*="challenges.cloudflare.com" i],iframe[title*="captcha" i],iframe[title*="payment" i]';
const layers = 'dialog[open],[role="dialog"],[role="alertdialog"],[aria-modal="true"]';
const guarded = /\b(?:verify (?:that )?you are human|(?:human|identity|location|security|age) verification|access denied|session expired|payment method|billing address|order summary|responsible gaming|reality check)\b/i;
if (/^(?:just a moment|access denied|403 forbidden|request blocked)\b/i.test(document.title) ||
    all(document, gate).some(visible) ||
    all(document, layers + ',h1,h2,[role="alert"]').some(el => visible(el) && guarded.test(words(el).slice(0,2400))))
    return null;

const fields = 'h1,h2,h3,h4,[role="heading"],div,p,span,small,strong,label,time,output,[role="timer"],button';
const exactTitle = /^daily streak[!.]?$/i;
const exactDay = /^day\s+(\d{1,2})$/i;
const ready = /^ready\s+in\s*:?\s*(\d{1,2}\s*h\s*:?\s*\d{1,2}\s*m\s*:?\s*\d{1,2}\s*s|\d{1,2}\s*:\s*\d{2}\s*:\s*\d{2})$/i;
const paid = /\b(?:final deal|daily drop|buy now|purchase|special offer|offer ends|play games)\b|\$\s*\d/i;
const action = 'button,[role="button"],[data-tid="dailyRewards_modal_play_collect"]';
const activeCollect = el => painted(el) && !el.disabled &&
    !el.closest('[disabled],[aria-disabled="true"],[data-disabled="true"],[aria-busy="true"],.disabled,.is-disabled') &&
    getComputedStyle(el).pointerEvents !== 'none' &&
    (el.matches('[data-tid="dailyRewards_modal_play_collect"]') ||
     /^(?:collect|claim)(?: now| reward| bonus)?[!.]?$/i.test(clean(el.getAttribute('aria-label') || words(el))));

const clocks = new Set();
for (const title of all(document, fields).filter(el => exactTitle.test(words(el)) && painted(el))) {
    for (let scope = title.parentElement, depth = 0; scope && depth < 11; scope = scope.parentElement, depth++) {
        if (scope.matches('body,html,main,header,nav,footer,[role="main"]')) break;
        const panel = words(scope);
        if (panel.length > 3200 || guarded.test(panel)) break;
        const nodes = all(scope, fields);
        const days = nodes.filter(el => exactDay.test(words(el)) && visible(el));
        if (!days.length) continue;
        // A custom portal can omit dialog roles. Require actual progress
        // evidence in that case, not just a promotion titled Daily Streak.
        const progress = [...panel.matchAll(/(?:you['’]?re on day\s+(\d{1,2})|\bday\s+(\d{1,2})\s*\/\s*\d{1,2}\b)/gi)];
        const current = new Set(progress.map(m => Number(m[1] || m[2])));
        if (!scope.closest(layers) && !current.size) continue;
        if (current.size > 1 || all(scope, action).some(activeCollect)) break;
        const nextDay = current.size ? [...current][0] + 1 : null;
        const matches = nodes.filter(el => ready.test(words(el)) && painted(el));
        for (const timer of matches) {
            // First enclosing card with its own exact day heading. If we see
            // multiple days before finding it, this is not a scoped clock.
            for (let card = timer.parentElement; card && card !== scope; card = card.parentElement) {
                const dayNumbers = new Set(days.filter(el => card.contains(el))
                    .map(el => Number(words(el).match(exactDay)[1])));
                if (!dayNumbers.size) continue;
                const day = [...dayNumbers][0];
                if (dayNumbers.size === 1 && (nextDay === null || day === nextDay) &&
                    !paid.test(words(card)) && !/\b(?:claimed|already collected)\b/i.test(words(card))) {
                    const parsed = words(timer).match(ready)[1].match(/\d+/g).map(Number);
                    const [h,m,s] = parsed;
                    if (h < 48 && m < 60 && s < 60 && h + m + s > 0)
                        clocks.add([h,m,s].map(n => String(n).padStart(2,'0')).join(':'));
                }
                break;
            }
        }
        if (matches.length || scope.matches(layers)) break;
    }
}
return clocks.size === 1 ? [...clocks][0] : null;
"""

_CLOCK = re.compile(r"[0-4][0-9]:[0-5][0-9]:[0-5][0-9]", re.ASCII)


def read_daily_streak_countdown(driver):
    """Return a normalized duration only from a visible, unambiguous streak."""
    try:
        value = driver.execute_script(TAO_COUNTDOWN_DOM)
    except (AttributeError, WebDriverException):
        return None
    if isinstance(value, str) and _CLOCK.fullmatch(value) and int(value[:2]) < 48 and value != "00:00:00":
        return value
    return None
