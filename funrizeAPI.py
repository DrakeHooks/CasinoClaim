# Drake Hooks + WaterTrooper
# Casino Claim 2
# Funrize API (observe the daily card and modal; verify any claim before reporting).

from balance_gatherer import checkpoint_wallet, record_claim_countdown
import os
import io
import asyncio
import time
import discord
from urllib.parse import urlsplit
from dotenv import load_dotenv
from casino_credentials import read_login
from typing import Optional

from site_access import ACCESS_DENIED, HUMAN_VERIFICATION, observe_site_access
from funrize_surfaces import FUNRIZE_SURFACE, pick_funrize_timer

from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, ElementClickInterceptedException, StaleElementReferenceException, WebDriverException

# ───────────────────────────────────────────────────────────
# Config & Constants
# ───────────────────────────────────────────────────────────
load_dotenv()

SITE_URL  = "https://funrize.com"
STORE_URL = "https://funrize.com/promotions"

# ───────────────────────────────────────────────────────────
# Helpers
# ───────────────────────────────────────────────────────────
def wait_clickable(driver, by, sel, timeout=10):
    return WebDriverWait(driver, timeout).until(EC.element_to_be_clickable((by, sel)))

def wait_present(driver, by, sel, timeout=10):
    return WebDriverWait(driver, timeout).until(EC.presence_of_element_located((by, sel)))

def safe_click(driver, el):
    try:
        driver.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
    except Exception:
        pass
    try:
        el.click()
    except ElementClickInterceptedException:
        driver.execute_script("arguments[0].click();", el)

def _surface(driver, action):
    try:
        result = driver.execute_script(FUNRIZE_SURFACE, action)
        return result if isinstance(result, dict) else {}
    except (WebDriverException, TypeError):
        return {}


def read_funrize_page_countdown(driver) -> Optional[str]:
    return pick_funrize_timer(_surface(driver, "page").get("timers"))


def read_funrize_modal_countdown(driver) -> Optional[str]:
    return pick_funrize_timer(_surface(driver, "modal").get("timers"))


def _expiry(driver):
    for mode in ("page", "modal"):
        if timer := pick_funrize_timer(_surface(driver, mode).get("timers"), kind="expiry"):
            return timer
    return None


async def _send_countdown(channel, timer):
    # Do not depend on the configured Discord channel echo to fill the dashboard.
    record_claim_countdown("funrize", timer)
    print("[Funrize] Observed the daily reward countdown.")
    await channel.send(f"Next Funrize Bonus Available in: {timer}")


async def _report_countdown(driver, channel, *, tries=1, prior=None, page_first=False,
                            include_expiry=True):
    """Report a scoped daily timer only after the claim attempt has been handled."""
    readers = (read_funrize_page_countdown, read_funrize_modal_countdown) if page_first else (
        read_funrize_modal_countdown, read_funrize_page_countdown)
    timer = expiry = None
    for i in range(tries):
        if i:
            await asyncio.sleep(0.3)
        if _surface(driver, "popup").get("state") in {"protected", "login"}:
            return False
        timer = next((value for read in readers if (value := read(driver))), None)
        if timer:
            break
        if include_expiry:
            expiry = _expiry(driver) or expiry
            if expiry and tries == 1:
                break
    if not timer and prior is not None:
        # The modal can replace the card when the card timer is already known.
        # Account for the time spent waiting for its Collect control.
        observation, observed_at = prior
        hours, minutes, seconds = map(int, observation.split(":"))
        remaining = hours * 3600 + minutes * 60 + seconds - int(time.monotonic() - observed_at)
        if remaining > 0:
            hours, rest = divmod(remaining, 3600)
            minutes, seconds = divmod(rest, 60)
            timer = f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    if timer:
        await _send_countdown(channel, timer)
        return True
    if expiry:
        record_claim_countdown("funrize", expiry, kind="expiry")
        print("[Funrize] Observed the current daily reward expiration, not the next unlock.")
        await channel.send(f"Funrize Daily Bonus Expires in: {expiry}")
        return True
    return False


