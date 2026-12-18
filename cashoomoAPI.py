# Drake Hooks + WaterTrooper
# Casino Claim 3
# Cashoomo API
# Version 3.3
# Updated: 2026.06.17

import io
import os
import re
import asyncio
import discord
from urllib.parse import urlsplit
from balance_gatherer import checkpoint_wallet, emit_casino_event, record_claim_countdown
from dotenv import load_dotenv
from casino_credentials import read_login
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, NoSuchElementException, WebDriverException
from cashoomo_rewards import DAILY_REWARD_VIEW
from site_access import observe_site_access

# ───────────────────────────────────────────────────────────
# Config & Constants
# ───────────────────────────────────────────────────────────

load_dotenv()

SITE_URL = "https://cashoomo.com"
MAIN_URL = "https://cashoomo.com/main"

LOGIN_BUTTON_XPATH = "//div[@class='btn-secondary size-lg']"
EMAIL_INPUT_XPATH = "//input[@type='email']"
PASSWORD_INPUT_XPATH = "//input[@type='password']"
LOGIN_SUBMIT_XPATH = "//div[@data-event_name='Submit Login']"

# ───────────────────────────────────────────────────────────
# 0) Helpers
# ───────────────────────────────────────────────────────────

def _is_logged_in(driver) -> bool:
    """Detect if already logged in."""
    try:
        driver.find_element(By.XPATH, "//div[@class='coins__toggler']")
        return True
    except NoSuchElementException:
        pass
    try:
        driver.find_element(By.XPATH, "//button[@class='btn-deposit']")
        return True
    except NoSuchElementException:
        return False

# ───────────────────────────────────────────────────────────
# 1) Login Flow
# ───────────────────────────────────────────────────────────

async def cashoomo_casino(ctx, driver, channel):
    credentials = read_login("CASHOOMO")
    if not credentials:
        await channel.send("❌ Missing `CASHOOMO` as 'email:password' in your .env.")
        return

    username, password = credentials.split(":", 1)

    print("[Cashoomo] Navigating to site...")
    try:
        driver.get(SITE_URL)
        await asyncio.sleep(10)
    except Exception as e:
        print(f"Error: {e}")

    if _is_logged_in(driver):
        print("[Cashoomo] Already logged in.")
        await claim_cashoomo_bonus(ctx, driver, channel)
        return

    print("[Cashoomo] Attempting to login...")
    try:
        try:
            login = WebDriverWait(driver, 10).until(EC.element_to_be_clickable((By.XPATH, LOGIN_BUTTON_XPATH)))
            login.click()
            await asyncio.sleep(10)
        except Exception:
            print("[Cashoomo] Login button failed.")

        try:
            email = WebDriverWait(driver, 10).until(EC.presence_of_element_located((By.XPATH, EMAIL_INPUT_XPATH)))
            email.send_keys(username)
            await asyncio.sleep(5)
        except Exception:
            print("[Cashoomo] Email input failed.")

        try:
            pw = WebDriverWait(driver, 10).until(EC.presence_of_element_located((By.XPATH, PASSWORD_INPUT_XPATH)))
            pw.send_keys(password)
            await asyncio.sleep(5)
        except Exception:
            print("[Cashoomo] Password input failed.")

        try:
            submit = WebDriverWait(driver, 10).until(EC.element_to_be_clickable((By.XPATH, LOGIN_SUBMIT_XPATH)))
            submit.click()
            print("[Cashoomo] Submitted credentials.")
            await asyncio.sleep(10)
        except Exception:
            print("[Cashoomo] Submit failed.")

        await claim_cashoomo_bonus(ctx, driver, channel)

    except TimeoutException as e:
        screenshot = "cashoomo_login_error.png"
        driver.save_screenshot(screenshot)
        await channel.send("Cashoomo login timed out.",file=discord.File(screenshot))
        os.remove(screenshot)
        print(f"Login timeout: {e}")

# ───────────────────────────────────────────────────────────
# 2) Claim Bonus
# ───────────────────────────────────────────────────────────

def _daily_view(driver):
    if observe_site_access(driver):
        return {"state": "blocked"}
    try:
        view = driver.execute_script(DAILY_REWARD_VIEW)
        return view if isinstance(view, dict) else {"state": "unknown"}
    except WebDriverException:
        return {"state": "unknown"}


