# Drake Hooks + WaterTrooper
# Casino Claim 3
# Dara API

import asyncio
import io
from urllib.parse import urlsplit

import discord
from dotenv import load_dotenv
from casino_credentials import read_login
from seleniumbase import SB
from selenium.common.exceptions import WebDriverException

from balance_gatherer import balance_browser, checkpoint_wallet
from teach_hooks import dedicated_driver_boundary
from dara_surfaces import DARA_DOM, pick_dara_countdown
from site_access import ACCESS_DENIED, HUMAN_VERIFICATION, observe_site_access


# ───────────────────────────────────────────────────────────
# Site and result constants
# ───────────────────────────────────────────────────────────
load_dotenv()
SITE_URL = "https://daracasino.com"
CLAIMED = "Dara Daily Bonus Claimed!"
UNAVAILABLE = "Dara Daily Bonus Unavailable."
UNVERIFIED = "Dara Daily Bonus Unverified."
LOGIN_FAILED = "Dara Login Failed."
PROTECTED = "[Dara] Verification or protected prompt. No further attempts this run."
BLOCKED = "[Dara] Access Blocked by Site."
POLL = 0.45
POLLS = 32


# ───────────────────────────────────────────────────────────
# Read-only state, native actions, and screenshot evidence
# ───────────────────────────────────────────────────────────
def _on_site(driver):
    try:
        url = urlsplit(driver.current_url)
        return (url.scheme == "https" and url.hostname in {"daracasino.com", "www.daracasino.com"}
                and url.port in (None, 443) and url.username is None and url.password is None)
    except (AttributeError, ValueError, WebDriverException):
        return False


def _observe(driver):
    if not _on_site(driver):
        return {"stage": "off-route"}
    access = observe_site_access(driver)
    if access in {ACCESS_DENIED, HUMAN_VERIFICATION}:
        return {"stage": "protected", "status": BLOCKED if access == ACCESS_DENIED else PROTECTED}
    try:
        data = driver.execute_script(DARA_DOM, "daracasino.com")
        return data if isinstance(data, dict) else {}
    except WebDriverException:
        return {}


def _click(element):
    try:
        if element is not None and element.is_displayed() and element.is_enabled():
            element.click()
            return True
    except WebDriverException:
        pass
    return False


async def _report(channel, driver, status, timer=None):
    image = None
    if status in {CLAIMED, UNAVAILABLE, UNVERIFIED} and _on_site(driver):
        try:
            # Never attach credentials, login forms, or an off-site screen.
            state = _observe(driver)
            if state.get("signed") and state.get("stage") in {"ready", "overlay"}:
                image = driver.get_screenshot_as_png()
                if not _on_site(driver) or not image.startswith(b"\x89PNG\r\n\x1a\n"):
                    image = None
        except (AttributeError, WebDriverException):
            image = None
    if image:
        label = {CLAIMED: "claimed", UNAVAILABLE: "unavailable", UNVERIFIED: "unverified"}[status]
        attachment = discord.File(io.BytesIO(image), filename=f"dara_{label}.png")
        try:
            await channel.send(status, file=attachment)
        finally:
            attachment.close()
    else:
        await channel.send(status)
    if timer and status in {CLAIMED, UNAVAILABLE, UNVERIFIED}:
        await channel.send(f"Next Dara Bonus Available in: {timer}")


