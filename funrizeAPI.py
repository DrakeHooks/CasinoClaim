# Drake Hooks + WaterTrooper
# Casino Claim 2
# Funrize API (open daily reward, try Collect, verify, then report the countdown)

import asyncio
import io
import re
import time
from contextvars import ContextVar
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from uuid import uuid4

import discord
from dotenv import load_dotenv
from PIL import Image, ImageDraw
from selenium.common.exceptions import (
    ElementClickInterceptedException, StaleElementReferenceException, TimeoutException, WebDriverException,
)
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from balance_gatherer import _PAGE_GUARD, checkpoint_wallet, emit_casino_event, record_claim_countdown
from casino_credentials import read_login
from funrize_surfaces import FUNRIZE_SURFACE, pick_funrize_timer, pick_funrize_vanish_timer
from site_access import ACCESS_DENIED, HUMAN_VERIFICATION, observe_site_access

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

_ROUTES = {"lobby", "games", "casino", "promotions", "rewards", "reward", "bonuses",
           "bonus", "daily-rewards", "login", "log-in", "sign-in"}
_NOT_DISPATCHED = (ElementClickInterceptedException, StaleElementReferenceException)


def safe_click(driver, element):
    # Preserve native click behavior; do not force a click through an overlay.
    element.click()


def _surface(driver, action):
    try:
        result = driver.execute_script(FUNRIZE_SURFACE, action)
        return result if isinstance(result, dict) else {}
    except (WebDriverException, TypeError):
        return {}


def read_funrize_page_countdown(driver):
    return pick_funrize_timer(_surface(driver, "page").get("timers"))


def read_funrize_modal_countdown(driver):
    if locked := _observe_locked_streak(driver):
        return locked[0]
    return pick_funrize_timer(_surface(driver, "modal").get("timers"))


def _observe_locked_streak(driver):
    view = _surface(driver, "streak")
    if view.get("state") == "locked" and (timer := pick_funrize_timer(view.get("timers"))):
        return timer, time.monotonic()
    return None


def _observe_popup_unlock(driver):
    view = _surface(driver, "modal")
    if view.get("state") != "ready":
        return None
    rows = view.get("timers")
    if not isinstance(rows, list):
        return None
    timer = pick_funrize_timer([
        row for row in rows if isinstance(row, dict) and row.get("popupUnlock") is True
    ])
    return (timer, time.monotonic()) if timer else None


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


def _reward_route(driver):
    if not _on_site(driver):
        return "off-site"
    path = urlsplit(driver.current_url).path.lower()
    return re.sub(r"^/en(?:-[a-z]{2})?(?=/|$)", "", path).strip("/") or "lobby"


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


def _safe_screenshot_page(driver):
    return (_reward_route(driver) in _ROUTES and not observe_site_access(driver) and
            _surface(driver, "evidence").get("state") == "safe")


def _png_ok(image):
    return isinstance(image, bytes) and len(image) > len(_PNG) and image.startswith(_PNG)


def _capture_status_png(driver):
    token = None
    try:
        if not _safe_screenshot_page(driver):
            return None
        url, token = driver.current_url, "_ccFunrizeShot" + uuid4().hex

        def safe():
            return (driver.current_url == url and _safe_screenshot_page(driver) and
                    driver.execute_script(_MASK_ACTIVE, token) is True)

        if driver.execute_script(_MASK_INPUTS, token) is not True or not safe():
            return None
        try:
            image = driver.get_screenshot_as_png()
        except (AttributeError, WebDriverException, OSError):
            image = None
        if not _png_ok(image) and safe():
            with TemporaryDirectory(prefix="funrize-") as folder:
                path = Path(folder) / "status.png"
                image = path.read_bytes() if driver.save_screenshot(str(path)) else None
        return image if _png_ok(image) and safe() else None
    except (AttributeError, OSError, TypeError, ValueError, WebDriverException):
        return None
    finally:
        if token:
            try:
                driver.execute_script(_RESTORE_INPUTS, token)
            except (AttributeError, WebDriverException):
                pass


