# CasinoClaim / Reel Zappy
# Original adapter contributed by WaterTrooper; login flow contributions by Drake Hooks.
import io
import re
from time import monotonic
from urllib.parse import urlsplit

import discord
from seleniumbase import SB
from selenium.common.exceptions import (
    ElementClickInterceptedException, ElementNotInteractableException,
    StaleElementReferenceException, TimeoutException,
)

from americanluck_evidence import capture, first_party
from balance_gatherer import balance_browser, capture_reelzappy_header, record_claim_countdown
from casino_credentials import read_login
from reelzappy_dom import REELZAPPY_DOM
from site_access import observe_site_access


HOSTS = {"reelzappy.com", "www.reelzappy.com"}
LOGIN_URL = "https://reelzappy.com/login"
CLAIMED = "Reel Zappy Daily Bonus Claimed!"
UNAVAILABLE = "Reel Zappy Daily Bonus Unavailable."
UNVERIFIED = "Reel Zappy Daily Bonus Unverified."


def _probe(sb, action):
    if not first_party(sb.get_current_url(), hosts=HOSTS):
        return {"blocked": "unexpected page"}
    gate = observe_site_access(sb.driver)
    if gate:
        return {"blocked": gate.replace("_", " ")}
    return sb.execute_script(REELZAPPY_DOM, action)


def _blocked(state):
    return state.get("blocked") if isinstance(state, dict) else None


def _click(target):
    if target is None or isinstance(target, (bool, dict, list)):
        return False
    try:
        target.click()
    except (StaleElementReferenceException, ElementClickInterceptedException, ElementNotInteractableException):
        return False
    return True


def _login(sb, username, password, timeout=16):
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        if urlsplit(sb.get_current_url()).path.rstrip("/").lower() not in {"/login", "/sign-in", "/signin"}:
            state = _probe(sb, "signed-in")
            return None if state is True else (_blocked(state) or "the login page did not load")
        try:
            form = _probe(sb, "login")
            if _blocked(form):
                return _blocked(form)
            if form:
                changed = False
                for name, expected in (("email", username), ("password", password)):
                    field = form[name]
                    if field.get_property("value") != expected:
                        # Recheck the exact form and site before every sensitive write.
                        current = _probe(sb, "login")
                        if not current or _blocked(current) or field != current.get(name):
                            return _blocked(current) or "the login form changed"
                        field.clear()
                        field.send_keys(expected)
                        changed = True
                if not changed and form["ready"]:
                    current = _probe(sb, "login")
                    if _blocked(current):
                        return _blocked(current)
                    if current and current["ready"] and current["submit"] == form["submit"]:
                        current["submit"].click()
                        return None
        except (StaleElementReferenceException, ElementClickInterceptedException, ElementNotInteractableException):
            pass
        sb.wait(0.35)
    return "the native email/password form was not ready"


def _wait_signed_in(sb, timeout=20):
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        state = _probe(sb, "signed-in")
        if state is True:
            return None
        if _blocked(state):
            return _blocked(state)
        sb.wait(0.5)
    return "the signed-in lobby did not appear"


def _timer(value):
    if not isinstance(value, str):
        return None
    clock = re.fullmatch(r"(\d{1,2}):(\d{2}):(\d{2})", value)
    units = re.fullmatch(
        r"(?:(\d{1,2})\s*h(?:ours?)?\s*)?(?:(\d{1,2})\s*m(?:in(?:utes?)?)?\s*)?"
        r"(?:(\d{1,2})\s*s(?:ec(?:onds?)?)?)?", value.strip(), re.I,
    )
    if not (clock or units):
        return None
    h, m, s = (int(part or 0) for part in (clock or units).groups())
    if h > 48 or m >= 60 or s >= 60 or not (h or m or s):
        return None
    return f"{h:02d}:{m:02d}:{s:02d}"


def _result_snapshot(sb, previous):
    receipts = _probe(sb, "receipts")
    if _blocked(receipts):
        return None, _blocked(receipts)
    return bool(isinstance(receipts, list) and set(receipts) - previous), None