async def _settle_promotions(driver):
    """Dismiss only unique, frontmost non-claim offers, once per visible control."""
    clicked = set()
    for _ in range(6):
        view = _surface(driver, "popup")
        state = view.get("state")
        if state not in {"promotion", "overlay"}:
            return state not in {"protected", "login"}
        close = view.get("element") if state == "promotion" else None
        if close is not None and getattr(close, "id", None) not in clicked:
            key = getattr(close, "id", None)
            clicked.add(key)
            try:
                close.click()
                print("[Funrize] Dismissed a promotional popup.")
            except WebDriverException:
                pass  # A re-render may have removed this control; re-observe.
        await asyncio.sleep(0.35)
    return _surface(driver, "popup").get("state") not in {"protected", "login", "promotion", "overlay"}


async def _after_popup_check(driver, channel, *, report_timer=False):
    if await _settle_promotions(driver):
        return True
    if not await _report_access_stop(driver, channel):
        # Reading a rendered daily card is distinct from attempting Collect.
        if report_timer:
            await _report_countdown(driver, channel)
        await _send_unverified(driver, channel)
    return False


async def send_screenshot(channel: discord.TextChannel, driver, name="funrize.png"):
    driver.save_screenshot(name)
    await channel.send(file=discord.File(name))
    try:
        os.remove(name)
    except OSError:
        pass

# ───────────────────────────────────────────────────────────
# Website Access Status
# ───────────────────────────────────────────────────────────
def _on_site(driver):
    try:
        url = urlsplit(driver.current_url)
        return (url.scheme == "https" and url.hostname in {"funrize.com", "www.funrize.com"} and
                url.port in (None, 443) and url.username is None and url.password is None)
    except (ValueError, TypeError, AttributeError, WebDriverException):
        return False


async def _report_access_stop(driver, channel, *, before_navigation=False):
    if not _on_site(driver):
        if before_navigation:
            return False
        await channel.send("Funrize Stopped: Unexpected Navigation.")
        return True
    state = observe_site_access(driver)
    if state == ACCESS_DENIED:
        await channel.send("Funrize Access Blocked by Site. No further attempts this run.")
    elif state == HUMAN_VERIFICATION:
        await channel.send("[Funrize] Human Verification Required. No further attempts this run.")
    else:
        return False
    return True


# Hide typed values without reading or changing them. Refuse a screenshot
# that crossed an origin/route or whose redaction could not be confirmed.
_MASK_INPUTS = """
return {url: location.href, masked: [...document.querySelectorAll('input, textarea, [contenteditable]')].map(el => {
    const previous = el.style.getPropertyValue('visibility');
    const priority = el.style.getPropertyPriority('visibility');
    el.style.setProperty('visibility','hidden','important');
    return [el, previous, priority];
})};
"""
_RESTORE_INPUTS = """
for (const [el, value, priority] of arguments[0]) {
    if (value) el.style.setProperty('visibility', value, priority);
    else el.style.removeProperty('visibility');
}
"""


async def _send_unverified(driver, channel):
    status = "Funrize Daily Bonus Unverified."
    attachment = None
    if _on_site(driver):
        try:
            url = driver.current_url
            if not observe_site_access(driver) and _surface(driver, "popup").get("state") != "protected":
                redacted = driver.execute_script(_MASK_INPUTS)
                if (isinstance(redacted, dict) and redacted.get("url") == url and
                        isinstance(redacted.get("masked"), list)):
                    try:
                        png = driver.get_screenshot_as_png()
                        if (driver.current_url == url and _on_site(driver) and isinstance(png, bytes)
                                and png.startswith(b"\x89PNG\r\n\x1a\n") and not observe_site_access(driver)):
                            attachment = discord.File(io.BytesIO(png), filename="funrize_unverified.png")
                    finally:
                        try:
                            driver.execute_script(_RESTORE_INPUTS, redacted["masked"])
                        except (TypeError, WebDriverException):
                            pass
        except (AttributeError, TypeError, ValueError, OSError, WebDriverException) as error:
            print(f"[Funrize] Unverified screenshot unavailable: {type(error).__name__}.")
    if attachment is None:
        await channel.send(status)
        return
    try:
        await channel.send(status, file=attachment)
    finally:
        attachment.close()


async def _fall_back_to_login(ctx, driver, channel, allow_login):
    if await _report_access_stop(driver, channel):
        return
    if allow_login:
        await funrize_casino(ctx, driver, channel)
    else:
        await _send_unverified(driver, channel)


