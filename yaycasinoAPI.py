# Drake Hooks + WaterTrooper
# Casino Claim 2
# YayCasino API (SeleniumBase UC) — modeled after Zula flow
# Exposes: async def yaycasino_uc(ctx, channel)

import io
import os
import re
import tempfile
from urllib.parse import urlsplit
import discord
from dotenv import load_dotenv
from casino_credentials import read_login
from balance_gatherer import balance_browser, checkpoint_wallet, record_yay_claim_countdown
from selenium.common.exceptions import ElementClickInterceptedException, ElementNotInteractableException
from selenium.webdriver import ActionChains
from selenium.webdriver.common.keys import Keys
from seleniumbase import SB
from claim_state import (
    accept_cookie_banner, close_google_prompt, daily_card_snapshot,
    reward_success_signatures, wait_for_daily_confirmation,
)

load_dotenv()

# ───────────────────────────────────────────────────────────
# Constants
# ───────────────────────────────────────────────────────────
LOGIN_URL = "https://www.yaycasino.com/login"
YAY_HOSTS = frozenset({"yaycasino.com", "www.yaycasino.com"})
UNEXPECTED_NAVIGATION = "Yay Casino Stopped: Unexpected Navigation."
LOGIN_FAILED = "Yay Casino Login Failed."
VERIFICATION_REQUIRED = "[Yay Casino] Human Verification Required."
LOGIN_POLLS = 20
LOGIN_RESULT_POLLS = 40
LOGIN_POLL_INTERVAL = 0.5

COUNTDOWN_XPATH = "/html/body/div[6]/div/div[1]/div/div/div[2]/div[3]/div[2]/div[1]/div[1]/div"
COIN_STORE_BTN_XPATH = "/html/body/div[1]/div[2]/main/div[1]/div/nav/div[2]/button"


# ───────────────────────────────────────────────────────────
# Visible login form and verification candidacy
# ───────────────────────────────────────────────────────────
_LOGIN_SCAN = r"""
if (location.protocol !== 'https:' || !['yaycasino.com', 'www.yaycasino.com'].includes(location.hostname)
    || (location.port && location.port !== '443')) return null;
const norm = value => (value || '').replace(/\s+/g, ' ').trim().toLowerCase();
const visible = e => {
    if (!e || !e.getClientRects().length || e.closest('[hidden], [inert], [aria-hidden="true"]')) return false;
    const r = e.getBoundingClientRect();
    return r.width > 0 && r.height > 0 &&
        e.checkVisibility({checkOpacity:true, checkVisibilityCSS:true});
};
const all = (root, selector) => [...root.querySelectorAll(selector)].filter(visible);
const enabled = e => !e.closest(':disabled, [aria-disabled="true"]') && !e.readOnly;
const named = e => norm(e.getAttribute('aria-label') || e.innerText || e.value);
const ranked = rows => {
    const best = Math.max(...rows.map(row => row.score));
    const winners = rows.filter(row => row.score === best);
    return winners.length === 1 ? winners[0].element : null;
};
const verificationText = /^(?:please (?:complete|pass) (?:the |this )?(?:human |security )?verification|please verify (?:that )?you are human|verify (?:that )?you are human|human verification required)[.!]?$/;
const accessChallenge = visible(document.querySelector('#challenge-form'));
const verification = accessChallenge || all(document, '[role="alert"], [aria-live], p, small, span, div')
    .some(e => verificationText.test(norm(e.innerText)));
const passwordInputs = all(document, 'input[type="password"]').filter(e =>
    e.autocomplete !== 'new-password' && enabled(e));
const emailScore = e => {
    if (e.id === 'emailAddress') return 30;
    if (e.type === 'email' || ['email', 'username'].includes(e.autocomplete)) return 20;
    if (/^(?:email|emailaddress|username)$/i.test(e.name) ||
        /^email(?: address)?$/.test(norm(e.getAttribute('aria-label'))) ||
        [...(e.labels || [])].some(label => /^email(?: address)?$/.test(norm(label.innerText)))) return 10;
    return 0;
};
const pairs = [];
for (const password of passwordInputs) {
    const native = password.form || password.closest('[role="form"]');
    for (let root = native || password.parentElement, depth = 0;
         root && root !== document.body && depth < 7;
         root = native ? null : root.parentElement, depth++) {
        const emailChoices = all(root, 'input[type="email"], input[type="text"], input:not([type])')
            .filter(e => enabled(e) && e.form === password.form);
        const email = ranked(emailChoices.map(element => ({element, score:emailScore(element)}))
            .filter(row => row.score > 0));
        if (!email) continue;
        const submit = ranked(all(root, 'button, input[type="submit"], [role="button"]')
            .filter(e => /^(?:log in|login|sign in)$/.test(named(e)) &&
                (!e.form || e.form === password.form) &&
                (!e.hasAttribute('formaction') || e.formAction === password.form?.action))
            .map(element => ({element, score:element.type === 'submit' ? 2 : 1})));
        if (!submit) continue;
        if (password.form && new URL(password.form.action, location.href).origin !== location.origin) break;
        pairs.push({email, password, submit, ready:enabled(submit)});
        break;
    }
}
// A missing form by itself can also mean loading, an error, or a guest
// page. Look for the same kind of positive lobby evidence as Luck Party.
const nav = all(document, 'header :is(button, a, [role="button"]), ' +
    'nav :is(button, a, [role="button"]), [role="navigation"] :is(button, a, [role="button"]), [role="menuitem"]');
const guest = nav.some(e => /^(?:log in|login|sign in|sign up|register)$/.test(named(e)));
const signOut = nav.some(e => /^(?:log out|logout|sign out)$/.test(named(e)));
const rewards = nav.some(e => /^(?:free coins|get coins|rewards)$/.test(named(e))) ||
    all(document, 'button.get-coins-btn').length > 0;
const lobby = /^\/lobby(?:\/|$)/.test(location.pathname);
const inSignIn = /^\/(?:login|sign-in|signup|sign-up)(?:\/|$)/.test(location.pathname);
const signedIn = !verification && !guest && !inSignIn &&
    all(document, 'input[type="password"]').length === 0 && (signOut || (lobby && rewards));
const rejected = all(document, '[role="alert"], [aria-live], p, small').some(e =>
    /^(?:invalid (?:email or password|credentials)|incorrect (?:email or password|password)|wrong password)[.!]?$/.test(norm(e.innerText)));
return {verification, signedIn, rejected, form:pairs.length === 1 ? pairs[0] : null};
"""


