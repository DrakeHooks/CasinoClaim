# Drake Hooks + WaterTrooper
# Casino Claim 3
# LoneStar Casino API

import asyncio
import io
import os
import re
from datetime import datetime, timezone
from urllib.parse import urlparse

import discord
from dotenv import load_dotenv
from balance_gatherer import checkpoint_wallet

from site_access import ACCESS_DENIED, HUMAN_VERIFICATION, observe_site_access


# ───────────────────────────────────────────────────────────
# Config & Constants
# ───────────────────────────────────────────────────────────
load_dotenv()
LONESTAR_CRED = os.getenv("LONESTAR")  # format "email:password"

SITE_URL = "https://lonestarcasino.com"
LOGIN_URL = f"{SITE_URL}/#!login"
SITE_HOSTS = {"lonestarcasino.com", "www.lonestarcasino.com"}
POLL_INTERVAL = 0.5
LOGIN_POLLS = 30
BONUS_POLLS = 24

CLAIMED = "LoneStar Casino Daily Bonus Claimed!"
UNAVAILABLE = "LoneStar Casino Daily Bonus Unavailable."
UNVERIFIED = "LoneStar Casino Daily Bonus Unverified."
LOGIN_FAILED = "LoneStar Casino Login Failed."
BLOCKED = "[Lone Star Casino] Access Blocked by Site."
VERIFICATION_REQUIRED = "LoneStar Casino Human Verification Required. The bot stopped."

_ACCESS_STATUS = {ACCESS_DENIED: BLOCKED, HUMAN_VERIFICATION: VERIFICATION_REQUIRED}


