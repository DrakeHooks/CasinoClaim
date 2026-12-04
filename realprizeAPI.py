# Drake Hooks + WaterTrooper
# Casino Claim 3
# Real Prize API

import asyncio
import io
import os

import discord
from dotenv import load_dotenv
from selenium.common.exceptions import WebDriverException


# ───────────────────────────────────────────────────────────
# Config & Constants
# ───────────────────────────────────────────────────────────

load_dotenv()

SITE_URL = "https://realprize.com"
LOGIN_URL = f"{SITE_URL}/#!login"
POLL_INTERVAL = 0.5
LOGIN_WAIT = 16
CLAIM_WAIT = 16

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
const guest = loginControls.some(e =>
    ['#!login', '/#!login'].includes(e.getAttribute('href')) ||
    (e.closest('header, nav') && loginLabel.test(name(e))));
// Radix hides the authenticated top bar from assistive tech while the
// Daily Prize modal is open. It still renders, but must not be clicked.
const account = [...document.querySelectorAll(
    '.gcnum, .myviptitle, [data-test="top-bar-menu-button"], nav[aria-label="Account navigation"]'
)].some(rendered) ||
    loginControls.some(e => /^(log out|logout|sign out)$/.test(name(e)) &&
        e.closest('header, nav, [role="menu"]'));
const dailyModal = all(document, dialogs).some(e => dailyTitle.test(title(e)) &&
    e.querySelector('img[src*="/daily-prize/title.webp"]'));
const auth = (account || dailyModal) && !guest && !forms.length && !passwordInputs.length && !challenge;
const error = all(document, '[role="alert"]').some(e => e.closest('form, [role="dialog"]') &&
    /invalid (?:email|password|credentials)|incorrect (?:email|password|credentials)|could not log in|unable to log in|login failed|wrong password|too many attempts|account (?:locked|suspended)|verification code|verify your email/i.test(text(e)));
return {form:only(forms), entry, emailMode, auth, challenge, error};
"""

_DAILY_SCAN = _DOM + r"""
if (!sameSite) return null;
const legacy = '#daily_prize_popup';
const roots = all(document, dialogs + ', [data-testid="daily-prize"], [data-test="daily-prize"], [data-testid="daily-bonus"], .daily-bonus-card, .daily-prize-card');
const headings = 'h1, h2, h3, h4, [role="heading"]';
const scopeOfTitle = root => {
    const accessible = title(root);
    if (accessible) return dailyTitle.test(accessible);
    return all(root, headings).some(e => dailyTitle.test(text(e)) &&
        (!e.closest(dialogs) || e.closest(dialogs) === root));
};
const scopes = roots.filter(root => {
    const label = title(root);
    const own = text(root);
    if (/^grand prize!?$/.test(label) || unrelated.test(label)) return false;
    if (root.matches(legacy)) return true;
    return !unrelated.test(own) && (scopeOfTitle(root) ||
        root.matches('[data-testid="daily-prize"], [data-test="daily-prize"], [data-testid="daily-bonus"], .daily-bonus-card, .daily-prize-card') ||
        (root.matches(dialogs) && root.querySelector('img[src*="/daily-prize/title.webp"]')));
});
const unique = scopes.filter(e => !scopes.some(other => other !== e && e.contains(other)));
const actionSelector = controls + ', #daily_prize_popup .daily_button';
const validFor = (scope, e) => {
    const dialog = e.closest(dialogs);
    return !dialog || dialog === scope || scopes.includes(dialog);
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
    for (const e of buttons.filter(enabled)) {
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
const openers = all(document, 'header button, header a, nav button, nav a, main a, main button, main [role="button"]').filter(enabled)
    .filter(e => !e.closest(dialogs) && dailyTitle.test(name(e)) &&
        !unrelated.test(name(e)) && !scopes.some(scope => scope.contains(e)));
return {candidate:only(active), opener:only(openers), collected, unavailable, error, receipts,
    ambiguous:active.length > 1, modal:unique.length > 0};
"""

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
    if not login_screen and driver is not None:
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
            credentials = os.getenv("REALPRIZE", "")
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
    clicked_phase = None
    before = set()
    for poll in range(round(CLAIM_WAIT / POLL_INTERVAL) + 1):
        state = _observe(driver, _DAILY_SCAN) or {}
        candidate = state.get("candidate") or {}
        receipts = set(state.get("receipts") or [])
        if clicked_phase and (state.get("collected") or receipts - before):
            return CLAIMED, "realprize_claimed.png"
        if state.get("error"):
            break
        if not clicked_phase and (state.get("collected") or state.get("unavailable")):
            return UNAVAILABLE, "realprize_unavailable.png"
        if not state.get("ambiguous"):
            if not clicked_phase and candidate.get("phase") in ("daily", "legacy"):
                before = receipts
                if not _click(candidate["element"], "daily prize Collect"):
                    break
                clicked_phase = candidate["phase"]
            elif clicked_phase == "legacy" and not finished and candidate.get("phase") == "legacy-finish":
                if not _click(candidate["element"], "legacy daily final Collect"):
                    break
                finished = True
            elif not clicked_phase and not opened and not state.get("modal") and state.get("opener") is not None:
                opened = _click(state["opener"], "daily prize entry")
        if poll < round(CLAIM_WAIT / POLL_INTERVAL):
            await asyncio.sleep(POLL_INTERVAL)
    return UNVERIFIED, "realprize_unverified.png"


async def claim_realprize_bonus(ctx, driver, channel):
    try:
        status, filename = await _claim(driver)
    except WebDriverException as error:
        print(f"[Real Prize] Claim browser error: {type(error).__name__}")
        status, filename = UNVERIFIED, "realprize_unverified.png"
    await _send_status(channel, driver, status, filename)
