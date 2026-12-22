# Drake Hooks + WaterTrooper
# Casino Claim 3
# Real Prize API

import asyncio
import io
import os

import discord
from dotenv import load_dotenv
from casino_credentials import read_login
from balance_gatherer import checkpoint_wallet
from selenium.common.exceptions import WebDriverException


# ───────────────────────────────────────────────────────────
# Config & Constants
# ───────────────────────────────────────────────────────────

load_dotenv()

SITE_URL = "https://realprize.com"
LOGIN_URL = f"{SITE_URL}/#!login"
POLL_INTERVAL = 0.5
LOGIN_WAIT = 16
CLAIM_WAIT = 24
LOBBY_STABLE_POLLS = 3
MAX_POPUP_CLICKS = 8
FOLLOWUP_GRACE_POLLS = 6

CLAIMED = "Real Prize Daily Bonus Claimed!"
UNAVAILABLE = "Real Prize Daily Bonus Unavailable."
UNVERIFIED = "Real Prize Daily Bonus Unverified."
LOGIN_FAILED = "Real Prize Login Failed."


# ───────────────────────────────────────────────────────────
# Visible DOM candidacy
# ───────────────────────────────────────────────────────────

# The current frontend uses #!login, a Login With dialog, and a
# Daily Prize dialog whose action changes from Collect to Collected.
# Legacy selectors are fallbacks, not evidence unless visible and scoped.
_DOM = r"""
const norm = value => (value || '').replace(/\s+/g, ' ').trim().toLowerCase();
const text = e => norm(e.innerText || '');
const name = e => norm(e.getAttribute('aria-label') || e.innerText || e.value);
const rendered = e => {
    const box = e.getBoundingClientRect(), style = getComputedStyle(e);
    return box.width > 0 && box.height > 0 &&
        !['hidden', 'collapse'].includes(style.visibility) &&
        !e.closest('[hidden]') &&
        e.checkVisibility?.({checkOpacity: true, checkVisibilityCSS: true}) !== false;
};
const visible = e => rendered(e) && !e.closest('[aria-hidden="true"], [inert]');
const enabled = e => visible(e) && !e.closest(':disabled, [aria-disabled="true"], [aria-busy="true"]');
const all = (root, selector) => [...root.querySelectorAll(selector)].filter(visible);
const controls = 'button, a, [role="button"], input[type="submit"]';
const dialogs = '[role="dialog"], [aria-modal="true"], dialog, #daily_prize_popup';
const title = e => norm(e.getAttribute('aria-label') ||
    (e.getAttribute('aria-labelledby') || '').split(/\s+/).filter(Boolean)
        .map(id => document.getElementById(id)?.textContent || '').join(' '));
const only = elements => elements.length === 1 ? elements[0] : null;
const best = candidates => {
    const top = Math.max(...candidates.map(c => c.score));
    return only(candidates.filter(c => c.score === top))?.element || null;
};
const loginLabel = /^(login|log in|sign in)$/;
const emailLoginLabel = /^(?:(?:continue|log in|login|sign in) (?:with|via|using) )?email$/;
const dailyTitle = /^(daily (?:bonus|reward|prize)|today.s (?:daily )?(?:bonus|prize))!?$/;
const claimLabel = /^(collect|collect now|claim|claim now|collect (?:your )?daily (?:bonus|reward|prize)|claim (?:your )?daily (?:bonus|reward|prize))!?$/;
const collectedLabel = /^(?:(?:already )?(?:collected|claimed)|daily (?:bonus|reward|prize) (?:collected|claimed))!?$/;
const unrelated = /\b(welcome (?:bonus|offer)|google (?:grab|reward)|connect (?:with|your) google|purchase|checkout|buy now|order summary|payment method|free spins|scratch card|reward calendar)\b/;
const guestEntry = loginControls => loginControls.some(e =>
    ['#!login', '/#!login'].includes(e.getAttribute('href')) ||
    (e.closest('header, nav') && loginLabel.test(name(e))));
// Radix hides the authenticated top bar from assistive tech while the
// Daily Prize modal is open. It still renders, but must not be clicked.
const accountVisible = loginControls => [...document.querySelectorAll(
    '.gcnum, .myviptitle, [data-test="top-bar-menu-button"], nav[aria-label="Account navigation"]'
)].some(rendered) ||
    loginControls.some(e => /^(log out|logout|sign out)$/.test(name(e)) &&
        e.closest('header, nav, [role="menu"]'));
const sameSite = location.protocol === 'https:' &&
    ['realprize.com', 'www.realprize.com'].includes(location.hostname);
"""

