# Drake Hooks + WaterTrooper
# Casino Claim 2
# Funrize API (observe the daily card and modal; verify any claim before reporting).

from balance_gatherer import checkpoint_wallet, emit_casino_event, record_claim_countdown
import io
import asyncio
from contextvars import ContextVar
from pathlib import Path
from tempfile import TemporaryDirectory
from PIL import Image, ImageDraw, ImageFont
from uuid import uuid4
import time
import discord
from urllib.parse import urlsplit
from dotenv import load_dotenv
from casino_credentials import read_login
from typing import Optional
import re

from site_access import ACCESS_DENIED, HUMAN_VERIFICATION, observe_site_access
from funrize_surfaces import FUNRIZE_SURFACE, pick_funrize_timer, pick_funrize_vanish_timer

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


def _observe_vanish(driver, modes=("page", "modal")):
    for mode in modes:
        if timer := pick_funrize_vanish_timer(_surface(driver, mode).get("timers")):
            return timer, time.monotonic()
    return None


def _remaining(observation):
    if observation:
        value, observed_at = observation
        remaining = _timer_seconds(value) - int(max(0, time.monotonic() - observed_at))
        if remaining > 0:
            hours, rest = divmod(remaining, 3600)
            minutes, seconds = divmod(rest, 60)
            return f"{hours:02d}:{minutes:02d}:{seconds:02d}"
    return None


async def _send_countdown(channel, timer):
    # Recording is independent of Discord delivery.
    record_claim_countdown("funrize", timer)
    print("[Funrize] Observed the daily reward countdown.")
    await channel.send(f"Next Funrize Bonus Available in: {timer}")


async def _report_countdown(driver, channel, *, tries=1, prior=None, page_first=False, vanish=None):
    """Prefer explicit Next in; fall back to the verified daily Vanish in rollover."""
    modes = ("page", "modal") if page_first else ("modal", "page")
    readers = {"modal": read_funrize_modal_countdown, "page": read_funrize_page_countdown}
    timer = None
    for i in range(tries):
        if i:
            await asyncio.sleep(0.3)
        if _surface(driver, "popup").get("state") in {"protected", "login"}:
            return False
        timer = next((value for mode in modes if (value := readers[mode](driver))), None)
        if timer:
            break
        vanish = _observe_vanish(driver, modes) or vanish
    if timer := timer or _remaining(prior) or _remaining(vanish):
        await _send_countdown(channel, timer)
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
    if image := _capture_status_png(driver):
        with io.BytesIO(image) as payload:
            attachment = discord.File(payload, filename=name)
            try:
                await channel.send(file=attachment)
            finally:
                attachment.close()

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


# ───────────────────────────────────────────────────────────
# Unverified screenshot evidence
# ───────────────────────────────────────────────────────────
_PNG = b"\x89PNG\r\n\x1a\n"
_EVIDENCE = ContextVar("funrize_screenshot_evidence", default=None)
_FIELDS = """
const selector = 'input,textarea,select,[contenteditable],[role="textbox"],iframe,frame,object,embed';
const fields = root => [
    ...root.querySelectorAll(selector),
    ...[...root.querySelectorAll('*')].flatMap(el => el.shadowRoot ? fields(el.shadowRoot) : []),
];
"""
_MASK_INPUTS = _FIELDS + """
const token = arguments[0], root = document.documentElement;
if (!root) return false;
const props = {transition:'none', opacity:'0', visibility:'hidden'};
const entries = fields(document).map(el => [el,Object.entries(props).map(([prop, mask]) =>
    [prop,mask,el.style.getPropertyValue(prop),el.style.getPropertyPriority(prop)])]);
window[token] = { root, entries };
for (const [el, styles] of entries)
    for (const [prop, mask] of styles) el.style.setProperty(prop,mask,'important');
return true;
"""
_MASK_ACTIVE = _FIELDS + """
const mask = window[arguments[0]];
return !!mask && mask.root === document.documentElement &&
    fields(document).every(el => {
        const style = getComputedStyle(el);
        return style.opacity === '0' && style.visibility === 'hidden';
    });
"""
_RESTORE_INPUTS = """
const token = arguments[0], mask = window[token];
if (!mask) return;
try {
    for (const [el, styles] of mask.entries) {
        for (const [prop, masked, value, priority] of styles) {
            if (el.style.getPropertyValue(prop) !== masked ||
                el.style.getPropertyPriority(prop) !== 'important') continue;
            if (value) el.style.setProperty(prop,value,priority);
            else el.style.removeProperty(prop);
        }
    }
} finally { delete window[token]; }
"""