# ───────────────────────────────────────────────────────────
# Signed-in state and bounded reward workflow
# ───────────────────────────────────────────────────────────
async def _sign_in(driver, username, password):
    attempted_entry = submitted = False
    closed = set()
    for _ in range(POLLS):
        state = _observe(driver)
        stage = state.get("stage")
        if stage == "protected":
            return state.get("status", PROTECTED)
        if stage == "off-route":
            return UNVERIFIED
        if state.get("signed"):
            return None
        if stage == "overlay":
            candidate = state.get("close")
            if candidate is not None and len(closed) < 4:
                key = candidate.id
                if key not in closed:
                    closed.add(key)
                    _click(candidate)
        elif not submitted:
            if not (username and password):
                if stage in {"login", "guest"}:
                    return LOGIN_FAILED
            elif form := state.get("form"):
                try:
                    for field, value in ((form["email"], username), (form["password"], password)):
                        if not field.is_displayed() or not field.is_enabled():
                            return LOGIN_FAILED
                        field.clear()
                        field.send_keys(value)
                except WebDriverException:
                    return LOGIN_FAILED
                # Check again before submitting, in case the form re-rendered
                # or verification appeared after input.
                fresh = _observe(driver)
                if fresh.get("stage") == "protected":
                    return fresh.get("status", PROTECTED)
                current = fresh.get("form")
                if not current or current["email"] != form["email"] or current["password"] != form["password"]:
                    return LOGIN_FAILED
                submitted = True
                if not _click(current["submit"]):
                    return LOGIN_FAILED
            elif stage == "guest" and state.get("entry") is not None and not attempted_entry:
                attempted_entry = True
                _click(state["entry"])
        await asyncio.sleep(POLL)
    return LOGIN_FAILED


async def _claim(driver):
    attempted = opened = False
    dismissed = set()
    before = set()
    explicit_result = False
    last_timer = None
    for step in range(POLLS):
        state = _observe(driver)
        stage = state.get("stage")
        if stage in {"overlay", "ready", "protected"}:
            dedicated_driver_boundary("dara", driver)
        if stage == "protected":
            return state.get("status", PROTECTED), None
        if stage in {"off-route", "login", "guest"}:
            return UNVERIFIED, None
        receipts = set(state.get("receipts") or [])
        explicit_result |= attempted and bool(receipts - before)
        if explicit_result and (timer := pick_dara_countdown(state.get("timers"))):
            return CLAIMED, timer
        if stage == "overlay":
            if not explicit_result and (candidate := state.get("close")) is not None and len(dismissed) < 5:
                if candidate.id not in dismissed:
                    dismissed.add(candidate.id)
                    _click(candidate)
        elif stage == "ready":
            # A page may show a countdown even though today's action is still
            # available. Collect first, only from the scoped free daily panel.
            last_timer = pick_dara_countdown(state.get("timers"))
            if not attempted and state.get("collect") is not None:
                attempted, before = True, receipts
                if not _click(state["collect"]):
                    return UNVERIFIED, last_timer
            elif not attempted and not opened and state.get("opener") is not None:
                opened = True
                if not _click(state["opener"]):
                    return UNVERIFIED, last_timer
            elif not attempted and state.get("ended"):
                return UNAVAILABLE, last_timer
            if not attempted and last_timer and step >= 8 and not state.get("hasAction"):
                return UNAVAILABLE, last_timer
        await asyncio.sleep(POLL)
    return (CLAIMED if explicit_result else UNVERIFIED), last_timer


# ───────────────────────────────────────────────────────────
# Scheduler, Discord and debug entry point
# ───────────────────────────────────────────────────────────
async def dara_uc(ctx, channel: discord.abc.Messageable):
    await channel.send("Launching **Dara**…")
    username, separator, password = read_login("DARA", "DARACASINO").partition(":")
    if not (separator and username.strip() and password):
        await channel.send("[Dara] Missing DARA credentials (email:password).")
        return
    try:
        # Standard browser navigation. Access or verification gates stop the run.
        with balance_browser(SB(headed=True), "dara") as sb:
            driver = sb.driver
            try:
                driver.get(SITE_URL)
                status = await _sign_in(driver, username.strip(), password)
                if status is not None:
                    await _report(channel, driver, status)
                    return
                checkpoint_wallet("dara", sb)
                status, timer = await _claim(driver)
                await _report(channel, driver, status, timer)
            except WebDriverException as error:
                print(f"[Dara] Browser operation failed: {type(error).__name__}.")
                await _report(channel, driver, UNVERIFIED)
    except (WebDriverException, RuntimeError, OSError) as error:
        print(f"[Dara] Browser unavailable: {type(error).__name__}.")
        await channel.send(UNVERIFIED)