_LOGIN_SCAN = _DOM + r"""
if (!sameSite) return null;
const loginControls = all(document, controls);
const passwordInputs = all(document, 'input[type="password"]')
    .filter(e => norm(e.autocomplete) !== 'new-password' && !e.readOnly && enabled(e));
const forms = [];
for (const password of passwordInputs) {
    const scope = password.form || password.closest('form, [role="dialog"], [aria-modal="true"], #login_popup, #loginpopup');
    if (!scope) continue;
    const email = only(all(scope,
        'input[type="email"], input[autocomplete="email"], input[autocomplete="username"], input[name="email" i], #poplogin_email'
    ).filter(e => !e.readOnly && enabled(e)));
    const submits = all(scope, 'button, input[type="submit"], [role="button"]')
        .filter(e => e.id === 'poploginbtn' || loginLabel.test(name(e)));
    const submit = best(submits.map(e => ({element:e,
        score:(e.id === 'poploginbtn' ? 20 : 0) + (e.type === 'submit' ? 10 : 0)})));
    if (email && submit) forms.push({email, password, submit, ready: enabled(submit)});
}
const entry = best(loginControls.filter(enabled).flatMap(e => {
    const href = e.getAttribute('href');
    if (href === '#!login' || href === '/#!login') return [{element:e, score:40}];
    if (e.matches('.site-header__login-btn.btn-login')) return [{element:e, score:30}];
    if (loginLabel.test(name(e)) && e.closest('header, nav, main')) return [{element:e, score:10}];
    return [];
}));
const emailMode = best(loginControls.filter(enabled).flatMap(e => {
    if (e.id === 'logemailnbtn') return [{element:e, score:40}];
    if (emailLoginLabel.test(name(e)) && e.closest(dialogs)) return [{element:e, score:10}];
    return [];
}));
const challenge = all(document, 'iframe[title], iframe[src]').some(e =>
    /recaptcha|hcaptcha|turnstile|challenge/i.test((e.title || '') + ' ' + (e.getAttribute('src') || ''))
    && !/badge/i.test(e.title || '') && e.getBoundingClientRect().height >= 50
    && e.getBoundingClientRect().bottom > 0) ||
    all(document, '[role="dialog"], [role="alert"]').some(e =>
        /verify (?:that )?you are human|complete (?:the |this )?(?:security check|captcha)/i.test(text(e)));
const guest = guestEntry(loginControls);
const account = accountVisible(loginControls);
const dailyModal = all(document, dialogs).some(e => dailyTitle.test(title(e)) &&
    e.querySelector('img[src*="/daily-prize/title.webp"]'));
const auth = (account || dailyModal) && !guest && !forms.length && !passwordInputs.length && !challenge;
const error = all(document, '[role="alert"]').some(e => e.closest('form, [role="dialog"]') &&
    /invalid (?:email|password|credentials)|incorrect (?:email|password|credentials)|could not log in|unable to log in|login failed|wrong password|too many attempts|account (?:locked|suspended)|verification code|verify your email/i.test(text(e)));
return {form:only(forms), entry, emailMode, auth, challenge, error};
"""

# ───────────────────────────────────────────────────────────
# Post-login popup state and ranked dismiss candidates
# ───────────────────────────────────────────────────────────