_REWARD_ROUTES = {"lobby", "games", "casino", "promotions", "rewards", "reward", "bonuses", "bonus", "daily-rewards"}
_LOGIN_ROUTES = {"login", "log-in", "sign-in"}
_CAPTURE_NOTES = {
    "page": "Not on a known Funrize reward or sign-in page.",
    "protected": "The page was protected or could not be safely classified.",
    "redaction": "Redaction could not be verified.",
    "changed": "The page or redaction changed during capture.",
    "browser": "The browser did not return a usable screenshot.",
}
_REWARD_STATES = {"idle", "clear", "daily", "promotion", "overlay", "login", "protected",
                  "pending", "claimed", "collect", "collect-scroll", "ambiguous", "open",
                  "locked", "occluded", "scroll"}


def _safe_screenshot_page(driver):
    if _reward_route(driver) not in _REWARD_ROUTES | _LOGIN_ROUTES:
        return "page"
    if observe_site_access(driver) or _surface(driver, "evidence").get("state") != "safe":
        return "protected"
    return None


def _capture_issue(driver, reason):
    evidence = _EVIDENCE.get()
    if evidence is not None and evidence["driver"] is driver:
        evidence["capture_issue"] = reason
    print("[Funrize] No browser screenshot: " + _CAPTURE_NOTES[reason])


def _diagnostic_png(driver):
    evidence = _EVIDENCE.get()
    data = evidence if evidence is not None and evidence["driver"] is driver else {}
    route, popup, reward, card, count = data.get("state", ("other", "-", "-", "-", 0))
    note = _CAPTURE_NOTES.get(data.get("capture_issue"), _CAPTURE_NOTES["browser"])
    image = Image.new("RGB", (940, 330), "#172129")
    draw = ImageDraw.Draw(image)
    def line(x, y, caption, size, color):
        try:
            font = ImageFont.load_default(size=size)
        except TypeError:
            font = ImageFont.load_default()
        draw.text((x, y), caption, fill=color, font=font)
    draw.rounded_rectangle((25, 25, 915, 305), radius=16, fill="#213139", outline="#496454", width=2)
    line(55, 51, "FUNRIZE   /   RUN DIAGNOSTIC", 20, "#9fd9b6")
    line(55, 91, "Daily bonus unverified", 36, "#ffffff")
    line(55, 150, "Not a browser screenshot. No page contents or account data included.", 19, "#c4d1d6")
    line(55, 190, note, 21, "#ffffff")
    line(55, 241, f"Route: {route}   Overlay: {popup}   Reward: {reward}   Card: {card}   Collect controls: {count}",
         17, "#c4d1d6")
    with io.BytesIO() as payload:
        image.save(payload, "PNG")
        return payload.getvalue()


def _record_view(driver, route, popup, state, entry, count):
    trace = (route if route in _REWARD_ROUTES | _LOGIN_ROUTES else "other",
             *(value if isinstance(value, str) and value in _REWARD_STATES else "-"
               for value in (popup, state, entry)),
             count if type(count) is int and 0 <= count <= 100 else 0)
    evidence = _EVIDENCE.get()
    if evidence is not None and evidence["driver"] is driver:
        evidence["state"] = trace
    return trace


def _png_ok(image):
    return isinstance(image, bytes) and len(image) > len(_PNG) and image.startswith(_PNG)


def _capture_status_png(driver):
    mask = None
    try:
        if issue := _safe_screenshot_page(driver):
            _capture_issue(driver, issue)
            return None
        mask = "_ccFunrizeShot" + uuid4().hex
        url = driver.current_url

        def still_safe():
            return (driver.current_url == url and _safe_screenshot_page(driver) is None and
                    driver.execute_script(_MASK_ACTIVE, mask) is True)

        if driver.execute_script(_MASK_INPUTS, mask) is not True or not still_safe():
            _capture_issue(driver, "redaction")
            return None
        try:
            image = driver.get_screenshot_as_png()
        except (AttributeError, TypeError, ValueError, WebDriverException, OSError):
            image = None
        if not _png_ok(image):
            if not still_safe():
                _capture_issue(driver, "changed")
                return None
            with TemporaryDirectory(prefix="funrize-shot-") as directory:
                path = Path(directory) / "status.png"
                if not driver.save_screenshot(str(path)):
                    _capture_issue(driver, "browser")
                    return None
                image = path.read_bytes()
        if _png_ok(image) and still_safe():
            return image
        _capture_issue(driver, "changed" if _png_ok(image) else "browser")
    except (AttributeError, TypeError, ValueError, OSError, WebDriverException) as error:
        _capture_issue(driver, "browser")
        print(f"[Funrize] Screenshot capture failed: {type(error).__name__}.")
    finally:
        if mask is not None:
            try:
                driver.execute_script(_RESTORE_INPUTS, mask)
            except (AttributeError, TypeError, WebDriverException):
                pass
    return None


