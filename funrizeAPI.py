# Drake Hooks + WaterTrooper
# Casino Claim 2
# Funrize API (always open modal; try Collect first; then report countdown; no false “claimed”)

from balance_gatherer import checkpoint_wallet, record_claim_countdown
import os
import io
import asyncio
import time
import discord
from urllib.parse import urlsplit
from dotenv import load_dotenv
from casino_credentials import read_login
from typing import Optional, Iterable

from site_access import ACCESS_DENIED, HUMAN_VERIFICATION, observe_site_access
from funrize_surfaces import FUNRIZE_SURFACE, pick_funrize_timer

from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, ElementClickInterceptedException, WebDriverException

# ───────────────────────────────────────────────────────────
# Config & Constants
# ───────────────────────────────────────────────────────────
load_dotenv()

SITE_URL  = "https://funrize.com"
STORE_URL = "https://funrize.com/promotions"

# Card on the promotions page that opens the daily reward modal
CLAIM_CARD_CLASS = "daily-login-prize"

# Known Collect buttons inside modal (several overlay indices for safety)
COLLECT_XPATHS = [
    "/html/body/div[3]/div/div/div[2]/div[2]/button",
    "/html/body/div[4]/div/div/div[2]/div[2]/button",
    "/html/body/div[5]/div/div/div[2]/div[2]/button",
    "/html/body/div[6]/div/div/div[2]/div[2]/button",
    # Generic fallbacks by text (case-insensitive)
    "//div[contains(@class,'modal') or contains(@class,'Dialog') or contains(@class,'dialog')]//button[contains(translate(., 'collect', 'COLLECT'),'COLLECT')]",
    "//button[contains(translate(., 'collect', 'COLLECT'),'COLLECT')]",
]

# Modal roots (for invisibility wait after Collect)
MODAL_ROOT_XPATHS = [
    "/html/body/div[3]/div",
    "/html/body/div[4]/div",
    "/html/body/div[5]/div",
    "/html/body/div[6]/div",
]

# ───────────────────────────────────────────────────────────
# Helpers
# ───────────────────────────────────────────────────────────
def wait_clickable(driver, by, sel, timeout=10):
    return WebDriverWait(driver, timeout).until(EC.element_to_be_clickable((by, sel)))

def wait_present(driver, by, sel, timeout=10):
    return WebDriverWait(driver, timeout).until(EC.presence_of_element_located((by, sel)))

def is_present(driver, by, sel, timeout=0.5) -> bool:
    try:
        WebDriverWait(driver, timeout).until(EC.presence_of_element_located((by, sel)))
        return True
    except TimeoutException:
        return False

def wait_invisible_any(driver, xpaths: Iterable[str], timeout=6) -> bool:
    """True if any of the given nodes becomes invisible (modal closed)."""
    for xp in xpaths:
        try:
            if WebDriverWait(driver, timeout).until(EC.invisibility_of_element_located((By.XPATH, xp))):
                return True
        except TimeoutException:
            continue
    return False

def safe_click(driver, el):
    try:
        driver.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
    except Exception:
        pass
    try:
        el.click()
    except ElementClickInterceptedException:
        driver.execute_script("arguments[0].click();", el)

def try_click_any(driver, selectors: Iterable[tuple], timeout_each=4) -> bool:
    for by, sel in selectors:
        try:
            el = wait_clickable(driver, by, sel, timeout_each)
            if (
                observe_site_access(driver) in {ACCESS_DENIED, HUMAN_VERIFICATION}
                or _surface(driver, "popup").get("state") in {"protected", "login", "overlay", "promotion"}
            ):
                return False
            label = " ".join((el.get_attribute("aria-label") or el.text or "").lower().split())
            if label not in {"collect", "collect now", "collect reward", "collect daily reward"}:
                continue
            # Preserve the legacy selectors, but never force a click through a
            # newly mounted overlay or retry a possibly dispatched claim.
            try:
                el.click()
                return True
            except WebDriverException:
                return False
        except (TimeoutException, WebDriverException):
            continue
    return False

def try_click_any_xpath(driver, xpaths: Iterable[str], timeout_each=4) -> bool:
    return try_click_any(driver, [(By.XPATH, xp) for xp in xpaths], timeout_each)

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


async def _send_countdown(channel, timer):
    # Do not depend on the configured Discord channel echo to fill the dashboard.
    record_claim_countdown("funrize", timer)
    print("[Funrize] Observed the daily reward countdown.")
    await channel.send(f"Next Funrize Bonus Available in: {timer}")