_POPUP_STATE = r"""
const popupRoots = dialogs + ', [role="alertdialog"], .modal, .popup, [data-modal], [data-popup], [data-testid$="-modal"], [data-testid$="-popup"]';
const headings = 'h1, h2, h3, h4, [role="heading"]';
const owner = e => e.closest(popupRoots);
const heading = root => title(root) || all(root, headings).filter(e => owner(e) === root).map(text).join(' ');
const samples = e => {
    const r = e.getBoundingClientRect();
    const l = Math.max(0, r.left), t = Math.max(0, r.top);
    const w = Math.min(innerWidth, r.right) - l, h = Math.min(innerHeight, r.bottom) - t;
    if (w <= 0 || h <= 0) return [];
    return [[.5,.5], [.15,.15], [.85,.15], [.15,.85], [.85,.85]]
        .map(([x,y]) => [l + x*w, t + y*h]);
};
// Selenium clicks the in-view center. No Escape, JS click or removal
// of overlays; a visually covered control is not a candidate.
const hittable = e => {
    const center = samples(e)[0];
    return enabled(e) && !!center && e.contains(document.elementFromPoint(...center));
};
const protectedText = /\b(?:verify (?:that )?you are human|security (?:check|verification)|captcha|access denied|you have been blocked|access blocked|(?:location|age|identity|account|phone|email|address) verification|verification required|verify (?:your (?:identity|account|location|age|email|phone|address)|you(?:'re| are) (?:18|21))|confirm your (?:age|location|identity)|(?:not available|restricted) in your (?:state|region|location)|enable (?:location services|geolocation)|allow (?:location access|access to your location)|one[- ]time (?:code|password)|verification code|two[- ]factor|self[- ]exclusion|responsible (?:gaming|play|gambling)|time (?:limit|out)|(?:spending|deposit|purchase|play) limit|(?:terms (?:of (?:use|service)|and conditions) (?:have changed|updated)|updated (?:terms|privacy policy)|(?:select|confirm) your (?:state|country|region)|restricted (?:access|location)|(?:age|identity|location) (?:check|required)|(?:accept|agree to|review) (?:the |our |updated )?terms)|session (?:has )?expired|log in again)\b/;
const privateInput = 'input[type="password"], input[type="file"], input[autocomplete="one-time-code"], input[autocomplete^="cc-"]';
const securityFrame = all(document, 'iframe[title], iframe[src]').some(e =>
    /recaptcha|hcaptcha|turnstile|challenge/i.test((e.title || '') + ' ' + (e.getAttribute('src') || '')) &&
    !/badge/i.test(e.title || '') && e.getBoundingClientRect().height >= 50 && samples(e).length);
const wholePageGate = (document.title || '') + ' ' + all(document, 'h1, [role="alert"]')
    .filter(e => !owner(e) && samples(e).length).map(text).join(' ');
const modalRoots = all(document, popupRoots)
    .filter(e => samples(e).length && !e.matches('dialog:not([open])'));
const covered = new Set();
const exposed = modalRoots.filter(root => samples(root).some(pt => {
    const layers = document.elementsFromPoint(...pt);
    if (!layers.some(e => root.contains(e))) return false;
    // Ignore a nested candidate when comparing stacking layers.
    const front = layers.map(owner).find(e => modalRoots.includes(e));
    if (front && front !== root && !root.contains(front) && !front.contains(root)) covered.add(root);
    return root.contains(layers[0]);
}));
const frontRoots = exposed.filter(e => !covered.has(e));
const front = frontRoots.filter(e => !frontRoots.some(other => other !== e && e.contains(other)));
const needsHuman = securityFrame || protectedText.test(norm(wholePageGate)) ||
    all(document, privateInput).some(e => samples(e).length) ||
    front.some(e => protectedText.test(heading(e) + ' ' + text(e)));
const cookies = /\b(?:cookie (?:consent|preferences|settings)|we (?:use|value).*cookies|we value your privacy|manage (?:your )?consent)\b/;
const necessary = /^(?:reject all(?: cookies)?|reject optional cookies|decline(?: all| optional cookies)?|(?:allow |use |accept )?only (?:strictly )?(?:necessary|essential)(?: cookies)?|(?:necessary|essential) cookies only)$/;
const dismiss = /^(?:close(?: (?:dialog|modal|popup|offer|announcement|notification))?|dismiss(?: (?:dialog|modal|popup|offer|announcement|notification))?|not now|no,? thanks|maybe later|skip(?: for now)?)$/;
const explicitClose = '[data-dismiss="modal"], [data-bs-dismiss="modal"], [data-dialog-close], [data-testid="close-button"], [data-testid="modal-close"], .modal-close, .popup-close, .btn-close, button.close';
const promo = /\b(?:welcome|promotion|special offer|announcement|what.s new|news|notification|google grab|connect (?:with |your )?google|rewards? calendar|free spins|vip|install (?:our |the )?app)\b/;
const receiptText = value => value.length <= 550 && !unrelated.test(value) &&
    !/\b(grand prize|already|not|failed|unable|could not)\b/.test(value) &&
    /\b(?:daily (?:bonus|prize|reward) (?:has been |was |is )?(?:successfully )?(?:claimed|collected)|successfully (?:claimed|collected) (?:your |the )?daily (?:bonus|prize|reward))\b/.test(value);
// The same close button can be reused when a carousel advances. Track
// logical dialog changes without logging private text or treating timers as new.
const popupKey = root => {
    const signature = (heading(root) + ' ' + text(root).slice(0, 500)).replace(/\d+/g, '#');
    let hash = 0;
    for (let i = 0; i < signature.length; i++) hash = Math.imul(31, hash) + signature.charCodeAt(i) | 0;
    return hash;
};
const payment = /\b(?:checkout|order summary|payment (?:details|method)|confirm (?:your )?purchase|redeem (?:your )?(?:prize|balance))\b/;
const actionsIn = root => all(root, controls).filter(e => owner(e) === root && hittable(e));
const consentIn = root => only(actionsIn(root).filter(e => necessary.test(name(e))));
const dismissCandidate = (root, kind) => best(actionsIn(root).flatMap(e => {
    // Never take a real link or submit a form as a side effect of dismissal.
    const href = e.getAttribute('href');
    if ((href && href !== '#') || e.form || e.closest('form') || e.matches('input, [aria-pressed], [aria-haspopup]')) return [];
    const label = norm(e.getAttribute('aria-label') || e.getAttribute('title') || e.innerText);
    if (dismiss.test(label)) return [{element:e, score:/^(close|dismiss)/.test(label) ? 40 : 30}];
    if (/^[×✕✖x]$/.test(label)) return [{element:e, score:35}];
    if (!label && e.matches(explicitClose)) return [{element:e, score:25}];
    if (kind === 'promotion' && /^(got it|no,? thanks|maybe later|skip for now)$/.test(label))
        return [{element:e, score:15}];
    return [];
}));
"""