# ───────────────────────────────────────────────────────────
# Visible DOM Candidates & State
# ───────────────────────────────────────────────────────────
_STATE_SCRIPT = r"""
const norm = s => (s || '').replace(/\s+/g, ' ').trim().toLowerCase();
const stylesVisible = new WeakMap();
const visible = e => {
    if (!e || !e.getClientRects().length ||
            e.closest('[hidden], [aria-hidden="true"], [inert]')) return false;
    for (let p = e; p; p = p.parentElement) {
        if (!stylesVisible.has(p)) {
            const s = getComputedStyle(p);
            stylesVisible.set(p, s.visibility !== 'hidden' && s.visibility !== 'collapse' &&
                s.display !== 'none' && Number(s.opacity || '1') !== 0);
        }
        if (!stylesVisible.get(p)) return false;
    }
    return true;
};
const enabled = e => !e.matches(':disabled') &&
    !e.closest('[disabled], [aria-disabled="true"], .disabled');
const text = e => norm(e.innerText);
const label = e => norm(e.getAttribute('aria-label') || e.innerText ||
    (e.tagName === 'INPUT' && e.value) || e.title);
const all = (q, scope = document) => [...scope.querySelectorAll(q)].filter(visible);
const known = (e, q) => e.matches(q);
const pick = entries => {
    if (!entries.length) return null;
    entries.sort((a, b) => b.score - a.score);
    return entries.length > 1 && entries[0].score === entries[1].score ?
        null : entries[0].element;
};
const choices = (items, score) => pick(items.map(element =>
    ({element, score: score(element)})).filter(row => row.score > 0));

const controlSelector = 'button, a, [role="button"], input[type="submit"], ' +
    'input[type="button"], #logemailnbtn, #poploginbtn, #daily_button, .daily_button';
const visibleControls = all(controlSelector);
const controls = visibleControls.filter(enabled);
const isProvider = t => /\b(google|facebook|apple|mobile|phone|sign up|register|create account|forgot|reset)\b/.test(t);
const loginLabel = /^(?:log\s?in|sign\s?in|continue|submit|log\s?in with email|sign\s?in with email)$/;
const emailLabel = /^(?:(?:log\s?in|sign\s?in|continue|connect)(?: with| using)? (?:your )?(?:e-mail|email)(?: address)?|use (?:your )?(?:e-mail|email)|email)$/;
const emailEntry = choices(controls, e =>
    known(e, '#logemailnbtn') && !isProvider(label(e)) ? 20 :
    emailLabel.test(label(e)) ? 10 : 0);
const loginEntry = choices(controls, e => {
    const t = label(e);
    if (isProvider(t)) return 0;
    if (e.hash === '#!login' || known(e, '.btn-login, .site-header__login-btn')) return 20;
    return /^(log\s?in|sign\s?in)$/.test(t) ? 10 : 0;
});

const isEmail = e => e.matches('input[type="email"], input[autocomplete="email"], input[autocomplete="username"], #poplogin_email') ||
    (!e.matches('input[type="hidden"], input[type="password"]') &&
     /\b(e-?mail|username)\b/.test(norm([e.name, e.id, e.placeholder, e.getAttribute('aria-label')].join(' ').replace(/[_-]+/g, ' '))));
const visiblePasswords = all('input[type="password"]');
const passwords = visiblePasswords.filter(enabled);
const forms = [];
for (const password of passwords) {
    for (let p = password.parentElement, i = 0;
            p && i < 8 && p !== document.body; p = p.parentElement, i++) {
        const fields = all('input', p).filter(enabled).filter(isEmail);
        const owned = visibleControls.filter(e => e !== emailEntry && p.contains(e) &&
            !isProvider(label(e)));
        const submit = choices(owned, e =>
            known(e, '#poploginbtn') ? 30 :
            loginLabel.test(label(e)) ? 20 :
            e.matches('button[type="submit"], input[type="submit"]') &&
                /^(?:log\s?in|sign\s?in)$/.test(norm(p.getAttribute('aria-label'))) ? 10 : 0);
        if (fields.length !== 1 || !submit) continue;
        const rootText = text(p);
        const isLogin = known(submit, '#poploginbtn') ||
            /\b(?:log\s?in|sign\s?in)\b/.test(label(submit)) ||
            /\b(?:log\s?in|sign\s?in|forgot password)\b/.test(rootText);
        const containedPasswords = passwords.filter(candidate => p.contains(candidate));
        if (isLogin && containedPasswords.length === 1) {
            forms.push({email: fields[0], password, submit,
                score: known(submit, '#poploginbtn') ? 2 : 1});
        }
        break;
    }
}
forms.sort((a, b) => b.score - a.score);
const form = forms.length === 1 || (forms.length > 1 && forms[0].score > forms[1].score) ?
    forms[0] : null;
const wallet = all('.gc.coinswitcher, .coinsloc.gc, [data-testid="wallet-balance"], [data-test="wallet-balance"]').some(e =>
    /\d/.test(text(e)) || e.matches('.gc.coinswitcher, .coinsloc.gc'));
const accountWallet = all('[data-test="top-bar-menu-button"]').length > 0 &&
    all('[aria-label], [title]').some(e => {
        const context = norm(e.getAttribute('aria-label') || e.title);
        return /\b(?:balance|wallet|coins)\b/.test(context) && /\d/.test(context + ' ' + text(e));
    });
const logout = controls.some(e => /^(?:log\s?out|sign\s?out)$/.test(label(e)));
const loggedIn = !visiblePasswords.length && !loginEntry && !emailEntry && (wallet || accountWallet || logout);
const loginError = all('[role="alert"], .login-error, #poploginerror, [aria-live="assertive"]').some(e =>
    /invalid (?:email|password|credentials)|incorrect password|wrong password|unable to (?:log|sign) in|credentials (?:are )?incorrect|account (?:locked|disabled)/.test(text(e)));

const title = norm(document.title);
const challenge = /just a moment|attention required/.test(title) ||
    all('#challenge-form, iframe[title*="challenge" i], iframe[title*="captcha" i]').length > 0;
const daily = /\b(?:daily (?:bonus|reward|prize|login bonus)|today.s (?:bonus|reward))\b/;
const dailyTitle = /^(?:daily (?:bonus|reward|prize|login bonus)|today.s (?:bonus|reward))$/;
const action = /^(?:collect|claim)(?: (?:now|(?:your |the )?daily (?:bonus|reward|prize)))?!?$/;
const dailyAction = /^(?:collect|claim) (?:your |the )?daily (?:bonus|reward|prize)!?$/;
const excluded = /\b(?:purchase|buy now|checkout|credit card|payment method|(?:play|spin) now|google grab|connect (?:with |your )?google|refer a friend|welcome bonus|verification bonus|vip bonus|weekly (?:bonus|reward)|social (?:bonus|reward)|bonus code|grand prize)\b|\$\s*\d/;
const unavailableText = /\b(?:already (?:claimed|collected)|(?:bonus|reward|prize) (?:is )?(?:unavailable|already claimed)|come back tomorrow|check back tomorrow|see you tomorrow|next (?:daily )?(?:bonus|reward|claim)|available (?:again )?in\s+(?:\d|tomorrow)|claimed today|collected today)\b/;
const receiptText = /\b(?:daily (?:bonus|reward|prize) (?:has been |was |is )?(?:successfully )?(?:claimed|collected|received)|(?:successfully )?(?:claimed|collected|received) (?:your |the )?daily (?:bonus|reward|prize))\b/;
const rejectedReceipt = /\b(?:not (?:been )?(?:claimed|collected|received)|unable to (?:claim|collect)|failed|already (?:claimed|collected|received)|have you|can be|can now|can claim)\b|\?/;
const overlay = e => e.matches('dialog, [role="dialog"], [aria-modal="true"], [role="status"], [role="alert"], [aria-live], [class*="toast" i]') ||
    /(?:modal|dialog|popup|overlay)/i.test(String(e.className || '') + ' ' + e.id);
const knownDaily = '#daily_prize_popup, #daily_bonus_popup, #daily_bonus_card, #daily_reward_popup, ' +
    '[data-testid="daily-bonus"], [data-testid="daily-reward"], .daily-bonus, .daily-reward';
const dailyPhase = '#daily_prize_popup, #daily_bonus_popup, #daily_reward_popup, dialog, [role="dialog"], [aria-modal="true"]';
const candidateRoots = new Set(all(knownDaily));
for (const e of all('dialog, [role="dialog"], [aria-modal="true"]')) {
    const t = text(e);
    if (t.length < 650 && daily.test(t) && !excluded.test(t)) candidateRoots.add(e);
}
for (const e of document.querySelectorAll('h1,h2,h3,h4,h5,h6,[role="heading"],span,p,div')) {
    if (!dailyTitle.test(norm(e.textContent)) || e.closest(controlSelector) ||
            !visible(e) || !dailyTitle.test(text(e))) continue;
    for (let p = e.parentElement, i = 0; p && i < 5 && p !== document.body; p = p.parentElement, i++) {
        const t = text(p);
        if (t.length > 650 || excluded.test(t) || p.matches('main, header, nav, footer')) break;
        if (unavailableText.test(t) || all(controlSelector, p).some(b =>
                action.test(label(b)) || /^(?:claimed|collected)!?$/.test(label(b)))) {
            candidateRoots.add(p);
            break;
        }
    }
}
const ownedDaily = e => {
    for (let p = e; p && p !== document.body; p = p.parentElement) {
        if (candidateRoots.has(p) && !excluded.test(text(p))) return p;
        if (overlay(p) && (excluded.test(text(p)) || !daily.test(text(p)))) break;
    }
    return null;
};
const claimRows = [];
const openRows = [];
for (const e of controls) {
    const t = label(e);
    if (excluded.test(t) || unavailableText.test(t) ||
            e.closest('[class*="grand_prize" i], [id*="grand_prize" i], [class*="grand-prize" i]')) continue;
    const scope = ownedDaily(e);
    const phase = e.closest(dailyPhase);
    const relevantPopup = phase && (phase.matches(knownDaily) || daily.test(text(phase))) &&
        !excluded.test(text(phase));
    if (phase && !relevantPopup && !scope) continue;
    const legacy = known(e, '#daily_button, .daily_button');
    const knownId = known(e, '#daily_button');
    const isClaim = dailyAction.test(t) || (action.test(t) && (scope || relevantPopup || knownId));
    if (isClaim) {
        claimRows.push({element:e, score: relevantPopup ? 30 : scope ? 20 : knownId ? 15 : 10,
            phase: relevantPopup ? 'dialog' : 'initial', root: relevantPopup ? phase : (scope || e)});
    } else if (!phase && (dailyTitle.test(t) ||
            (legacy && /^daily (?:bonus|reward|prize)\s*!?$/.test(t)))) {
        openRows.push({element:e, score: legacy ? 20 : 10});
    }
}
const claim = pick(claimRows);
const chosen = claimRows.find(row => row.element === claim);
const claimPhase = chosen?.phase || null;
const claimRoot = chosen?.root || null;
const stateRoots = [...new Set([...candidateRoots, ...all('#daily_button')])];
const safeRoot = e => text(e).length <= 650 && !excluded.test(text(e));
const terminalLabel = /^(?:claimed|collected)!?$/;
const terminalRoots = stateRoots.filter(e => safeRoot(e) &&
    ((known(e, '#daily_button') && terminalLabel.test(label(e))) ||
        all(controlSelector, e).some(b => terminalLabel.test(label(b)))) &&
    !claimRows.some(row => e.contains(row.element)));
const unavailable = !claimRows.length && (terminalRoots.length > 0 ||
    stateRoots.some(e => safeRoot(e) && unavailableText.test(text(e))));
const receipts = new Set();
for (const e of all('div,section,dialog,[role="status"],[role="alert"]')) {
    if (!overlay(e) && !candidateRoots.has(e)) continue;
    const t = text(e);
    if (t.length > 550 || excluded.test(t) || rejectedReceipt.test(t)) continue;
    if (receiptText.test(t) ||
        (ownedDaily(e) && /\bcongratulations[!,.]?\s+you (?:have )?received (?:free )?(?:\d+(?:\.\d+)?\s+)?(?:gc|sc|gold coins|sweep coins)\b/.test(t))) {
        receipts.add(t);
    }
}
return {form, emailEntry, loginEntry, loggedIn, loginError, challenge,
    claim, claimPhase, claimRoot, openDaily: pick(openRows), unavailable, terminalRoots, receipts: [...receipts]};
"""