# ───────────────────────────────────────────────────────────
# Yay Casino Helpers
# ───────────────────────────────────────────────────────────

class UnexpectedYayNavigation(Exception):
    """Raised before interacting with a page outside Yay's HTTPS origins."""


class YayVerificationRequired(Exception):
    """Raised when Yay shows a human verification requirement."""


def _require_yay_origin(sb: SB):
    try:
        location = urlsplit(sb.get_current_url())
        accepted = (
            location.scheme == "https"
            and location.hostname in YAY_HOSTS
            and location.port in (None, 443)
            and location.username is None
            and location.password is None
        )
    except Exception:
        accepted = False
    if not accepted:
        raise UnexpectedYayNavigation()


async def _send_post_claim(sb: SB, channel: discord.abc.Messageable, path: str, caption: str):
    """Only used on successful claim to avoid screenshot spam."""
    _require_yay_origin(sb)
    try:
        sb.save_screenshot(path)
        _require_yay_origin(sb)
        await channel.send(caption, file=discord.File(path))
    finally:
        try:
            if os.path.exists(path):
                os.remove(path)
        except Exception:
            pass

async def _send_status_shot(sb: SB, channel: discord.abc.Messageable, caption: str, prefix: str):
    """
    One-off screenshot for 'unavailable' or 'error' states.
    Creates a temp file, attaches it, and cleans up.
    """
    _require_yay_origin(sb)
    fd, tmp_path = tempfile.mkstemp(prefix=f"{prefix}_", suffix=".png", dir="/tmp")
    os.close(fd)
    try:
        sb.save_screenshot(tmp_path)
        _require_yay_origin(sb)
        await channel.send(caption, file=discord.File(tmp_path))
    except UnexpectedYayNavigation:
        raise
    except Exception:
        _require_yay_origin(sb)
        # Fallback to text-only if screenshot fails
        try:
            await channel.send(caption)
        except Exception:
            pass
    finally:
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except Exception:
            pass