# ───────────────────────────────────────────────────────────
# Daily Prize and receipt candidacy
# ───────────────────────────────────────────────────────────

_DAILY_SCAN = _DOM + r"""
if (!sameSite) return {manual:'off-site navigation'};
""" + _POPUP_STATE + r"""
if (needsHuman) return {manual:'verification or account prompt'};
const backdropOnly = modalRoots.length && !front.length;
if (front.length > 1 || backdropOnly) return {popup:{kind:'ambiguous overlay'}};
const foreground = front[0];
const claimTitle = label => dailyTitle.test(label) ||
    /^(?:your )?daily login (?:bonus|reward|prize)!?$/.test(label);
const legacyRoot = root => root.matches('#daily_prize_popup');
const dailyRoot = root => {
    const label = heading(root);
    return legacyRoot(root) || (!/^grand prize!?$/.test(label) && !unrelated.test(label) &&
        (claimTitle(label) || all(root, 'img[src*="/daily-prize/title.webp"]').some(e => owner(e) === root)));
};
{
    // Consent banners can be non-modal. Require cookie context and a unique
    // opt-out control, never infer consent from a generic Accept button.
    const banner = all(document, controls).filter(e => hittable(e) && !owner(e) && necessary.test(name(e)))
        .filter(e => {
            for (let root=e.parentElement, i=0; root && root !== document.body && i<7; root=root.parentElement, i++) {
                const value = text(root);
                if (value.length > 1800) break;
                if (cookies.test(value)) return true;
            }
            return false;
        });
    if (banner.length) return {popup:{kind:'cookie consent', element:only(banner)}};
}
// Only an explicitly named day-seven reward dialog can expose a second action.
// A normal Collect button, an entire rewards calendar, and "Grand Prize"
// marketing are not enough. The caller also requires a fresh daily click.
const daySevenTitle = /^(?:(?:day (?:7|seven)|(?:7|seven)[- ]day)(?: streak)? (?:bonus|reward|prize)|(?:bonus|reward|prize) (?:for )?day (?:7|seven))!?$/;
const daySevenAction = /^(?:(?:collect|claim)(?: now)?|(?:collect|claim) (?:your |the )?(?:free )?(?:(?:day (?:7|seven)|streak|bonus) )?(?:reward|bonus|prize))!?$/;
const restrictedFollowup = /\b(?:buy|purchase|pay|checkout|deposit|wager|bet|play|spin|scratch|wheel|facebook|google|connect|link account|verify|grand prize|locked|available (?:in|on)|come back)\b|[$€£]/;
if (foreground && daySevenTitle.test(heading(foreground))) {
    const own = text(foreground);
    const listedControls = all(foreground, controls).filter(e => owner(e) === foreground);
    const blocked = restrictedFollowup.test(own.replace(/\bno purchase necessary\b/g, '')) ||
        listedControls.some(e => restrictedFollowup.test(name(e)));
    if (blocked) return {followUp:{blocked:true}};
    const explicitFree = /\b(?:free (?:day (?:7|seven) )?(?:reward|bonus|prize)|no purchase necessary)\b/.test(own + ' ' + heading(foreground));
    const buttons = actionsIn(foreground).filter(e => e.matches('button, [role="button"]') &&
        !e.matches('a, button[type="submit"], [href]') && !e.closest('form') && daySevenAction.test(name(e)) &&
        (explicitFree || /\bfree\b/.test(name(e))));
    const confirmed = !buttons.length && /\b(?:reward|bonus|prize) (?:has been |was )?(?:successfully )?(?:claimed|collected)\b/.test(own) &&
        !/\b(?:already|not|failed|unable|could not)\b/.test(own);
    return {followUp:{element:only(buttons), ambiguous:buttons.length > 1, confirmed}};
}
if (foreground && !dailyRoot(foreground)) {
    const value = heading(foreground) + ' ' + text(foreground);
    if (payment.test(value)) return {manual:'payment or redemption prompt'};
    const kind = cookies.test(value) ? 'cookie consent' : promo.test(value) ? 'promotion' : 'unrecognized dialog';
    const element = kind === 'cookie consent' ? consentIn(foreground) : dismissCandidate(foreground, kind);
    return {popup:{kind, element, key:popupKey(foreground)}, receipts:receiptText(text(foreground)) ? [text(foreground)] : []};
}
const legacy = '#daily_prize_popup';
const roots = all(document, popupRoots + ', [data-testid="daily-prize"], [data-test="daily-prize"], [data-testid="daily-bonus"], .daily-bonus-card, .daily-prize-card');
const scopeOfTitle = root => {
    const accessible = title(root);
    if (accessible) return claimTitle(accessible);
    return all(root, headings).some(e => claimTitle(text(e)) &&
        (!e.closest(dialogs) || e.closest(dialogs) === root));
};
const scopes = roots.filter(root => {
    if (foreground && !foreground.contains(root)) return false;
    const label = title(root);
    const own = text(root).replace(/\bno purchase necessary\b/g, '');
    if (/^grand prize!?$/.test(label) || unrelated.test(label)) return false;
    if (root.matches(legacy)) return true;
    return !unrelated.test(own) && (root === foreground || scopeOfTitle(root) ||
        root.matches('[data-testid="daily-prize"], [data-test="daily-prize"], [data-testid="daily-bonus"], .daily-bonus-card, .daily-prize-card') ||
        (root.matches(dialogs) && root.querySelector('img[src*="/daily-prize/title.webp"]')));
});
const unique = scopes.filter(e => !scopes.some(other => other !== e && e.contains(other)));
const actionSelector = controls + ', #daily_prize_popup .daily_button';
const validFor = (scope, e) => {
    const modal = owner(e);
    return modal === owner(scope) || modal === scope;
};
const actionList = scope => all(scope, actionSelector).filter(e => validFor(scope, e));
const active = [];
let collected = false, unavailable = false, error = false;
const receipts = [];
for (const scope of unique) {
    const buttons = actionList(scope);
    const dailyText = text(scope);
    const legacyScope = scope.matches(legacy);
    const hasClaim = buttons.some(e => claimLabel.test(name(e)));
    collected ||= buttons.some(e => collectedLabel.test(name(e)) && !enabled(e) &&
        !e.closest('.grand_prize_finished_container') &&
        !buttons.some(other => other !== e && claimLabel.test(name(other)) && enabled(other)));
    unavailable ||= /\b(?:already (?:claimed|collected)|daily (?:bonus|prize) (?:is )?unavailable|daily prize event has ended|no daily (?:prize|bonus) available|next daily (?:prize|bonus) (?:in|at))\b/.test(dailyText)
        && !buttons.some(e => claimLabel.test(name(e)) && enabled(e));
    error ||= /\b(?:could not collect|unable to collect|failed to collect|could not claim|unable to claim|failed to claim)\b/.test(dailyText);
    if (!hasClaim && /\b(?:daily (?:bonus|prize|reward) (?:has been |was )?(?:successfully )?(?:claimed|collected)|successfully (?:claimed|collected) (?:your |the )?daily (?:bonus|prize|reward))\b/.test(dailyText)
        && !/\b(?:already|not|unable|failed|could not)\b/.test(dailyText)) {
        receipts.push(dailyText);
    }
    for (const e of buttons.filter(hittable)) {
        const finish = e.closest('.grand_prize_finished_container');
        // Legacy finished buttons must belong to the known daily popup.
        if (finish && !legacyScope) continue;
        if (!(claimLabel.test(name(e)) ||
            (legacyScope && !finish && e.matches('.daily_button') && !name(e)))) continue;
        // Never click a second ancestor for the same control.
        if (buttons.some(other => other !== e && e.contains(other) &&
            enabled(other) && claimLabel.test(name(other)))) continue;
        active.push({element:e, phase:finish ? 'legacy-finish' : (legacyScope ? 'legacy' : 'daily')});
    }
}
for (const scope of all(document, dialogs + ', [role="status"], [role="alert"]')) {
    const value = text(scope);
    if (!value || value.length > 550 || unrelated.test(value) ||
        /\b(grand prize|already|not|failed|unable|could not)\b/.test(value)) continue;
    if (/(?:daily (?:bonus|prize|reward) (?:has been |was |is )?(?:successfully )?(?:claimed|collected)|successfully (?:claimed|collected) (?:your |the )?daily (?:bonus|prize|reward))/.test(value)) receipts.push(value);
    if (/\bdaily prize event has ended\b/.test(value)) unavailable = true;
}
const openers = foreground ? [] : all(document, 'header button, header a, nav button, nav a, main a, main button, main [role="button"]').filter(hittable)
    .filter(e => !owner(e) && claimTitle(name(e)) &&
        !unrelated.test(name(e)) && !scopes.some(scope => scope.contains(e)));
const lobbyControls = all(document, controls);
const lobbyReady = document.readyState === 'complete' && !foreground &&
    ['/', '/lobby', '/lobby/'].includes(location.pathname) &&
    accountVisible(lobbyControls) && !guestEntry(lobbyControls) &&
    !all(document, 'main[aria-busy="true"], [role="main"][aria-busy="true"]').length;
return {candidate:only(active), opener:only(openers), collected, unavailable, error, receipts, lobbyReady,
    ambiguous:active.length > 1 || (!active.length && openers.length > 1), modal:unique.length > 0,
    teachDailySurface:unique.length === 1 && accountVisible(lobbyControls) && !guestEntry(lobbyControls)};
"""