# ───────────────────────────────────────────────────────────
# Flow: Login Reward card → Collect → verification → countdown
# ───────────────────────────────────────────────────────────
async def funrize_flow(ctx, driver, channel, *, _allow_login=True):
    try:
        await _daily_flow(ctx, driver, channel, _allow_login=_allow_login)
    except WebDriverException as error:
        print(f"[Funrize] Daily reward view interrupted: {type(error).__name__}.")
        if not await _report_access_stop(driver, channel):
            await _send_unverified(driver, channel)


def _reward_route(driver):
    if not _on_site(driver):
        return "off-site"
    return urlsplit(driver.current_url).path.lower().removeprefix("/en/").strip("/") or "lobby"


async def _daily_flow(ctx, driver, channel, *, _allow_login=True):
    """Use bounded observation and native clicks on the scoped daily reward only."""
    if await _report_access_stop(driver, channel, before_navigation=True):
        return
    current = _surface(driver, "claim")
    route = _reward_route(driver)
    if route != "off-site" and current.get("state") == "protected":
        await _send_unverified(driver, channel)
        return
    if route != "promotions" and current.get("state") not in {"collect", "claimed", "pending", "ambiguous"}:
        # A homepage welcome offer can conceal the existing daily modal.
        if route in {"lobby", "games", "casino"} and _surface(driver, "popup").get("state") == "promotion":
            if not await _after_popup_check(driver, channel):
                return
            current = _surface(driver, "claim")
        if current.get("state") in {"overlay", "protected"}:
            await _send_unverified(driver, channel)
            return
        if current.get("state") not in {"collect", "claimed", "pending", "ambiguous"}:
            driver.get(STORE_URL)
    prior = None
    opened = promoted = False
    scrolls = 0
    last = None
    seen = None
    for _ in range(34):
        if await _report_access_stop(driver, channel):
            return
        route = _reward_route(driver)
        popup = _surface(driver, "popup").get("state")
        if popup == "login":
            await _fall_back_to_login(ctx, driver, channel, _allow_login)
            return
        if popup == "protected":
            await _send_unverified(driver, channel)
            return
        if popup == "promotion" and not promoted:
            promoted = True
            if not await _after_popup_check(driver, channel, report_timer=True):
                return
            continue
        if popup != "promotion":
            promoted = False
        view = _surface(driver, "claim")
        state = view.get("state")
        receipts = set(view.get("receipts", ()))
        if state in {"protected", "login"}:
            await _send_unverified(driver, channel)
            return
        if opened and seen is not None and receipts - seen:
            await _confirmed_collect(driver, channel)
            return
        if state == "claimed":
            checkpoint_wallet("funrize", driver)
            await channel.send("Funrize Daily Bonus Unavailable.")
            await _report_countdown(driver, channel, tries=8, include_expiry=False)
            return
        if state == "collect" and (button := view.get("element")) is not None:
            checkpoint_wallet("funrize", driver)
            print("[Funrize] Clicking the verified Daily Reward Collect control.")
            if await _report_access_stop(driver, channel):
                return
            try:
                button.click()
            except WebDriverException as error:
                # A click may already have dispatched: never click a second time.
                print(f"[Funrize] Collect click outcome uncertain ({type(error).__name__}).")
            await _observe_collect_result(driver, channel, receipts)
            return
        entry = {}
        if route == "promotions" and popup not in {"daily", "overlay", "promotion"}:
            if (timer := read_funrize_page_countdown(driver)):
                prior = timer, time.monotonic()
            if not opened:
                entry = _surface(driver, "open")
        entry_state = entry.get("state")
        observation = (route if route in {"lobby", "games", "casino", "promotions"} else "other",
                       popup, state, entry_state, view.get("candidates", 0))
        if observation != last:
            print("[Funrize] Route=%s overlay=%s reward=%s card=%s Collect candidates=%s." % observation)
            last = observation
        if entry_state == "locked" and prior:
            checkpoint_wallet("funrize", driver)
            await channel.send("Funrize Daily Bonus Unavailable.")
            await _report_countdown(driver, channel, tries=3, prior=prior, include_expiry=False)
            return
        if entry_state == "scroll" and scrolls < 3 and (button := entry.get("element")) is not None:
            scrolls += 1
            try:
                driver.execute_script("arguments[0].scrollIntoView({block:'center',inline:'nearest'});", button)
            except WebDriverException:
                pass
        elif entry_state == "open" and (button := entry.get("element")) is not None:
            if await _report_access_stop(driver, channel):
                return
            seen = receipts
            try:
                button.click()
                opened = True
                print("[Funrize] Opened the Login Reward card from Promotions.")
                checkpoint_wallet("funrize", driver)
            except (ElementClickInterceptedException, StaleElementReferenceException):
                # These Selenium exceptions occur before dispatch. Re-observe the page.
                pass
            except WebDriverException:
                opened = True  # Dispatch is uncertain; do not repeat.
        await asyncio.sleep(0.35)

    checkpoint_wallet("funrize", driver)
    await _send_unverified(driver, channel)
    await _report_countdown(driver, channel, tries=4, prior=prior)