# Hide editable fields and embedded documents without covering the site's
# error messages. Verify the mask stayed in the captured document.
_LOGIN_SHOT_MASK = """
const selector = 'input, textarea, [contenteditable], iframe, object, embed';
const style = document.createElement('style');
style.textContent = selector + ' { visibility: hidden !important; }';
document.documentElement.appendChild(style);
return style;
"""
_LOGIN_SHOT_MASK_ACTIVE = """
return !!arguments[0]?.isConnected &&
    [...document.querySelectorAll('input, textarea, [contenteditable], iframe, object, embed')]
        .every(e => ['hidden', 'collapse'].includes(getComputedStyle(e).visibility));
"""


async def _send_login_failure(sb: SB, channel: discord.abc.Messageable, caption=LOGIN_FAILED):
    mask = None
    attachment = None
    _require_yay_origin(sb)
    try:
        mask = sb.execute_script(_LOGIN_SHOT_MASK)
        if sb.execute_script(_LOGIN_SHOT_MASK_ACTIVE, mask) is not True:
            raise RuntimeError("Could not hide login fields")
        _require_yay_origin(sb)
        image = sb.driver.get_screenshot_as_png()
        _require_yay_origin(sb)
        if sb.execute_script(_LOGIN_SHOT_MASK_ACTIVE, mask) is not True:
            raise RuntimeError("Login screenshot mask was lost")
        if not image or not image.startswith(b"\x89PNG\r\n\x1a\n"):
            raise RuntimeError("Could not capture a PNG")
        attachment = discord.File(io.BytesIO(image), filename="yaycasino_login_failed.png")
    except UnexpectedYayNavigation:
        raise
    except Exception as error:
        _require_yay_origin(sb)
        print(f"[YayCasino] Login screenshot unavailable: {type(error).__name__}")
    finally:
        if mask is not None:
            try:
                _require_yay_origin(sb)
                sb.execute_script("arguments[0].remove();", mask)
            except Exception:
                pass

    try:
        _require_yay_origin(sb)
        if attachment is None:
            await channel.send(caption)
        else:
            try:
                await channel.send(caption, file=attachment)
            except Exception:
                _require_yay_origin(sb)
                await channel.send(caption)
    finally:
        if attachment is not None:
            attachment.close()


def _force_click_xpath(sb: SB, xpath: str, timeout: float = 12) -> bool:
    """Scroll and click; retry a blocked control once after hover."""
    _require_yay_origin(sb)
    try:
        element = sb.wait_for_element_visible(xpath, timeout=timeout)
        _require_yay_origin(sb)
    except UnexpectedYayNavigation:
        raise
    except Exception:
        _require_yay_origin(sb)
        return False
    try:
        sb.scroll_to(xpath)
    except Exception:
        pass

    _require_yay_origin(sb)
    try:
        element.click()
        return True
    except (ElementClickInterceptedException, ElementNotInteractableException):
        _require_yay_origin(sb)
        try:
            # As in the old slow-click fallback, let hover state settle first.
            # A real pointer event still respects browser overlays.
            actions = ActionChains(sb.driver).move_to_element(element).pause(0.2)
            actions.perform()
            _require_yay_origin(sb)
            # Verify the pointer would hit the intended element, not an
            # intervening dialog. Never synthesize a DOM click.
            if sb.execute_script("""
                const e = arguments[0], r = e.getBoundingClientRect();
                const x = (Math.max(0, r.left) + Math.min(innerWidth, r.right)) / 2;
                const y = (Math.max(0, r.top) + Math.min(innerHeight, r.bottom)) / 2;
                return e.contains(document.elementFromPoint(x, y));
            """, element) is not True:
                return False
            element.click()
            return True
        except UnexpectedYayNavigation:
            raise
        except Exception:
            _require_yay_origin(sb)
            return False
    except Exception:
        _require_yay_origin(sb)
        return False


def _login_state(sb: SB):
    _require_yay_origin(sb)
    state = sb.execute_script(_LOGIN_SCAN)
    _require_yay_origin(sb)
    if isinstance(state, dict) and state.get("verification"):
        raise YayVerificationRequired()
    return state if isinstance(state, dict) else {}


def _wait_login_state(sb: SB, done, polls=LOGIN_POLLS):
    for poll in range(polls + 1):
        state = _login_state(sb)
        if done(state):
            return state
        if poll < polls:
            sb.wait(LOGIN_POLL_INTERVAL)
    return {}