def _remember_screenshot(driver):
    evidence = _EVIDENCE.get()
    if evidence is not None and evidence["driver"] is driver:
        if image := _capture_status_png(driver):
            evidence["image"] = image
            return True
    return False


async def _send_unverified(driver, channel):
    status = "Funrize Daily Bonus Unverified."
    image = _capture_status_png(driver)
    earlier = False
    if image is None:
        evidence = _EVIDENCE.get()
        if evidence is not None and evidence["driver"] is driver:
            image = evidence["image"]
            earlier = bool(image)
    if not image:
        image = _diagnostic_png(driver)
        caption = status + "\nNo safe browser screenshot. Attached: run diagnostic (not a screenshot)."
        name = "funrize_run_diagnostic.png"
    else:
        caption = status + "\nScreenshot: earlier Funrize screen from this run." if earlier else status
        name = "funrize_unverified_earlier.png" if earlier else "funrize_unverified.png"
    with io.BytesIO(image) as payload:
        attachment = discord.File(payload, filename=name)
        try:
            await channel.send(caption, file=attachment)
        except discord.HTTPException as error:
            if not 400 <= error.status < 500:
                raise  # A server-side failure is not proof Discord did not deliver it.
            print(f"[Funrize] Discord rejected screenshot attachment: HTTP {error.status}.")
            detail = ("Check the bot's Attach Files permission." if error.status == 403
                      else f"Discord rejected the attachment (HTTP {error.status}).")
            await channel.send(status + "\nScreenshot unavailable: " + detail)
        finally:
            attachment.close()


async def _fall_back_to_login(ctx, driver, channel, allow_login):
    if await _report_access_stop(driver, channel):
        return
    if allow_login:
        _remember_screenshot(driver)
        await funrize_casino(ctx, driver, channel)
    else:
        await _send_unverified(driver, channel)


# ───────────────────────────────────────────────────────────
# Flow: Login Reward card → Collect → verification → countdown
# ───────────────────────────────────────────────────────────
async def funrize_flow(ctx, driver, channel, *, _allow_login=True):
    if (evidence := _EVIDENCE.get()) is not None and evidence["driver"] is driver:
        await _run_with_evidence(ctx, driver, channel, _allow_login)
        return
    token = _EVIDENCE.set({"driver": driver, "image": None})
    try:
        await _run_with_evidence(ctx, driver, channel, _allow_login)
    finally:
        _EVIDENCE.reset(token)


async def _run_with_evidence(ctx, driver, channel, allow_login):
    try:
        await _daily_flow(ctx, driver, channel, _allow_login=allow_login)
    except WebDriverException as error:
        print(f"[Funrize] Daily reward view interrupted: {type(error).__name__}.")
        if not await _report_access_stop(driver, channel):
            await _send_unverified(driver, channel)


def _reward_route(driver):
    if not _on_site(driver):
        return "off-site"
    path = urlsplit(driver.current_url).path.lower()
    return re.sub(r"^/en(?:-[a-z]{2})?(?=/|$)", "", path).strip("/") or "lobby"


def _receipt_signatures(view):
    return {" ".join(text.casefold().split()).rstrip(".!") for text in view.get("receipts", ())
            if isinstance(text, str)}


def _timer_seconds(timer):
    hours, minutes, seconds = map(int, timer.split(":"))
    return hours * 3600 + minutes * 60 + seconds


def _open_reward_deadline(driver):
    if _reward_route(driver) != "promotions":
        return None
    view = _surface(driver, "page")
    timer = pick_funrize_timer(view.get("timers"), kind="expiry")
    if view.get("card") == "open" and timer:
        seconds = _timer_seconds(timer)
        if seconds >= 120:
            return time.monotonic() + seconds
    return None


def _locked_reward_deadline(driver):
    view = _surface(driver, "page")
    timers = view.get("timers")
    if view.get("card") != "locked" or pick_funrize_timer(timers, kind="expiry"):
        return None
    timer = pick_funrize_timer(timers)
    return time.monotonic() + _timer_seconds(timer) if timer else None