def _remember_screenshot(driver):
    evidence = _EVIDENCE.get()
    if evidence is not None and evidence["driver"] is driver:
        image = _capture_status_png(driver)
        if image:
            evidence["image"] = image
            return True
    return False


async def _attach(channel, image, filename, caption=None):
    with io.BytesIO(image) as payload:
        attachment = discord.File(payload, filename=filename)
        try:
            await channel.send(caption, file=attachment)
        finally:
            attachment.close()


async def send_screenshot(channel, driver, name="funrize.png"):
    if image := _capture_status_png(driver):
        await _attach(channel, image, name)


async def _send_unverified(driver, channel):
    status = "Funrize Daily Bonus Unverified."
    caption, name = status, "funrize_unverified.png"
    image = _capture_status_png(driver)
    evidence = _EVIDENCE.get()
    if not image and evidence is not None and evidence["driver"] is driver:
        image = evidence["image"]
        if image:
            name = "funrize_unverified_earlier.png"
            caption += "\nScreenshot: earlier Funrize screen from this run."
    if not image:
        name = "funrize_run_diagnostic.png"
        caption += "\nNo safe browser screenshot. Attached: run diagnostic (not a screenshot)."
        diagnostic = Image.new("RGB", (540, 94), "#20252b")
        stage = evidence.get("stage", "not observed") if evidence and evidence["driver"] is driver else "not observed"
        ImageDraw.Draw(diagnostic).multiline_text(
            (18, 18), f"Funrize: Daily Bonus Unverified\nLast observed state: {stage}\nNo safe browser screenshot available.",
            fill="white", spacing=7)
        with io.BytesIO() as buffer:
            diagnostic.save(buffer, "PNG")
            image = buffer.getvalue()
    try:
        await _attach(channel, image, name, caption)
    except discord.HTTPException as error:
        if not 400 <= error.status < 500:
            raise
        detail = ("Check the bot's Attach Files permission." if error.status == 403
                  else f"Discord rejected the attachment (HTTP {error.status}).")
        await channel.send(status + "\nScreenshot unavailable: " + detail)


# ───────────────────────────────────────────────────────────
# Flow: open reward → try Collect → verify → countdown
# ───────────────────────────────────────────────────────────
async def funrize_flow(ctx, driver, channel, *, _allow_login=True):
    evidence = _EVIDENCE.get()
    token = None if evidence and evidence["driver"] is driver else _EVIDENCE.set({"driver": driver, "image": None})
    try:
        try:
            await _daily_flow(ctx, driver, channel, _allow_login=_allow_login)
        except WebDriverException as error:
            print(f"[Funrize] Daily reward view interrupted: {type(error).__name__}.")
            if not await _report_access_stop(driver, channel):
                await _send_unverified(driver, channel)
    finally:
        if token is not None:
            _EVIDENCE.reset(token)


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


def _stable_lock(driver, deadline, previous):
    """Require two consistent reads before the previously open reward can naturally turn over."""
    if not deadline or time.monotonic() + 60 >= deadline or _reward_route(driver) != "promotions":
        return False, None
    current = _locked_reward_deadline(driver)
    return current is not None and previous is not None and abs(current - previous) <= 4, current


def _scroll(driver, element):
    try:
        driver.execute_script("arguments[0].scrollIntoView({block:'center',inline:'nearest'});", element)
    except WebDriverException:
        pass


def _dismiss_offer(view, dismissed):
    close = view.get("element")
    if close is None or close.id in dismissed:
        return
    dismissed.add(close.id)
    try:
        close.click()
        print("[Funrize] Dismissed a promotional popup.")
    except WebDriverException:
        pass  # Do not replay a click that may already have dispatched.