def _fill_login_field(sb: SB, field, value: str):
    _require_yay_origin(sb)
    field.clear()
    _require_yay_origin(sb)
    # Use the element from the observed document, not a fresh selector lookup.
    field.send_keys(value)
    _require_yay_origin(sb)


async def _login(sb, channel, username, password):
    try:
        sb.uc_open_with_reconnect(LOGIN_URL, 4)
        sb.wait_for_ready_state_complete()
        if _login_state(sb).get("signedIn"):
            _close_popups_flexible(sb)
            return True
        accept_cookie_banner(sb)

        state = _wait_login_state(sb, lambda s: s.get("signedIn") or s.get("form"))
        if state.get("signedIn"):
            _close_popups_flexible(sb)
            return True
        form = state.get("form")
        if not form:
            raise RuntimeError("No unique email and password form")

        _fill_login_field(sb, form["email"], username)
        sb.wait(5)
        state = _login_state(sb)
        updated = state.get("form") or {}
        if any(updated.get(key) != form[key] for key in ("email", "password")):
            raise RuntimeError("Login form changed during entry")
        _fill_login_field(sb, form["password"], password)
        sb.wait(10)

        state = _wait_login_state(sb, lambda s: (s.get("form") or {}).get("ready"))
        updated = state.get("form") or {}
        if not updated.get("ready") or any(updated.get(key) != form[key] for key in ("email", "password")):
            raise RuntimeError("Login submit could not be verified")
        _require_yay_origin(sb)
        try:
            form["password"].send_keys(Keys.ENTER)
        except Exception:
            # An unconfirmed Enter must not trigger a second submission on
            # a changed form or a newly presented verification screen.
            state = _login_state(sb)
            latest = state.get("form") or {}
            if not latest.get("ready") or any(latest.get(k) != updated[k] for k in ("email", "password", "submit")):
                raise
            latest["submit"].click()

        sb.wait(3)
        result = _wait_login_state(
            sb, lambda s: s.get("signedIn") or s.get("rejected"), polls=LOGIN_RESULT_POLLS,
        )
        if not result.get("signedIn"):
            raise RuntimeError("Yay did not show a signed-in lobby")
        _close_popups_flexible(sb)
        return True
    except YayVerificationRequired:
        await _send_login_failure(sb, channel, VERIFICATION_REQUIRED)
        return False
    except UnexpectedYayNavigation:
        raise
    except Exception as error:
        print(f"[YayCasino] Login failed: {type(error).__name__}")
        await _send_login_failure(sb, channel)
        return False


def _try_click_any(sb: SB, xpaths, timeout_each=10) -> bool:
    for xp in xpaths:
        if _force_click_xpath(sb, xp, timeout=timeout_each):
            return True
    return False

def _close_popups_flexible(sb: SB):
    """Dismiss consent and unrelated Google offers, not reward receipts."""
    for _ in range(3):
        _require_yay_origin(sb)
        accepted = accept_cookie_banner(sb, passes=1)
        _require_yay_origin(sb)
        closed = close_google_prompt(sb)
        _require_yay_origin(sb)
        if not accepted and not closed:
            break


# ───────────────────────────────────────────────────────────
# Daily Bonus candidacy and verification
# ───────────────────────────────────────────────────────────