_TEACH_RECEIPTS = _DOM + r"""
if (!sameSite) return null;
""" + _POPUP_STATE + r"""
if (needsHuman || front.length>1 || modalRoots.length && !front.length) return null;
const primary=front[0];
if (primary && payment.test(text(primary))) return null;
const explicit=/\b(?:daily (?:bonus|prize|reward) (?:has been |was |is )?(?:successfully )?(?:claimed|collected)|successfully (?:claimed|collected) (?:your |the )?daily (?:bonus|prize|reward))\b/;
const nodes=all(document,dialogs+', [role="status"], [role="alert"]').filter(el=>{
    const value=text(el), r=el.getBoundingClientRect();
    const under=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2);
    return !unrelated.test(value) && (!primary || el===primary || primary.contains(el)) &&
        value.length<=500 && explicit.test(value) && el.contains(under) &&
        !/[$€£]|\b(?:already|not|failed|unable|could not|pending|will be|grand prize|buy|pay|play|spin|wager)\b/.test(value);
});
const receipts=nodes.filter(r=>!nodes.some(o=>o!==r && r.contains(o)));
return receipts.length<=1 ? receipts.map(()=> 'daily-receipt') : null;
"""


def _teach_after_no_dispatch(driver):
    from teach_claim_fallback import fallback_available, fallback_collect
    if not fallback_available(driver,"realprize"):
        return None
    state = _observe(driver,_DAILY_SCAN)
    if (not state or state.get("teachDailySurface") is not True or state.get("candidate") or
            any(state.get(k) for k in ("ambiguous","unavailable","collected","error","manual","popup","followUp","receipts"))):
        return None
    def verify():
        found = _observe(driver,_TEACH_RECEIPTS)
        return True if found == ["daily-receipt"] else False if found == [] else None
    if verify() is not False:
        return None
    return fallback_collect(driver,"realprize",verify_receipt=verify)