def _observe_promotions_lock(driver):
    """Require a locked daily card, not a rollover or another promotion's timer."""
    if _reward_route(driver) != "promotions":
        return None
    view = _surface(driver, "page")
    timers = view.get("timers")
    if view.get("card") == "locked" and not pick_funrize_timer(timers, kind="expiry"):
        if timer := pick_funrize_timer(timers):
            return timer, time.monotonic()
    return None


async def _last_lock_probe(driver, channel, *, allow_navigation=True):
    """Try the current daily evidence, then one read-only Promotions recovery."""
    route = _reward_route(driver)
    if route not in {"lobby", "games", "casino", "promotions", "reward", "rewards", "bonus", "bonuses", "daily-rewards"}:
        return False
    popup = _surface(driver, "popup")
    if popup.get("state") in {"protected", "login"}:
        return False
    if await _report_locked_reward(driver, channel, _observe_locked_streak(driver)):
        return True
    if popup.get("state") not in {"clear", "daily", "promotion"}:
        return False  # Never navigate away from an unidentified blocking layer.
    view = _surface(driver, "claim")
    if view.get("state") in {"protected", "login", "collect", "collect-scroll", "ambiguous"}:
        return False
    if await _report_locked_reward(driver, channel, _observe_promotions_lock(driver)):
        return True
    if not allow_navigation or (route == "promotions" and popup.get("state") == "clear"):
        return False
    _remember_screenshot(driver)
    if await _report_access_stop(driver, channel):
        return True
    try:
        driver.get(STORE_URL)
    except WebDriverException:
        return False
    for _ in range(6):
        await asyncio.sleep(0.35)
        if await _report_access_stop(driver, channel):
            return True
        popup = _surface(driver, "popup")
        if popup.get("state") in {"protected", "login"}:
            return False
        observation = _observe_locked_streak(driver)
        if not observation and popup.get("state") in {"clear", "promotion"}:
            observation = _observe_promotions_lock(driver)
        if await _report_locked_reward(driver, channel, observation):
            return True
    return False


_TEACH_RECEIPT_DOM = _PAGE_GUARD + r"""
if (!signedIn || signedOut) return null;
const first=(selector,cap)=>nodes(document,selector).slice(0,cap);
const scope='dialog[open],[role="dialog"],[aria-modal="true"],[role="status"],[role="alert"],[class*="toast" i]';
const allScopes=first(scope,81);
if(allScopes.length>80) return null;
const safeCopy=/\b(?:already|not|unable|failed|pending|will be|try again|pay|payment|buy|purchase|checkout|spin|bet|wager|google|facebook|social)\b|[$€£]/i;
const explicit=/^(?:your )?daily (?:login )?(?:bonus|reward) (?:(?:has been|was|is) )?(?:successfully )?(?:claimed|collected)[.!]?$/i;
const reverse=/^(?:you (?:have )?)?(?:successfully )?(?:claimed|collected) (?:your |the )?daily (?:login )?(?:bonus|reward)[.!]?$/i;
const hits=allScopes.filter(el=>{
    if(!visible(el)) return false;
    const words=text(el), r=el.getBoundingClientRect();
    if(!words || words.length>650 || safeCopy.test(words)) return false;
    const found=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2);
    if(!found || !el.contains(found)) return false;
    const lines=[words,...nodes(el,'h1,h2,h3,[role="heading"],p,[role="status"]').slice(0,30)
        .filter(visible).map(text)];
    return lines.some(line=>explicit.test(line)||reverse.test(line));
});
const unique=hits.filter(el=>!hits.some(other=>el!==other && el.contains(other)));
return unique.length<=1 ? unique.map(()=> 'daily-receipt') : null;
"""


def _teach_receipt_probe(driver):
    try:
        observed = driver.execute_script(_TEACH_RECEIPT_DOM, "funrize.com")
    except Exception:
        return None
    if not isinstance(observed, list):
        return None
    if not observed:
        return False
    return True if observed == ["daily-receipt"] else None