# The clock is a sibling of the daily reward tile, not its child.
_DAILY_TIMER_SCAN = r"""
const norm = s => (s || '').replace(/\s+/g, ' ').trim();
const visible = e => !!(e && e.getClientRects().length &&
    !e.closest('[hidden], [inert], [aria-hidden="true"]') &&
    e.checkVisibility({checkOpacity:true, checkVisibilityCSS:true}));
const all = (root, q) => [...root.querySelectorAll(q)].filter(visible);
const names = 'h1,h2,h3,h4,h5,h6,[role="heading"],p,span,div';
const controls = 'button, [role="button"], input[type="button"], input[type="submit"]';
const label = e => norm(e.getAttribute('aria-label') || e.innerText || e.value);
const wrapper = '.daily-bonus-box-wrap, [data-sentry-component="DailyBonusBox"]';
const timerSelector = '.daily-bonus-rolling-timers .countdown-timer, ' +
    '.countdown-timer, [data-sentry-component="CountdownTimer"]';
const clockText = /^unlocks in(?:\s|(?=\d))/i;
const incompatible = /\b(?:google (?:connect|grab)|checkout|buy now|special offer|free spins)\b/i;
const candidates = new Map();
const add = (element, score) => {
    if (!visible(element)) return;
    const value = norm(element.innerText);
    if (!clockText.test(value) || value.length > 70) return;
    const wrapped = element.closest(wrapper);
    const base = wrapped || element.parentElement;
    for (let root = base, i = 0; root && i < 5 && root !== document.body;
         root = wrapped ? null : root.parentElement, i++) {
        const valueInRoot = norm(root.innerText);
        if (valueInRoot.length > 650 || incompatible.test(valueInRoot)) break;
        if (!all(root, names).some(e => /^daily bonus$/i.test(norm(e.innerText)))) continue;
        const collect = all(root, controls).filter(e =>
            /^(?:(?:collect|claim)(?: now| daily bonus)?|(?:already )?(?:collected|claimed))$/i.test(label(e)));
        if (collect.length !== 1) continue;
        const button = collect[0];
        const locked = button.closest(':disabled, [aria-disabled="true"], [disabled]') ||
            /^(?:already )?(?:collected|claimed)$/i.test(label(button));
        if (!locked) break;
        candidates.set(element, {value, score:score + (wrapped ? 20 : 0)});
        break;
    }
};
for (const element of all(document, timerSelector)) {
    add(element, element.closest('.daily-bonus-rolling-timers') ? 30 : 20);
}
const fallback = document.evaluate(arguments[0], document, null,
    XPathResult.FIRST_ORDERED_NODE_TYPE, null).singleNodeValue;
if (fallback && !candidates.has(fallback)) add(fallback, 10);

const rows = [...candidates.values()];
const top = Math.max(...rows.map(row => row.score));
return [...new Set(rows.filter(row => row.score === top).map(row => row.value))];
"""

_CLOCK_UNITS = re.compile(
    r"unlocks\s+in\s*(?:(\d{1,3})\s*h\s*)?(?:(\d{1,2})\s*m\s*)?(?:(\d{1,2})\s*s\s*)?",
    re.IGNORECASE,
)
_CLOCK_COLON = re.compile(r"unlocks\s+in\s*(\d{1,3}):(\d{2}):(\d{2})", re.IGNORECASE)


def _format_daily_countdown(value):
    if not isinstance(value, str):
        return None
    match = _CLOCK_COLON.fullmatch(value.strip()) or _CLOCK_UNITS.fullmatch(value.strip())
    if not match or not any(match.groups()):
        return None
    h, m, sec = (int(part or 0) for part in match.groups())
    if m >= 60 or sec >= 60 or h + m + sec == 0:
        return None
    return f"{h:02d}:{m:02d}:{sec:02d}"


def _read_daily_countdown(sb: SB):
    _require_yay_origin(sb)
    try:
        raw = sb.execute_script(_DAILY_TIMER_SCAN, COUNTDOWN_XPATH)
    except Exception as error:
        _require_yay_origin(sb)
        print(f"[YayCasino] Countdown observation failed: {type(error).__name__}")
        return None
    _require_yay_origin(sb)
    if not isinstance(raw, list) or len(raw) != 1:
        return None
    return _format_daily_countdown(raw[0])


def _daily_unavailable(sb: SB) -> bool:
    _require_yay_origin(sb)
    card = daily_card_snapshot(sb).get("card")
    return bool(card and card["unavailable"] and not card["enabled"])


def _find_daily_card(sb: SB):
    for _ in range(8):
        _require_yay_origin(sb)
        observation = daily_card_snapshot(sb)
        card = observation.get("card")
        if card is not None:
            return card
        _close_popups_flexible(sb)
        sb.wait(0.5)
    return None


# ───────────────────────────────────────────────────────────
# Main UC-based flow (Zula-style)
# ───────────────────────────────────────────────────────────
def _record_post_claim_countdown(sb: SB):
    """Store the new locked timer privately without a follow-up Discord message."""
    for attempt in range(3):
        try:
            remaining = _read_daily_countdown(sb)
            if remaining:
                record_yay_claim_countdown(remaining)
                return
            if attempt < 2:
                sb.wait(0.35)
        except Exception as error:
            print("[YayCasino] Post-claim countdown observation skipped: "
                  f"{type(error).__name__}")
            return