async def _report_countdown(driver, channel, *, tries=1, prior=None, page_first=False):
    """Report a scoped daily timer only after the claim attempt has been handled."""
    readers = (read_funrize_page_countdown, read_funrize_modal_countdown) if page_first else (
        read_funrize_modal_countdown, read_funrize_page_countdown)
    timer = None
    for i in range(tries):
        if i:
            await asyncio.sleep(0.3)
        if _surface(driver, "popup").get("state") in {"protected", "login"}:
            return False
        timer = next((value for read in readers if (value := read(driver))), None)
        if timer:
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
    if not timer:
        return False
    await _send_countdown(channel, timer)
    return True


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
    except (ValueError, AttributeError, WebDriverException):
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
# Flow: ALWAYS open modal → try Collect → else report countdown
# ───────────────────────────────────────────────────────────
async def funrize_flow(ctx, driver, channel, *, _allow_login=True):
    try:
        await _daily_flow(ctx, driver, channel, _allow_login=_allow_login)
    except WebDriverException as error:
        print(f"[Funrize] Daily reward view interrupted: {type(error).__name__}.")
        if not await _report_access_stop(driver, channel):
            await _send_unverified(driver, channel)


async def _daily_flow(ctx, driver, channel, *, _allow_login=True):
    """
    Behavior tweak: Funrize shows a countdown even when claimable,
    so we *do not* early-return on countdown. We *always* open the
    daily reward modal and attempt to click a Collect button first.
    Only if no Collect is clickable do we report the countdown.
    """
    if await _report_access_stop(driver, channel, before_navigation=True):
        return
    driver.get(STORE_URL)
    await asyncio.sleep(2)
    if await _report_access_stop(driver, channel):
        return

    if _surface(driver, "popup").get("state") == "login":
        await _fall_back_to_login(ctx, driver, channel, _allow_login)
        return
    if not await _after_popup_check(driver, channel, report_timer=True):
        return

    page_cd = read_funrize_page_countdown(driver)
    prior = (page_cd, time.monotonic()) if page_cd else None
    # 1) Open the verified daily card, even if it already shows a timer.
    opened = False
    try:
        card = _surface(driver, "open").get("element")
        if card is None:
            card = wait_clickable(driver, By.CLASS_NAME, CLAIM_CARD_CLASS, timeout=10)
        if await _report_access_stop(driver, channel):
            return
        # Record session context only. Scan after the final Discord result.
        checkpoint_wallet("funrize", driver)
        if not await _after_popup_check(driver, channel, report_timer=True):
            return
        safe_click(driver, card)
        opened = True
        await asyncio.sleep(1.0)
    except TimeoutException:
        # A missing click target does not erase a positively identified daily timer.
        if await _report_access_stop(driver, channel) or await _report_countdown(driver, channel, tries=4, prior=prior):
            return
        await _fall_back_to_login(ctx, driver, channel, _allow_login)
        return

    # 2) Try to click a Collect button in the modal first (primary goal)
    if opened:
        if await _report_access_stop(driver, channel) or not await _after_popup_check(driver, channel, report_timer=True):
            return
        clicked = try_click_any_xpath(driver, COLLECT_XPATHS, timeout_each=5)
        if clicked:
            # Confirm: modal closes or at least not showing timer anymore
            closed = wait_invisible_any(driver, MODAL_ROOT_XPATHS, timeout=6)
            if not closed:
                # If modal didn't close, give it a moment and proceed
                await asyncio.sleep(0.7)

            if await _report_access_stop(driver, channel) or not await _after_popup_check(driver, channel, report_timer=True):
                return

            # Light sanity check: if modal countdown is *still* visible, assume not claimable
            modal_cd = read_funrize_modal_countdown(driver)
            if modal_cd:
                await _send_countdown(channel, modal_cd)
                return

            # Otherwise, treat as claimed
            await channel.send("Funrize Daily Bonus Claimed!")
            await send_screenshot(channel, driver)
            # The card timer can still be useful after a successful collect.
            await _report_countdown(driver, channel, tries=8, page_first=True)
            return

    # 3) No Collect found/clickable → report the most specific countdown we can see
    if await _report_access_stop(driver, channel):
        return
    if await _report_countdown(driver, channel, tries=8, prior=prior):
        return

    # 4) Try the login fallback at most once per run.
    await _fall_back_to_login(ctx, driver, channel, _allow_login)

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
