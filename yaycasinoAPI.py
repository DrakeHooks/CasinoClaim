# Drake Hooks + WaterTrooper
# Casino Claim 2
# YayCasino API (SeleniumBase UC) — modeled after Zula flow
# Exposes: async def yaycasino_uc(ctx, channel)

import os
import tempfile
from urllib.parse import urlsplit
import discord
from dotenv import load_dotenv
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
COIN_STORE_BTN_XPATH = "/html/body/div[1]/div[2]/main/div[1]/div/nav/div[2]/button"
LOGIN_SUBMIT_XPATH = (
    "//form[.//input[@id='emailAddress'] and .//input[@id='password']]"
    "//button[@type='submit' and ("
    "translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz')='log in' or "
    "translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz')='login' or "
    "translate(normalize-space(.),'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz')='sign in')]"
)

# ───────────────────────────────────────────────────────────
# First-party navigation and screenshot helpers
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

def _force_click_xpath(sb: SB, xpath: str, timeout: float = 12) -> bool:
    """Click an element bound to the guarded document, not a fresh lookup."""
    _require_yay_origin(sb)
    try:
        element = sb.wait_for_element_visible(xpath, timeout=timeout)
        _require_yay_origin(sb)
        element.click()
    except UnexpectedYayNavigation:
        raise
    except Exception:
        _require_yay_origin(sb)
        return False
    _require_yay_origin(sb)
    return True


def _fill_login_field(sb: SB, field_id: str, value: str):
    _require_yay_origin(sb)
    selector = (
        "//form[.//input[@id='emailAddress'] and .//input[@id='password']]"
        f"//input[@id='{field_id}']"
    )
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
            # 1) Login
            sb.uc_open_with_reconnect(LOGIN_URL, 4)
            _require_yay_origin(sb)
            sb.wait_for_ready_state_complete()
            _require_yay_origin(sb)
            print("[YayCasino] Login page loaded.")
            accept_cookie_banner(sb, passes=1)
            _require_yay_origin(sb)

            try:
                _fill_login_field(sb, EMAIL_ID, username)
                password_field = _fill_login_field(sb, PASSWORD_ID, password)
            except UnexpectedYayNavigation:
                raise
            except Exception as error:
                print(f"[YayCasino][ERROR] Login fields not found: {type(error).__name__}")
                _require_yay_origin(sb)
                await channel.send("Yay Casino Login Failed.")
                return

            # Submit only the first-party email/password form. Do not use
            # the global GUI click, which may target a different browser tab.
            _require_yay_origin(sb)
            try:
                password_field.send_keys(Keys.ENTER)
            except Exception:
                _require_yay_origin(sb)
                if not _force_click_xpath(sb, LOGIN_SUBMIT_XPATH, timeout=10):
                    print("[YayCasino][ERROR] Could not submit login.")
                    _require_yay_origin(sb)
                    await channel.send("Yay Casino Login Failed.")
                    return
            _require_yay_origin(sb)

            # 2) Verify login and close popups
            sb.wait(3)
            _close_popups_flexible(sb)
            if login_form_visible(sb):
                _require_yay_origin(sb)
                await channel.send("Yay Casino Login Failed.")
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