def _on_site(driver):
    try:
        url = urlparse(driver.current_url)
        return (url.scheme == "https" and url.hostname in SITE_HOSTS
                and url.port in (None, 443) and url.username is None and url.password is None)
    except Exception:
        return False


def _site_stop_status(driver):
    return _ACCESS_STATUS.get(observe_site_access(driver)) if _on_site(driver) else None


def _observe(driver):
    if not _on_site(driver):
        return {}
    try:
        result = driver.execute_script(_STATE_SCRIPT)
        return result if isinstance(result, dict) else {}
    except Exception as error:
        print(f"[LoneStar Casino] DOM observation failed: {type(error).__name__}")
        return {}


def _click(element):
    if element is None:
        return False
    try:
        if not element.is_displayed() or not element.is_enabled():
            return False
        element.click()
        return True
    except Exception as error:
        print(f"[LoneStar Casino] Candidate click failed: {type(error).__name__}")
        return False


async def _pause():
    await asyncio.sleep(POLL_INTERVAL)


# ───────────────────────────────────────────────────────────
# Login Flow
# ───────────────────────────────────────────────────────────
async def _login(driver, username=None, password=None):
    if _on_site(driver) and (stop_status := _site_stop_status(driver)):
        return stop_status
    driver.get(SITE_URL)
    opened_login = opened_email = submitted = direct_login = False
    filled_fields = None
    last_navigation = 0

    for attempt in range(LOGIN_POLLS):
        if stop_status := _site_stop_status(driver):
            return stop_status
        if not _on_site(driver):
            print("[LoneStar Casino] Navigation left the expected host.")
            return False
        state = _observe(driver)
        if state.get("challenge"):
            return VERIFICATION_REQUIRED
        if state.get("loggedIn"):
            return True
        if not username or not password:
            # Allow a saved session to settle, but never open or fill a login
            # modal without a credential configuration.
            if any(state.get(key) for key in ("form", "loginEntry", "emailEntry")):
                return False
            await _pause()
            continue
        if submitted and state.get("loginError"):
            return False

        if not submitted:
            form = state.get("form")
            if form:
                try:
                    fields = (form["email"], form["password"])
                    if filled_fields is None:
                        for field, value in zip(fields, (username, password)):
                            if not field.is_displayed() or not field.is_enabled():
                                raise ValueError("form no longer interactive")
                            field.clear()
                            field.send_keys(value)
                        filled_fields = fields
                    elif fields == filled_fields and form["submit"].is_enabled():
                        submitted = _click(form["submit"])
                        if not submitted:
                            print("[LoneStar Casino] Login form could not be submitted.")
                            return False
                        print("[LoneStar Casino] Submitted visible email login.")
                except Exception as error:
                    print(f"[LoneStar Casino] Login form changed: {type(error).__name__}")
                    return False
            elif filled_fields is not None:
                # A re-render can briefly remove the form after typing.
                pass
            elif not opened_email and state.get("emailEntry"):
                opened_email = _click(state["emailEntry"])
                if opened_email:
                    last_navigation = attempt
            elif not opened_login and state.get("loginEntry"):
                opened_login = _click(state["loginEntry"])
                if opened_login:
                    last_navigation = attempt

            if not form and filled_fields is None and not direct_login and attempt - last_navigation >= 5:
                if stop_status := _site_stop_status(driver):
                    return stop_status
                # An enabled-looking launcher sometimes does not mount the login modal.
                if urlparse(driver.current_url).fragment == "!login":
                    driver.refresh()
                else:
                    driver.get(LOGIN_URL)
                direct_login = opened_login = True

        await _pause()

    print("[LoneStar Casino] Authenticated state not confirmed.")
    return False