async def _claim_report(channel, driver, state):
    message = {"claimed": "Cashoomo Daily Bonus Claimed!",
               "unavailable": "Cashoomo Daily Bonus Unavailable.",
               "unverified": "Cashoomo Daily Bonus Unverified.",
               "blocked": "Cashoomo Daily Bonus Stopped: access or sign-in required."}[state]
    snapshot = None
    if state != "blocked" and _daily_view(driver).get("state") not in {"login", "blocked", "unknown"}:
        try:
            png = driver.get_screenshot_as_png()
            if (isinstance(png, bytes) and png.startswith(b"\x89PNG\r\n\x1a\n")
                    and _daily_view(driver).get("state") not in {"login", "blocked", "unknown"}):
                snapshot = discord.File(io.BytesIO(png), filename=f"cashoomo_{state}.png")
        except (AttributeError, OSError, WebDriverException):
            pass
    if snapshot is None:
        await channel.send(message)
    else:
        try:
            await channel.send(message, file=snapshot)
        finally:
            snapshot.close()


def _daily_countdown(view):
    value = view.get("countdown")
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{2,3}:[0-5][0-9]:[0-5][0-9]", value):
        return None
    hours, minutes, seconds = map(int, value.split(":"))
    return value if hours <= 720 and (hours or minutes or seconds) else None


async def _report_daily_outcome(channel, driver, status, view):
    countdown = _daily_countdown(view) if status != "blocked" else None
    # A verified receipt can render before the reward panel updates. Wait a
    # few bounded polls for a real timer, without reopening or clicking again.
    if not countdown and status in {"claimed", "unavailable"}:
        for _ in range(5):
            await asyncio.sleep(0.3)
            later = _daily_view(driver)
            if later.get("state") in {"blocked", "login"}:
                break
            if countdown := _daily_countdown(later):
                break
    if countdown:
        record_claim_countdown("cashoomo", countdown)
        print(f"[Cashoomo] Verified Daily Reward countdown: {countdown}.")
    await _claim_report(channel, driver, status)
    if countdown:
        await channel.send(f"Next Cashoomo Bonus Available in: {countdown}")


async def claim_cashoomo_bonus(ctx, driver, channel):
    # Preserve an already-open or hydrating daily panel, including the
    # role-less calendar that can appear on the lobby immediately after login.
    view = _daily_view(driver)
    try:
        url = urlsplit(driver.current_url)
        same_site = url.scheme == "https" and url.hostname in {"cashoomo.com", "www.cashoomo.com"}
        lobby = same_site and bool(re.fullmatch(r"/(?:(?:en|es)(?:-[a-z]{2})?/)?(?:main/?)?", url.path or "/", re.I))
    except (AttributeError, TypeError, ValueError, WebDriverException):
        same_site = lobby = False
    if view.get("state") in {"blocked", "login"} and (same_site or observe_site_access(driver)):
        await _claim_report(channel, driver, "blocked")
        return
    if not lobby and not view.get("dailyPanel") and view.get("state") not in {"claim", "unavailable", "widget", "overlay"}:
        if observe_site_access(driver):
            await _claim_report(channel, driver, "blocked")
            return
        try:
            driver.get(MAIN_URL)
        except WebDriverException:
            await _claim_report(channel, driver, "unverified")
            return

    checkpoint_wallet("cashoomo", driver)
    opened = False
    last_state = None
    for _ in range(24):
        view = _daily_view(driver)
        state = view.get("state")
        if state != last_state:
            print(f"[Cashoomo] Daily reward state: {state or 'unknown'}.")
            last_state = state
        if state in {"blocked", "login"}:
            await _claim_report(channel, driver, "blocked")
            return
        if state == "unavailable":
            await _report_daily_outcome(channel, driver, "unavailable", view)
            return
        if state == "widget" and not opened:
            opened = True
            try:
                view["element"].click()
            except WebDriverException:
                pass  # Do not force through an overlay.
        if state == "claim":
            previous_receipts = set(view.get("receipts", ()))
            emit_casino_event("cash_daily_clicked", "cashoomo")
            try:
                view["element"].click()
            except WebDriverException:
                # WebDriver can report a timeout after dispatching the click.
                pass
            locked = None
            for _ in range(24):
                await asyncio.sleep(0.35)
                after = _daily_view(driver)
                if after.get("state") in {"blocked", "login"}:
                    await _claim_report(channel, driver, "blocked")
                    return
                if set(after.get("receipts", ())) - previous_receipts or after.get("claimConfirmed") is True:
                    await _report_daily_outcome(channel, driver, "claimed", after)
                    return
                # A visible lock is useful, but isn't proof our click
                # caused it. Give a delayed receipt time to appear.
                locked = after if after.get("state") == "unavailable" else None
            if locked is not None:
                await _report_daily_outcome(channel, driver, "unavailable", locked)
                return
            await _report_daily_outcome(channel, driver, "unverified", after)
            return  # At most one native Claim Reward click per run.
        await asyncio.sleep(0.35)
    status = "unavailable" if view.get("state") == "widget" and _daily_countdown(view) else "unverified"
    await _report_daily_outcome(channel, driver, status, view)