async def yaycasino_uc(ctx, channel: discord.abc.Messageable):
    """
    YayCasino via SeleniumBase (uc=True).
    - Zula-style behavior:
      • Sends one concise final status with a screenshot.
      • Separates verified claims, unavailable rewards, and unverified results.
    """
    await channel.send("Launching **YayCasino** (UC)…")

    credentials = read_login("YAYCASINO")
    if ":" not in credentials:
        await channel.send("❌ Missing `YAYCASINO` as 'email:password' in your .env.")
        return

    username, password = credentials.split(":", 1)

    try:
        with balance_browser(SB(uc=True, headed=True), "yaycasino") as sb:
            # 1–2) Sign in with the visible first-party email form.
            if not await _login(sb, channel, username, password):
                return

            checkpoint_wallet("yaycasino", sb)

            # 3) Open Rewards / Get Coins
            opened_rewards = _try_click_any(
                sb,
                [
                    COIN_STORE_BTN_XPATH,
                    "//button[contains(.,'Free Coins') or contains(.,'Rewards') or contains(.,'Get Coins')]",
                ],
                timeout_each=12,
            )
            if not opened_rewards:
                print("[YayCasino] Rewards/Coins button not found.")
                await _send_status_shot(sb, channel, "Yay Casino Daily Bonus Unverified.", "yaycasino_unavailable")
                return

            sb.wait(10)  # allow the rewards modal to render fully
            print("[YayCasino] Rewards modal should be open (proceeding).")

            # 4) Click Collect / Claim only inside an identified Daily Bonus card
            _close_popups_flexible(sb)
            card = _find_daily_card(sb)
            # A valid locked daily clock is more useful than an unavailable
            # screenshot, but it never overrides a claimable daily candidate.
            countdown = _read_daily_countdown(sb)
            if countdown and (not card or not card["enabled"]):
                await channel.send(f"Next Yay Casino Bonus Available in: {countdown}")
                return
            if card is None:
                print("[YayCasino] No unique Daily Bonus card identified.")
                await _send_status_shot(sb, channel, "Yay Casino Daily Bonus Unverified.", "yaycasino_no_card")
                return
            if card["unavailable"] and not card["enabled"]:
                await _send_status_shot(sb, channel, "Yay Casino Daily Bonus Unavailable.", "yaycasino_unavailable")
                return
            if card["button"] is None or card["unavailable"]:
                print("[YayCasino] No uniquely enabled Daily Bonus action.")
                await _send_status_shot(sb, channel, "Yay Casino Daily Bonus Unverified.", "yaycasino_no_candidate")
                return

            _require_yay_origin(sb)
            before = reward_success_signatures(sb)
            _require_yay_origin(sb)
            try:
                # A real Selenium click respects an obstructing overlay.
                card["button"].click()
            except Exception as error:
                print(f"[YayCasino] Daily Bonus click failed: {type(error).__name__}")
                await _send_status_shot(sb, channel, "Yay Casino Daily Bonus Unverified.", "yaycasino_click_failed")
                return

            # 5) Require actual confirmation, not merely a successful click.
            _require_yay_origin(sb)
            verified = wait_for_daily_confirmation(sb, before, _daily_unavailable)
            _require_yay_origin(sb)
            if verified:
                try:
                    await _send_post_claim(sb, channel, "yaycasino_claimed.png", "Yay Casino Daily Bonus Claimed!")
                    print("[YayCasino] Daily Bonus confirmed.")
                finally:
                    _record_post_claim_countdown(sb)
            else:
                print("[YayCasino] Daily Bonus click had no verified confirmation.")
                await _send_status_shot(sb, channel, "Yay Casino Daily Bonus Unverified.", "yaycasino_unverified")

    except UnexpectedYayNavigation:
        # Untrusted pages may display Google credentials or other private text.
        print("[YayCasino] Stopped after leaving the configured Yay Casino origin.")
        await channel.send(UNEXPECTED_NAVIGATION)
    except Exception as error:
        print(f"[YayCasino][ERROR] Exception during automation: {type(error).__name__}")
        await channel.send("Yay Casino Daily Bonus Unverified.")