_CONSENT_SCAN = _DOM + r"""
if (!sameSite) return null;
const options = all(document, controls).filter(enabled).filter(e =>
    /^(reject all(?: cookies)?|reject optional cookies|only necessary(?: cookies)?|necessary cookies only|decline optional cookies)$/.test(name(e)));
return only(options.filter(e => {
    for (let node = e.parentElement, depth = 0; node && node !== document.body && depth < 7; node = node.parentElement, depth++) {
        const value = text(node);
        if (value.length > 1800) break;
        if (/\b(?:cookie (?:consent|preferences|settings)|we (?:use|value).*cookies|we value your privacy)\b/.test(value)) return true;
    }
    return false;
}));
"""


# ───────────────────────────────────────────────────────────
# Browser and Discord helpers
# ───────────────────────────────────────────────────────────

def _observe(driver, script):
    try:
        return driver.execute_script(script)
    except WebDriverException as error:
        print(f"[Real Prize] DOM observation failed: {type(error).__name__}")
        return None


def _click(element, purpose):
    if element is None:
        return False
    try:
        element.click()
        print(f"[Real Prize] Clicked {purpose}.")
        return True
    except WebDriverException as error:
        print(f"[Real Prize] {purpose} click failed: {type(error).__name__}")
        return False


async def _send_status(channel, driver, status, filename, *, login_screen=False):
    # Do not upload a screenshot with visible login inputs, OTPs, or challenges.
    if not login_screen and driver is not None and filename:
        try:
            image = driver.get_screenshot_as_png()
            if image:
                file = discord.File(io.BytesIO(image), filename=filename)
                try:
                    await channel.send(status, file=file)
                finally:
                    file.close()
                return
        except Exception as error:
            print(f"[Real Prize] Screenshot unavailable: {type(error).__name__}")
    await channel.send(status)


def _is_logged_in(driver):
    return bool((_observe(driver, _LOGIN_SCAN) or {}).get("auth"))


# ───────────────────────────────────────────────────────────
# Login flow
# ───────────────────────────────────────────────────────────