# ───────────────────────────────────────────────────────────
# Daily Bonus Flow & Verification
# ───────────────────────────────────────────────────────────
async def _claim(driver):
    opened = False
    before_receipts = set()
    before_terminal = []
    clicked_root = None
    clicked_phase = None
    before_open_receipts = set()
    clicked_dialog = False
    stable_terminal = 0

    for _ in range(BONUS_POLLS):
        if stop_status := _site_stop_status(driver):
            return stop_status
        state = _observe(driver)
        if state.get("challenge"):
            return VERIFICATION_REQUIRED
        if not _on_site(driver) or state.get("form"):
            return UNVERIFIED

        if clicked_phase:
            if set(state.get("receipts", ())) - before_receipts:
                return CLAIMED
            terminal = state.get("terminalRoots", ())
            if clicked_root is not None and clicked_root in terminal and clicked_root not in before_terminal:
                stable_terminal += 1
                if stable_terminal >= 3:
                    return CLAIMED
            else:
                stable_terminal = 0

            # Only a newly shown, daily-scoped dialog can offer a second Collect.
            if clicked_phase == "initial" and not clicked_dialog and state.get("claimPhase") == "dialog":
                if not _click(state.get("claim")):
                    return UNVERIFIED
                clicked_dialog = True
                clicked_root = state.get("claimRoot")
                before_terminal = state.get("terminalRoots", ())
        elif opened and set(state.get("receipts", ())) - before_open_receipts:
            return CLAIMED
        elif state.get("unavailable"):
            return UNAVAILABLE
        elif state.get("claim"):
            before_receipts = set(state.get("receipts", ()))
            before_terminal = state.get("terminalRoots", ())
            clicked_root = state.get("claimRoot")
            if not _click(state["claim"]):
                return UNVERIFIED
            clicked_phase = state.get("claimPhase") or "initial"
        elif not opened and state.get("openDaily"):
            before_open_receipts = set(state.get("receipts", ()))
            if not _click(state["openDaily"]):
                return UNVERIFIED
            opened = True

        await _pause()

    print("[LoneStar Casino] No fresh daily reward confirmation was observed.")
    return UNVERIFIED