async def _daily_flow(ctx, driver, channel, *, _allow_login=True):
    """Use bounded observation and native clicks on the scoped daily reward only."""
    if await _report_access_stop(driver, channel, before_navigation=True):
        return
    current = _surface(driver, "claim")
    route = _reward_route(driver)
    _record_view(driver, route, None, current.get("state"), None, current.get("candidates"))
    sampled = route in _REWARD_ROUTES | _LOGIN_ROUTES and _remember_screenshot(driver)
    if route != "off-site" and current.get("state") == "protected":
        await _send_unverified(driver, channel)
        return
    if route != "promotions" and current.get("state") not in {"collect", "collect-scroll", "claimed", "pending", "ambiguous"}:
        # A homepage welcome offer can conceal the existing daily modal.
        if route in {"lobby", "games", "casino"} and _surface(driver, "popup").get("state") == "promotion":
            if not await _after_popup_check(driver, channel):
                return
            current = _surface(driver, "claim")
        if current.get("state") in {"overlay", "protected"}:
            await _send_unverified(driver, channel)
            return
        if current.get("state") not in {"collect", "collect-scroll", "claimed", "pending", "ambiguous"}:
            driver.get(STORE_URL)
    prior = vanish = last_lock = None
    opened = promoted = False
    scrolls = collect_scrolls = intercepted_collects = 0
    pre_open_deadline = None
    sample_attempts = 0
    last = None
    seen = None
    for _ in range(34):
        if await _report_access_stop(driver, channel):
            return
        route = _reward_route(driver)
        popup = _surface(driver, "popup").get("state")
        if not sampled and sample_attempts < 3 and popup != "protected":
            sample_attempts += 1
            sampled = _remember_screenshot(driver)
        _record_view(driver, route, popup, None, None, 0)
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
        receipts = _receipt_signatures(view)
        if state in {"protected", "login"}:
            await _send_unverified(driver, channel)
            return
        if route == "promotions" and popup in {"clear", "daily", "overlay", "promotion"}:
            if not opened or vanish is None:
                vanish = _observe_vanish(driver, ("page",)) or vanish
        if opened and seen is not None and receipts - seen:
            await _confirmed_collect(driver, channel, vanish=vanish)
            return
        if (opened and pre_open_deadline and time.monotonic() + 60 < pre_open_deadline and
                route == "promotions" and popup == "clear" and state in {"claimed", "idle"}):
            # Some layouts complete the claim from the card itself, with no modal.
            lock = _locked_reward_deadline(driver)
            if lock is not None and last_lock is not None and abs(lock - last_lock) <= 4:
                await _confirmed_transition(driver, channel, vanish=vanish)
                return
            last_lock = lock
            if lock is not None:
                await asyncio.sleep(0.35)
                continue
        else:
            last_lock = None
        if state == "claimed":
            checkpoint_wallet("funrize", driver)
            await channel.send("Funrize Daily Bonus Unavailable.")
            await _report_countdown(driver, channel, tries=8, vanish=vanish)
            return
        if state == "collect-scroll" and collect_scrolls < 3 and (button := view.get("element")) is not None:
            collect_scrolls += 1
            try:
                driver.execute_script("arguments[0].scrollIntoView({block:'center',inline:'nearest'});", button)
            except WebDriverException:
                pass
            await asyncio.sleep(0.35)
            continue
        if state == "collect" and (button := view.get("element")) is not None:
            checkpoint_wallet("funrize", driver)
            print("[Funrize] Clicking the verified Daily Reward Collect control.")
            _remember_screenshot(driver)
            deadline = pre_open_deadline or _open_reward_deadline(driver)
            vanish = _observe_vanish(driver) or vanish
            if await _report_access_stop(driver, channel):
                return
            try:
                button.click()
            except (ElementClickInterceptedException, StaleElementReferenceException):
                intercepted_collects += 1
                if intercepted_collects < 3:
                    # Native click never dispatched, so it is safe to re-observe.
                    await asyncio.sleep(0.35)
                    continue
                print("[Funrize] Collect was blocked before it could dispatch.")
                break
            except WebDriverException as error:
                # A click may already have dispatched: only observe from here.
                print(f"[Funrize] Collect click outcome uncertain ({type(error).__name__}).")
            await _observe_collect_result(driver, channel, receipts, pre_open_deadline=deadline, vanish=vanish)
            return
        entry = {}
        if route == "promotions" and popup not in {"daily", "overlay", "promotion"}:
            if (timer := read_funrize_page_countdown(driver)):
                prior = timer, time.monotonic()
            if not opened:
                entry = _surface(driver, "open")
        entry_state = entry.get("state")
        observation = _record_view(driver, route, popup, state, entry_state, view.get("candidates", 0))
        if observation != last:
            print("[Funrize] Route=%s overlay=%s reward=%s card=%s Collect candidates=%s." % observation)
            last = observation
        if entry_state == "locked" and prior:
            checkpoint_wallet("funrize", driver)
            await channel.send("Funrize Daily Bonus Unavailable.")
            await _report_countdown(driver, channel, tries=3, prior=prior, vanish=vanish)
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
            pre_open_deadline = _open_reward_deadline(driver)
            try:
                button.click()
                opened = True
                print("[Funrize] Opened the Login Reward card from Promotions.")
                _remember_screenshot(driver)
                checkpoint_wallet("funrize", driver)
            except (ElementClickInterceptedException, StaleElementReferenceException):
                # These Selenium exceptions occur before dispatch. Re-observe the page.
                pass
            except WebDriverException:
                opened = True  # Dispatch is uncertain; do not repeat.
        await asyncio.sleep(0.35)

    checkpoint_wallet("funrize", driver)
    emit_casino_event("fun_reward_control_missing", "funrize")
    await _send_unverified(driver, channel)
    await _report_countdown(driver, channel, tries=4, prior=prior, vanish=vanish)