async def _wait_state(driver, observe, predicate, seconds):
    for step in range(round(seconds / POLL_INTERVAL) + 1):
        state = _observe(driver, observe) or {}
        if predicate(state):
            return state
        if step < round(seconds / POLL_INTERVAL):
            await asyncio.sleep(POLL_INTERVAL)
    return {}


async def _login(driver, username, password):
    entry_clicked = email_mode_clicked = fallback = False
    for poll in range(26):
        state = _observe(driver, _LOGIN_SCAN) or {}
        if state.get("auth"):
            return True
        if state.get("challenge") or state.get("error"):
            return False
        consent = _observe(driver, _CONSENT_SCAN)
        if consent is not None and _click(consent, "necessary-cookie option"):
            await asyncio.sleep(POLL_INTERVAL)
            continue

        form = state.get("form")
        if form:
            try:
                for field, value in ((form["email"], username), (form["password"], password)):
                    field.clear()
                    field.send_keys(value)
            except WebDriverException as error:
                print(f"[Real Prize] Login fields changed: {type(error).__name__}")
                return False
            state = await _wait_state(
                driver, _LOGIN_SCAN,
                lambda s: s.get("auth") or s.get("error") or s.get("challenge")
                or (s.get("form") or {}).get("ready"),
                6,
            )
            if state.get("auth"):
                return True
            if state.get("challenge") or state.get("error"):
                return False
            submit = (state.get("form") or {}).get("submit")
            # Refuse a replacement form if a UI transition moved or reset the fields.
            if not submit or state["form"]["email"] != form["email"] or state["form"]["password"] != form["password"]:
                return False
            if not _click(submit, "login submit"):
                return False
            final = await _wait_state(
                driver, _LOGIN_SCAN,
                lambda s: s.get("auth") or s.get("challenge") or s.get("error"),
                LOGIN_WAIT,
            )
            return bool(final.get("auth"))
        if state.get("emailMode") is not None and not email_mode_clicked:
            email_mode_clicked = _click(state["emailMode"], "email login option")
        elif state.get("entry") is not None and not entry_clicked:
            entry_clicked = _click(state["entry"], "login entry")
        elif not fallback and poll >= 7:
            # Enter the observed public login route once, not an inferred endpoint.
            driver.get(LOGIN_URL)
            fallback = entry_clicked = True
        await asyncio.sleep(POLL_INTERVAL)
    return False


async def realprize_casino(ctx, driver, channel):
    await channel.send("Launching **Real Prize**…")
    try:
        driver.get(SITE_URL)
        state = await _wait_state(driver, _LOGIN_SCAN,
            lambda s: any(s.get(k) for k in ("auth", "entry", "form", "emailMode", "challenge")), 6)
        if not state.get("auth"):
            credentials = read_login("REALPRIZE")
            username, separator, password = credentials.partition(":")
            if not separator or not username.strip() or not password:
                print("[Real Prize] REALPRIZE must contain email:password.")
                await _send_status(channel, driver, LOGIN_FAILED, "realprize_login_failed.png", login_screen=True)
                return
            if not await _login(driver, username.strip(), password):
                print("[Real Prize] Login could not be verified; stopping before reward controls.")
                await _send_status(channel, driver, LOGIN_FAILED, "realprize_login_failed.png", login_screen=True)
                return
    except WebDriverException as error:
        print(f"[Real Prize] Login browser error: {type(error).__name__}")
        await _send_status(channel, driver, LOGIN_FAILED, "realprize_login_failed.png", login_screen=True)
        return
    await claim_realprize_bonus(ctx, driver, channel)


# ───────────────────────────────────────────────────────────
# Daily Prize and confirmation
# ───────────────────────────────────────────────────────────

