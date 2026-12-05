# Drake Hooks + WaterTrooper
# Casino Claim 2
# YayCasino API (SeleniumBase UC) — modeled after Zula flow
# Exposes: async def yaycasino_uc(ctx, channel)

import io
import os
import tempfile
from urllib.parse import urlsplit
import discord
from dotenv import load_dotenv
from selenium.common.exceptions import ElementClickInterceptedException, ElementNotInteractableException
from selenium.webdriver import ActionChains
from selenium.webdriver.common.keys import Keys
from seleniumbase import SB
from claim_state import (
    accept_cookie_banner, close_google_prompt, daily_card_snapshot,
    login_form_visible, reward_success_signatures, wait_for_daily_confirmation,
)

load_dotenv()

# Expect "email:password" in YAYCASINO
YAY_CRED = os.getenv("YAYCASINO", "")

# ───────────────────────────────────────────────────────────
# Constants
# ───────────────────────────────────────────────────────────
LOGIN_URL = "https://www.yaycasino.com/login"
YAY_HOSTS = frozenset({"yaycasino.com", "www.yaycasino.com"})
UNEXPECTED_NAVIGATION = "Yay Casino Stopped: Unexpected Navigation."

# Auth fields
EMAIL_ID = "emailAddress"
PASSWORD_ID = "password"

# Buttons / XPaths
LOGIN_BTN_XPATH = "/html/body/div[1]/div[2]/div[1]/div[2]/div/div/div[1]/form/div[5]/button"
COIN_STORE_BTN_XPATH = "/html/body/div[1]/div[2]/main/div[1]/div/nav/div[2]/button"
LOGIN_SUBMIT_XPATH = (
    "//form[.//input[@id='emailAddress'] and .//input[@id='password']]"
    "//button[@type='submit']"
)

# ───────────────────────────────────────────────────────────
# Yay Casino Helpers
# ───────────────────────────────────────────────────────────

class UnexpectedYayNavigation(Exception):
    """Raised before interacting with a page outside Yay's HTTPS origins."""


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


async def _send_login_failure(sb: SB, channel: discord.abc.Messageable):
    caption = "Yay Casino Login Failed."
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


def _fill_login_field(sb: SB, field_id: str, value: str):
    _require_yay_origin(sb)
    selector = f"input[id='{field_id}']"
    field = sb.wait_for_element_visible(selector, timeout=10)
    _require_yay_origin(sb)
    field.clear()
    _require_yay_origin(sb)
    # If the document changes after the check, this WebElement goes stale;
    # Selenium cannot resolve the same selector on a different website.
    field.send_keys(value)
    _require_yay_origin(sb)
    return field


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
async def yaycasino_uc(ctx, channel: discord.abc.Messageable):
    """
    YayCasino via SeleniumBase (uc=True).
    - Zula-style behavior:
      • Sends one concise final status with a screenshot.
      • Separates verified claims, unavailable rewards, and unverified results.
    """
    await channel.send("Launching **YayCasino** (UC)…")

    if ":" not in YAY_CRED:
        await channel.send("❌ Missing `YAYCASINO` as 'email:password' in your .env.")
        return

    username, password = YAY_CRED.split(":", 1)

    try:
        with SB(uc=True, headed=True) as sb:
            # 1) Open the original login route and fill the original fields.
            try:
                sb.uc_open_with_reconnect(LOGIN_URL, 4)
                sb.wait_for_ready_state_complete()
                _require_yay_origin(sb)
                print("[YayCasino] Login page loaded.")
                accept_cookie_banner(sb)

                _fill_login_field(sb, EMAIL_ID, username)
                sb.wait(5)
                password_field = _fill_login_field(sb, PASSWORD_ID, password)
                # Keep the old form-settle time without clicking verification.
                sb.wait(10)
                _require_yay_origin(sb)

                # Enter first, then the original login button as fallback.
                try:
                    password_field.send_keys(Keys.ENTER)
                except Exception:
                    _require_yay_origin(sb)
                    if not _try_click_any(sb, [LOGIN_BTN_XPATH, LOGIN_SUBMIT_XPATH], timeout_each=10):
                        raise RuntimeError("Could not submit Yay login")

                # 2) Let the login settle before inspecting the active page.
                sb.wait(3)
                _close_popups_flexible(sb)
                still_on_login = login_form_visible(sb)
            except UnexpectedYayNavigation:
                raise
            except Exception as error:
                print(f"[YayCasino] Login failed: {type(error).__name__}")
                await _send_login_failure(sb, channel)
                return

            if still_on_login:
                await _send_login_failure(sb, channel)
                return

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
                await _send_post_claim(sb, channel, "yaycasino_claimed.png", "Yay Casino Daily Bonus Claimed!")
                print("[YayCasino] Daily Bonus confirmed.")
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