def _teach_after_no_legacy_dispatch(driver):
    try:
        from teach_claim_fallback import fallback_available, fallback_collect
        if not fallback_available(driver, "funrize"):
            return None
        if _reward_route(driver) not in {"promotions", "lobby", "daily-rewards", "rewards", "reward"}:
            return None
        if _surface(driver, "popup").get("state") != "daily":
            return None
        view = _surface(driver, "claim")
        if (view.get("state") != "pending" or view.get("candidates") != 0
                or view.get("receipts") != [] or _observe_locked_streak(driver)
                or _teach_receipt_probe(driver) is not False):
            return None
    except Exception:
        return None
    try:
        outcome = fallback_collect(driver, "funrize", verify_receipt=lambda: _teach_receipt_probe(driver))
    except Exception:
        return "unverified"
    return outcome if outcome in (None, "claimed") else "unverified"


async def _daily_flow(ctx, driver, channel, *, _allow_login=True):
    """Try the daily control before treating a timer as the result."""
    if await _report_access_stop(driver, channel, before_navigation=True):
        return

    popup_unlock = prior = vanish = before = deadline = last_lock = last_stage = None
    visited = _reward_route(driver) == "promotions"
    dismissed = set()
    pre_dispatch_retries = 0
    possible_dispatch = False
    for attempt in range(48):
        route = _reward_route(driver)
        if visited or route != "off-site":
            if await _report_access_stop(driver, channel):
                return
        popup = _surface(driver, "popup") if route != "off-site" else {}
        kind = popup.get("state")
        if kind in {"protected", "login"}:
            if kind == "login" and _allow_login:
                _remember_screenshot(driver)
                await funrize_casino(ctx, driver, channel)
                return
            break
        if kind == "promotion" and (locked := _observe_locked_streak(driver)):
            # A recognized receipt still wins over a next-claim restriction.
            if before is not None and _receipt_signatures(_surface(driver, "claim")) - before:
                await _confirmed_collect(driver, channel, vanish=vanish, prior=locked)
                return
            if await _report_locked_reward(driver, channel, locked):
                return
        if kind == "promotion":
            if not dismissed:
                _remember_screenshot(driver)
            _dismiss_offer(popup, dismissed)
            await asyncio.sleep(0.35)
            continue

        view = _surface(driver, "claim") if route != "off-site" else {}
        state = view.get("state")
        if state in {"protected", "login"}:
            if state == "login" and _allow_login:
                _remember_screenshot(driver)
                await funrize_casino(ctx, driver, channel)
                return
            break
        if kind in {"daily", "overlay"}:
            popup_unlock = _observe_popup_unlock(driver) or popup_unlock
        receipts = _receipt_signatures(view)
        if before is not None and receipts - before:
            await _confirmed_collect(driver, channel, vanish=vanish, prior=popup_unlock)
            return

        # This calendar can be screenshot-visible while the generic popup
        # classifier calls it an overlay or clear. Probe before navigating.
        if (route != "off-site" and state in {"idle", "overlay", "claimed", "pending"} and
                (attempt % 4 == 0 or not visited)):
            if await _report_locked_reward(driver, channel, _observe_locked_streak(driver)):
                return

        if not visited and state not in {"collect", "collect-scroll", "claimed", "pending", "ambiguous", "overlay"}:
            _remember_screenshot(driver)
            driver.get(STORE_URL)
            visited = True
            await asyncio.sleep(0.35)
            continue
        if route == "promotions" and vanish is None:
            vanish = _observe_vanish(driver, ("page",))
        if before is not None and kind == "clear" and state in {"idle", "claimed"}:
            confirmed, last_lock = _stable_lock(driver, deadline, last_lock)
            if confirmed:
                await _confirmed_transition(driver, channel, vanish=vanish, prior=popup_unlock)
                return
        else:
            last_lock = None

        entry = (_surface(driver, "open") if before is None and route == "promotions" and
                 kind not in {"daily", "overlay"} else {})
        card = entry.get("state")
        stage = (kind, state, card)
        if stage != last_stage:
            print(f"[Funrize] Popup={kind}; reward={state}; card={card}; "
                  f"collect candidates={view.get('candidates', 0)}; claim candidates={entry.get('candidates', 0)}; "
                  f"selected score={view.get('confidence') or entry.get('confidence') or 'none'}.")
            if (evidence := _EVIDENCE.get()) is not None and evidence["driver"] is driver:
                evidence["stage"] = str(stage)
            last_stage = stage
        if card == "locked" and (timer := read_funrize_page_countdown(driver)):
            prior = timer, time.monotonic()
        if (state == "claimed" and last_lock is None) or prior is not None:
            checkpoint_wallet("funrize", driver)
            await channel.send("Funrize Daily Bonus Unavailable.")
            await _report_countdown(driver, channel, tries=3, prior=popup_unlock or prior, vanish=vanish)
            return

        if state == "collect-scroll" or card == "scroll":
            element = (view if state == "collect-scroll" else entry).get("element")
            if element is not None:
                _scroll(driver, element)
        elif (element := (view if state == "collect" else entry if card == "open" else {}).get("element")) is not None:
            collect = state == "collect"
            _remember_screenshot(driver)
            if collect:
                vanish = vanish or _observe_vanish(driver)
                checkpoint_wallet("funrize", driver)
            # Snapshot before the click, never use a pre-existing receipt as proof.
            deadline = deadline or _open_reward_deadline(driver)
            if await _report_access_stop(driver, channel):
                return
            # In some layouts Claim Now itself can collect the daily gift.
            # Set this before either native call, even if WebDriver reports an error.
            possible_dispatch = True
            try:
                element.click()
            except _NOT_DISPATCHED:
                pre_dispatch_retries += 1
                if pre_dispatch_retries >= 3:
                    break
                await asyncio.sleep(0.35)
                continue
            except WebDriverException:
                # Dispatch is uncertain. Verify without clicking this control again.
                pass
            print(f"[Funrize] {'Collect' if collect else 'Claim Now'} dispatched or awaiting confirmation.")
            if collect:
                await _observe_collect_result(driver, channel, receipts, pre_open_deadline=deadline, vanish=vanish, popup_unlock=popup_unlock)
                return
            before = receipts
            pre_dispatch_retries = 0
            checkpoint_wallet("funrize", driver)
        await asyncio.sleep(0.35)

    # Still on the authenticated daily panel. Do not navigate to seek a
    # fallback or risk a second request after Claim Now / Collect.
    if not possible_dispatch:
        fallback = _teach_after_no_legacy_dispatch(driver)
        if fallback == "claimed":
            await _confirmed_collect(driver, channel, vanish=vanish, prior=popup_unlock)
            return
        if fallback == "unverified":
            await _send_unverified(driver, channel)
            return
    if await _last_lock_probe(driver, channel):
        return
    checkpoint_wallet("funrize", driver)
    emit_casino_event("fun_reward_control_missing", "funrize")
    await _send_unverified(driver, channel)
    await _report_countdown(driver, channel, tries=4, prior=popup_unlock or prior, vanish=vanish)