async def _confirmed_collect(driver, channel):
    checkpoint_wallet("funrize", driver)
    print("[Funrize] Confirmed today's claim.")
    await channel.send("Funrize Daily Bonus Claimed!")
    record_claim_countdown("funrize", None, kind="expiry")
    try:
        await send_screenshot(channel, driver)
    except (OSError, WebDriverException, discord.HTTPException):
        print("[Funrize] Claim screenshot unavailable.")
    await _report_countdown(driver, channel, tries=8, page_first=True, include_expiry=False)


async def _observe_collect_result(driver, channel, seen):
    """Claim proof is a new Daily receipt or Today's own transition to Claimed."""
    for _ in range(23):
        if await _report_access_stop(driver, channel):
            return
        view = _surface(driver, "claim")
        if view.get("state") in {"protected", "login"}:
            break
        if view.get("state") == "claimed" or set(view.get("receipts", ())) - seen:
            await _confirmed_collect(driver, channel)
            return
        if view.get("state") == "overlay" and _surface(driver, "popup").get("state") == "promotion":
            await _settle_promotions(driver)
        await asyncio.sleep(0.4)
    # A closed modal, old streak tile, or a running countdown is not a receipt.
    await _send_unverified(driver, channel)
    await _report_countdown(driver, channel, tries=8, page_first=True)

# ───────────────────────────────────────────────────────────
# Login then retry flow
# ───────────────────────────────────────────────────────────
async def funrize_casino(ctx, driver, channel):
    credentials = read_login("FUNRIZE")
    if not credentials:
        await channel.send("Funrize credentials not found in environment variables.")
        return

    username, password = credentials.split(":", 1)

    if await _report_access_stop(driver, channel, before_navigation=True):
        return
    driver.get(SITE_URL)
    await asyncio.sleep(2)
    if await _report_access_stop(driver, channel):
        return

    try:
        # Open login modal
        login_btn = wait_clickable(driver, By.CLASS_NAME, "login-btn", timeout=10)
        if await _report_access_stop(driver, channel):
            return
        safe_click(driver, login_btn)
        await asyncio.sleep(0.6)
        if await _report_access_stop(driver, channel):
            return

        email = wait_present(
            driver, By.XPATH,
            "/html/body/div[1]/div/div[1]/div/div/div/div[1]/div/div[2]/form/label[1]/div[2]/input", 10
        )
        if await _report_access_stop(driver, channel):
            return
        email.clear()
        email.send_keys(username)
        await asyncio.sleep(0.2)

        pw = wait_present(
            driver, By.XPATH,
            "/html/body/div[1]/div/div[1]/div/div/div/div[1]/div/div[2]/form/label[2]/div[2]/input", 10
        )
        if await _report_access_stop(driver, channel):
            return
        pw.clear()
        pw.send_keys(password, Keys.ENTER)

        await asyncio.sleep(2.5)
        # After login, go straight back to the modal-first flow
        if await _report_access_stop(driver, channel):
            return
        await funrize_flow(ctx, driver, channel, _allow_login=False)

    except TimeoutException:
        if await _report_access_stop(driver, channel):
            return
        await channel.send("[Funrize] login timed out, will retry later.")
        await send_screenshot(channel, driver, "funrize_login_error.png")

# ───────────────────────────────────────────────────────────
# Standalone countdown reader (kept for parity with your other modules)
# ───────────────────────────────────────────────────────────
async def check_funrize_countdown(ctx, driver, channel):
    if await _report_access_stop(driver, channel, before_navigation=True):
        return
    driver.get(STORE_URL)
    await asyncio.sleep(2)
    if await _report_access_stop(driver, channel):
        return
    if not await _after_popup_check(driver, channel, report_timer=True):
        return
    if await _report_countdown(driver, channel, tries=8, page_first=True):
        return
    await channel.send("Funrize: No countdown found.")
    await send_screenshot(channel, driver)