# ───────────────────────────────────────────────────────────
# Discord Status & Screenshot
# ───────────────────────────────────────────────────────────
def _log_block_reference(driver):
    """Log only an opaque support ID, never the block page or visitor IP."""
    try:
        ray = driver.execute_script(r"""
            const footer = document.querySelector('#cf-error-details .cf-error-footer, .cf-error-footer');
            const text = footer?.innerText || document.body?.innerText || '';
            return text.match(/\bCloudflare\s+Ray\s+ID\s*:\s*([a-f0-9]{16,32})(?![a-z0-9])/i)?.[1] || null;
        """)
    except Exception:
        return
    if isinstance(ray, str) and re.fullmatch(r"[a-fA-F0-9]{16,32}", ray):
        time = datetime.now(timezone.utc).isoformat(timespec="seconds")
        print(f"[Lone Star Casino] Cloudflare Ray ID: {ray} ({time})")


async def _send_result(channel, driver, status):
    if _on_site(driver):
        if status == BLOCKED:
            _log_block_reference(driver)
        try:
            # Hide form values during the screenshot without altering any input.
            fields = driver.execute_script("""
                const fields = [...document.querySelectorAll(
                    'input[type="password"], input[type="email"], #poplogin_email, ' +
                    '#poplogin_password, input[name*="password" i], input[autocomplete="current-password"], ' +
                    'input[autocomplete="email"], input[autocomplete="username"], ' +
                    'input[name*="email" i], input[name*="username" i], ' +
                    'input[placeholder*="email" i], input[placeholder*="username" i], ' +
                    'input[aria-label*="email" i], input[aria-label*="username" i], ' +
                    'input[autocomplete="one-time-code"], #cf-footer-ip, .cf-footer-ip')];
                return fields.map(e => {
                    const before = e.style.getPropertyValue('visibility');
                    const priority = e.style.getPropertyPriority('visibility');
                    e.style.setProperty('visibility', 'hidden', 'important');
                    return [e, before, priority];
                });
            """)
            try:
                image = driver.get_screenshot_as_png()
            finally:
                try:
                    driver.execute_script("""
                        for (const [e, value, priority] of arguments[0] || []) {
                            if (value) e.style.setProperty('visibility', value, priority);
                            else e.style.removeProperty('visibility');
                        }
                    """, fields)
                except Exception:
                    pass
            if _on_site(driver) and image and image.startswith(b"\x89PNG\r\n\x1a\n"):
                filename = {
                    CLAIMED: "lonestar_claimed.png",
                    UNAVAILABLE: "lonestar_unavailable.png",
                    UNVERIFIED: "lonestar_unverified.png",
                    LOGIN_FAILED: "lonestar_login_failed.png",
                    BLOCKED: "lonestar_access_blocked.png",
                    VERIFICATION_REQUIRED: "lonestar_human_verification.png",
                }[status]
                attachment = discord.File(io.BytesIO(image), filename=filename)
                try:
                    await channel.send(status, file=attachment)
                finally:
                    attachment.close()
                return
        except Exception as error:
            print(f"[LoneStar Casino] Screenshot unavailable: {type(error).__name__}")

    await channel.send(status)