async def _report_locked_reward(driver, channel, observation):
    if not (timer := _remaining(observation)):
        return False
    checkpoint_wallet("funrize", driver)
    print("[Funrize] Daily reward locked; reporting the observed unlock.")
    record_claim_countdown("funrize", timer)
    await channel.send("Funrize Daily Bonus Unavailable.")
    await channel.send(f"Next Funrize Bonus Available in: {timer}")
    return True


async def _confirmed_collect(driver, channel, *, vanish=None, prior=None):
    checkpoint_wallet("funrize", driver)
    print("[Funrize] Confirmed today's claim.")
    await channel.send("Funrize Daily Bonus Claimed!")
    try:
        await send_screenshot(channel, driver)
    except (OSError, WebDriverException, discord.HTTPException):
        print("[Funrize] Claim screenshot unavailable.")
    await _report_countdown(driver, channel, tries=8, page_first=True, prior=prior, vanish=vanish)


async def _confirmed_transition(driver, channel, *, vanish=None, prior=None):
    emit_casino_event("fun_reward_transition", "funrize")
    print("[Funrize] The daily card moved from claimable to a confirmed next unlock.")
    await _confirmed_collect(driver, channel, vanish=vanish, prior=prior)


async def _observe_collect_result(driver, channel, seen, *, pre_open_deadline=None, vanish=None, popup_unlock=None):
    """Verify a new receipt, today's tile, or a stable open-to-locked transition."""
    last_lock = None
    dismissed = set()
    checked_promotions = False
    for attempt in range(28):
        if await _report_access_stop(driver, channel):
            return
        view = _surface(driver, "claim")
        state = view.get("state")
        if (evidence := _EVIDENCE.get()) is not None and evidence["driver"] is driver:
            evidence["stage"] = f"verifying ({state})"
        if state in {"protected", "login"}:
            break
        popup = _surface(driver, "popup")
        if popup.get("state") in {"daily", "overlay"}:
            popup_unlock = _observe_popup_unlock(driver) or popup_unlock
        locked = None
        if attempt % 4 == 0 or popup.get("state") == "promotion":
            locked = _observe_locked_streak(driver)
            popup_unlock = locked or popup_unlock
        if state == "claimed" or _receipt_signatures(view) - seen:
            emit_casino_event("fun_reward_receipt", "funrize")
            await _confirmed_collect(driver, channel, vanish=vanish, prior=popup_unlock)
            return
        if locked and state in {"idle", "overlay", "pending"}:
            # Confirms availability, not that this run received a reward.
            if await _report_locked_reward(driver, channel, locked):
                return
        if popup.get("state") == "promotion":
            _dismiss_offer(popup, dismissed)
            last_lock = None
        elif popup.get("state") == "clear" and state == "idle":
            confirmed, last_lock = _stable_lock(driver, pre_open_deadline, last_lock)
            if confirmed:
                await _confirmed_transition(driver, channel, vanish=vanish, prior=popup_unlock)
                return
            if (pre_open_deadline and attempt >= 8 and not checked_promotions and
                    _reward_route(driver) in {"lobby", "games", "casino"}):
                checked_promotions = True
                driver.get(STORE_URL)  # Read-only verification; never claim again.
        else:
            last_lock = None
        await asyncio.sleep(0.4)
    # Closing a modal or seeing an isolated timer is not proof of a claim.
    if await _last_lock_probe(driver, channel,
                              allow_navigation=not checked_promotions and not _remaining(popup_unlock)):
        return
    emit_casino_event("fun_reward_unconfirmed", "funrize")
    await _send_unverified(driver, channel)
    await _report_countdown(driver, channel, tries=8, page_first=True, prior=popup_unlock, vanish=vanish)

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

    except (TimeoutException, *_NOT_DISPATCHED):
        if await _report_access_stop(driver, channel):
            return
        await channel.send("[Funrize] login timed out, will retry later.")
        await send_screenshot(channel, driver, "funrize_login_error.png")

# ───────────────────────────────────────────────────────────
# Standalone countdown reader
# ───────────────────────────────────────────────────────────
async def check_funrize_countdown(ctx, driver, channel):
    if await _report_access_stop(driver, channel, before_navigation=True):
        return
    prior = _observe_popup_unlock(driver)
    driver.get(STORE_URL)
    await asyncio.sleep(2)
    if await _report_access_stop(driver, channel):
        return
    if not await _report_countdown(driver, channel, tries=8, page_first=True, prior=prior):
        await channel.send("Funrize: No countdown found.")
        await send_screenshot(channel, driver)