def _run(sb, username, password):
    sb.driver.set_page_load_timeout(16)
    try:
        sb.driver.get(LOGIN_URL)
    except TimeoutException:
        pass  # Inspect the resulting first-party page, never click through a gate.
    issue = _login(sb, username, password) or _wait_signed_in(sb)
    if issue:
        return UNVERIFIED, f"Sign-in stopped: {issue}.", None
    # Best effort: wallet or a vanished modal cannot become a claim.
    for _ in range(3):
        if not _click(_probe(sb, "dismiss")):
            break
        sb.wait(0.35)
    try:
        capture_reelzappy_header(sb)
    except Exception as error:
        print(f"[Reel Zappy] Wallet precheck skipped ({type(error).__name__}).")

    _click(_probe(sb, "store"))
    reopened = False
    deadline = monotonic() + 14
    while monotonic() < deadline:
        state = _probe(sb, "daily")
        if _blocked(state):
            return UNVERIFIED, f"Daily Bonus stopped: {_blocked(state)}.", None
        if isinstance(state, dict) and state.get("locked"):
            return UNAVAILABLE, "The Daily Bonus card is explicitly locked.", _timer(state.get("timer"))
        if isinstance(state, dict) and state.get("daily"):
            _probe(sb, "focus")
            before = _probe(sb, "receipts")
            if _blocked(before):
                return UNVERIFIED, f"Daily Bonus stopped: {_blocked(before)}.", None
            previous = set(before) if isinstance(before, list) else set()
            target = _probe(sb, "collect")
            if target is not None and not isinstance(target, (bool, dict, list)):
                try:
                    target.click()
                except (StaleElementReferenceException, ElementClickInterceptedException, ElementNotInteractableException):
                    return UNVERIFIED, "The verified Daily Bonus click was interrupted.", None
                break
        elif _click(_probe(sb, "dismiss")) and not reopened:
            sb.wait(0.35)
            reopened = _click(_probe(sb, "store"))
        sb.wait(0.4)
    else:
        return UNVERIFIED, "No unique, reachable Daily Bonus Collect was found.", None

    deadline = monotonic() + 15
    locked = 0
    observed_timer = None
    while monotonic() < deadline:
        confirmed, blocked = _result_snapshot(sb, previous)
        if blocked:
            return UNVERIFIED, f"After Collect: {blocked}.", None
        if confirmed:
            return CLAIMED, "A new daily reward receipt confirmed the claim.", observed_timer
        now = _probe(sb, "daily")
        if _blocked(now):
            return UNVERIFIED, f"After Collect: {_blocked(now)}.", None
        if isinstance(now, dict) and now.get("locked"):
            observed_timer = _timer(now.get("timer")) or observed_timer
            locked += 1
            if locked >= 3:
                return CLAIMED, "The available Daily Bonus changed to a stable locked state.", observed_timer
        else:
            locked = 0
        sb.wait(0.4)
    return UNVERIFIED, "Collect was clicked once; the site did not confirm the claim.", None


async def reelzappy_uc(ctx, channel: discord.abc.Messageable):
    """Stable adapter entry point registered by the original PR."""
    del ctx
    await channel.send("Launching **Reel Zappy**…")
    status, reason, timer, image = UNVERIFIED, "The Chrome worker did not start.", None, None
    try:
        username, sep, password = read_login("REELZAPPY").partition(":")
        if not (sep and username.strip() and password):
            reason = "Save Reel Zappy email and password in Dashboard → Credentials or set REELZAPPY."
        else:
            with balance_browser(SB(browser="chrome", uc=False, headed=True, page_load_strategy="eager"), "reelzappy") as sb:
                try:
                    status, reason, timer = _run(sb, username, password)
                except Exception as error:
                    reason = f"The browser run stopped ({type(error).__name__})."
                finally:
                    image = capture(sb, hosts=HOSTS, site_label="Reel Zappy")
    except Exception as error:
        print(f"[Reel Zappy] Could not finish the browser run ({type(error).__name__}).")
    if timer:
        record_claim_countdown("reelzappy", timer)
        await channel.send(f"Next Reel Zappy Bonus Available in: {timer}")
    caption = f"{status}\n{reason}"
    if image:
        with io.BytesIO(image) as payload:
            photo = discord.File(payload, filename="reelzappy_status.png")
            try:
                await channel.send(caption, file=photo)
                return
            except discord.HTTPException as error:
                if error.status not in {400, 403, 413}:
                    raise
            finally:
                photo.close()
    await channel.send(caption)