# ───────────────────────────────────────────────────────────
# Public Entry Points
# ───────────────────────────────────────────────────────────
async def lonestar_casino(ctx, driver, channel):
    await channel.send("Launching **LoneStar Casino**…")
    username, separator, password = (os.getenv("LONESTAR") or LONESTAR_CRED or "").partition(":")
    has_credentials = bool(separator and username.strip() and password)
    try:
        logged_in = await _login(driver, username.strip() if has_credentials else None,
                                 password if has_credentials else None)
    except Exception as error:
        print(f"[LoneStar Casino] Login failed: {type(error).__name__}")
        logged_in = False
    if logged_in is not True:
        status = logged_in or _site_stop_status(driver) or LOGIN_FAILED
        if status == LOGIN_FAILED and not has_credentials:
            print("[LoneStar Casino] Neither a saved session nor valid LONESTAR credentials are available.")
            await channel.send(status)
            return
        await _send_result(channel, driver, status)
        return

    await claim_lonestar_bonus(ctx, driver, channel)


async def claim_lonestar_bonus(ctx, driver, channel):
    checkpoint_wallet("lonestar", driver)
    try:
        status = await _claim(driver)
    except Exception as error:
        print(f"[LoneStar Casino] Claim verification failed: {type(error).__name__}")
        status = UNVERIFIED
    if status == UNVERIFIED:
        status = _site_stop_status(driver) or status
    await _send_result(channel, driver, status)