async def _confirmed_collect(driver, channel, *, vanish=None):
    checkpoint_wallet("funrize", driver)
    print("[Funrize] Confirmed today's claim.")
    await channel.send("Funrize Daily Bonus Claimed!")
    try:
        await send_screenshot(channel, driver)
    except (OSError, WebDriverException, discord.HTTPException):
        print("[Funrize] Claim screenshot unavailable.")
    await _report_countdown(driver, channel, tries=8, page_first=True, vanish=vanish)


async def _confirmed_transition(driver, channel, *, vanish=None):
    emit_casino_event("fun_reward_transition", "funrize")
    print("[Funrize] The daily card moved from claimable to a confirmed next unlock.")
    await _confirmed_collect(driver, channel, vanish=vanish)


async def _observe_collect_result(driver, channel, seen, *, pre_open_deadline=None, vanish=None):
    """Verify a new receipt, today's tile, or a stable open-to-locked transition."""
    last_lock = None
    checked_promotions = False
    for attempt in range(28):
        if await _report_access_stop(driver, channel):
            return
        view = _surface(driver, "claim")
        state = view.get("state")
        _record_view(driver, _reward_route(driver), None, state, None, view.get("candidates"))
        if state in {"protected", "login"}:
            break
        if state == "claimed" or _receipt_signatures(view) - seen:
            emit_casino_event("fun_reward_receipt", "funrize")
            await _confirmed_collect(driver, channel, vanish=vanish)
            return
        popup = _surface(driver, "popup").get("state") if state == "overlay" or pre_open_deadline else None
        if popup == "promotion":
            last_lock = None
            await _settle_promotions(driver)
        elif (pre_open_deadline and time.monotonic() + 60 < pre_open_deadline and
              popup == "clear" and state == "idle"):
            route = _reward_route(driver)
            if route == "promotions":
                lock = _locked_reward_deadline(driver)
                if lock is not None and last_lock is not None and abs(lock - last_lock) <= 4:
                    # We saw this card offer Claim Now with an expiry far from
                    # zero. Its now-disabled Next In control and stable new timer
                    # are evidence of a completed claim, not natural expiration.
                    await _confirmed_transition(driver, channel, vanish=vanish)
                    return
                last_lock = lock
            elif route in {"lobby", "games", "casino"} and attempt >= 8 and not checked_promotions:
                # Some Collect dialogs return to the lobby. Reopen the known
                # Promotions route once to verify; never click another claim.
                checked_promotions = True
                last_lock = None
                print("[Funrize] Returned to the lobby; checking the daily card on Promotions once.")
                driver.get(STORE_URL)
        else:
            last_lock = None
        await asyncio.sleep(0.4)
    # Closing a modal or seeing an isolated timer is not proof of a claim.
    emit_casino_event("fun_reward_unconfirmed", "funrize")
    await _send_unverified(driver, channel)
    await _report_countdown(driver, channel, tries=8, page_first=True, vanish=vanish)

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