async def _claim(driver):
    opened = finished = False
    possible_dispatch = False
    clicked_phase = None
    daily_confirmed = False
    quiet_after_confirmation = 0
    attempted_followup = False
    before = set()
    dismiss_attempts = {}
    popup_clicks = 0
    last_popup = None
    quiet_lobby_polls = 0
    saw_reward_surface = False
    for poll in range(round(CLAIM_WAIT / POLL_INTERVAL) + 1):
        state = _observe(driver, _DAILY_SCAN) or {}
        if state.get("manual"):
            print(f"[Real Prize] {state['manual']}; leaving the page untouched.")
            return UNVERIFIED, None
        receipts = set(state.get("receipts") or [])
        daily_confirmed |= bool(clicked_phase and (receipts - before))
        followup = state.get("followUp")
        if followup is not None:
            quiet_after_confirmation = 0
            if clicked_phase == "daily":
                if attempted_followup and followup.get("confirmed"):
                    print("[Real Prize] Day-seven reward receipt verified.")
                    return CLAIMED, "realprize_claimed.png"
                if not attempted_followup and not followup.get("blocked") and not followup.get("ambiguous") and followup.get("element") is not None:
                    # Do not repeat a dispatched reward click if its outcome is unclear.
                    attempted_followup = True
                    _click(followup["element"], "day-seven reward Collect")
            if poll < round(CLAIM_WAIT / POLL_INTERVAL):
                await asyncio.sleep(POLL_INTERVAL)
            continue
        if daily_confirmed and not attempted_followup:
            quiet_after_confirmation += 1
            if quiet_after_confirmation > FOLLOWUP_GRACE_POLLS:
                return CLAIMED, "realprize_claimed.png"
            if poll < round(CLAIM_WAIT / POLL_INTERVAL):
                await asyncio.sleep(POLL_INTERVAL)
            continue
        popup = state.get("popup")
        if popup:
            quiet_lobby_polls = 0
            last_popup = popup["kind"]
            # Never click the same rendered control again while it is
            # animating or stuck. A new dialog gets a fresh DOM observation.
            element = popup.get("element")
            key = (element.id, popup.get("key")) if element is not None else None
            if key is not None and dismiss_attempts.get(key, 0) < 2:
                if popup_clicks >= MAX_POPUP_CLICKS:
                    break
                popup_clicks += 1
                dismiss_attempts[key] = dismiss_attempts.get(key, 0) + 1
                if _click(element, f"{last_popup} dismiss"):
                    dismiss_attempts[key] = 2
            if poll < round(CLAIM_WAIT / POLL_INTERVAL):
                await asyncio.sleep(POLL_INTERVAL)
            continue
        last_popup = None
        candidate = state.get("candidate") or {}
        # Missing UI is meaningful only on the loaded, signed-in lobby.
        # A daily surface that was seen but never resolved stays Unverified.
        saw_reward_surface |= bool(state.get("modal") or candidate or state.get("ambiguous"))
        if (state.get("lobbyReady") and not state.get("error") and not saw_reward_surface
                and (opened or state.get("opener") is None)):
            quiet_lobby_polls += 1
        else:
            quiet_lobby_polls = 0
        if clicked_phase and state.get("collected"):
            daily_confirmed = True
            if poll < round(CLAIM_WAIT / POLL_INTERVAL):
                await asyncio.sleep(POLL_INTERVAL)
            continue
        if state.get("error"):
            break
        if not clicked_phase and (state.get("collected") or state.get("unavailable")):
            return UNAVAILABLE, "realprize_unavailable.png"
        if not state.get("ambiguous"):
            if not clicked_phase and candidate.get("phase") in ("daily", "legacy"):
                before = receipts
                possible_dispatch = True
                if not _click(candidate["element"], "daily prize Collect"):
                    break
                clicked_phase = candidate["phase"]
            elif clicked_phase == "legacy" and not finished and candidate.get("phase") == "legacy-finish":
                if not _click(candidate["element"], "legacy daily final Collect"):
                    break
                finished = True
            elif not clicked_phase and not opened and not state.get("modal") and state.get("opener") is not None:
                # Entry sometimes collects by itself; even an exception is uncertain.
                possible_dispatch = True
                opened = _click(state["opener"], "daily prize entry")
                if not opened:
                    break
        if poll < round(CLAIM_WAIT / POLL_INTERVAL):
            await asyncio.sleep(POLL_INTERVAL)
    if daily_confirmed:
        if attempted_followup:
            print("[Real Prize] Daily prize verified; day-seven reward not independently verified.")
        return CLAIMED, "realprize_claimed.png"
    if not clicked_phase and not saw_reward_surface and quiet_lobby_polls >= LOBBY_STABLE_POLLS:
        print("[Real Prize] Authenticated lobby settled with no daily prize to collect.")
        return UNAVAILABLE, "realprize_unavailable.png"
    if not possible_dispatch and saw_reward_surface:
        try:
            result = _teach_after_no_dispatch(driver)
        except Exception:
            result = "unverified"
        if result == "claimed":
            return CLAIMED, "realprize_claimed.png"
        if result == "unverified":
            print("[Real Prize] Teach fallback could not confirm an explicit daily receipt; not retrying.")
    if last_popup:
        print(f"[Real Prize] Daily prize blocked by {last_popup}.")
    return UNVERIFIED, "realprize_unverified.png"


async def claim_realprize_bonus(ctx, driver, channel):
    checkpoint_wallet("realprize", driver)
    try:
        status, filename = await _claim(driver)
    except WebDriverException as error:
        print(f"[Real Prize] Claim browser error: {type(error).__name__}")
        status, filename = UNVERIFIED, "realprize_unverified.png"
    await _send_status(channel, driver, status, filename)
