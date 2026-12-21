# CasinoClaim / Reel Zappy
# Original adapter contributed by WaterTrooper.
# Login flow from Drake Hooks' Reel Zappy API (Casino Claim 3, v1.0.1).
import re
from time import monotonic

import discord
from seleniumbase import SB
from selenium.common.exceptions import (
    ElementClickInterceptedException, ElementNotInteractableException,
    StaleElementReferenceException,
)

from americanluck_evidence import Evidence, first_party
from balance_gatherer import balance_browser, capture_reelzappy_header, record_claim_countdown
from casino_credentials import read_login
from reelzappy_dom import REELZAPPY_DOM
from site_access import observe_site_access
from teach_capture import observe as observe_teach
from teach_hooks import teach_run_id


HOSTS = {"reelzappy.com", "www.reelzappy.com"}
SITE_URL = "https://reelzappy.com"
CLAIMED = "Reel Zappy Daily Bonus Claimed!"
UNAVAILABLE = "Reel Zappy Daily Bonus Unavailable."
UNVERIFIED = "Reel Zappy Daily Bonus Unverified."

# Login flow selectors, kept under their original names (all CSS; the two input
# values are <input type="..."> attributes).
LOGIN_BUTTON_XPATH = "button.rz-btn--quiet"
EMAIL_INPUT_XPATH = "email"
PASSWORD_INPUT_XPATH = "password"
SUBMIT_LOGIN_XPATH = "button.rz-auth-form__submit"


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


def _login(sb, username, password, evidence):
    """Drake Hooks login flow: open the site in UC mode, click Log In, fill the form,
    click the captcha, submit. Steps fail soft and are only logged; _wait_signed_in()
    decides whether sign-in worked. Returns an issue string, or None to carry on."""
    print("[Reel Zappy] Navigating to site...")
    try:
        sb.maximize()
        sb.uc_open_with_reconnect(SITE_URL, 4)
        sb.wait_for_ready_state_complete()
        evidence.checkpoint(sb)
        print("[Reel Zappy] Site loaded.")
    except Exception as e:
        print(f"[Reel Zappy] Site navigation error: {e}")

    print("[Reel Zappy] Attempting to login...")
    try:
        sb.click(LOGIN_BUTTON_XPATH)
        sb.wait(10)
    except Exception as e:
        print(f"[Reel Zappy] Login button failed: {e}")

    # Credentials only ever get typed into a reelzappy.com page.
    if not first_party(sb.get_current_url(), hosts=HOSTS):
        return "the login page is not on reelzappy.com"

    try:
        sb.type(f"input[type='{EMAIL_INPUT_XPATH}']", username)
        sb.wait(5)
    except Exception as e:
        print(f"[Reel Zappy] Email input failed: {e}")

    try:
        sb.type(f"input[type='{PASSWORD_INPUT_XPATH}']", password)
        sb.wait(5)
    except Exception as e:
        print(f"[Reel Zappy] Password input failed: {e}")

    try:
        sb.uc_gui_click_captcha()
        sb.wait(5)
    except Exception as e:
        print(f"[Reel Zappy] Captcha failed: {e}")

    try:
        sb.click(SUBMIT_LOGIN_XPATH)
        print("[Reel Zappy] Submitted credentials.")
        sb.wait(10)
    except Exception as e:
        print(f"[Reel Zappy] Submit login failed: {e}")
    return None


def _wait_signed_in(sb, timeout=20):
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        state = _probe(sb, "signed-in")
        if state is True:
            return None
        if _blocked(state):
            return _blocked(state)
        # A modal may hide the member header entirely until dismissed.
        if _click(_probe(sb, "dismiss")):
            print("[Reel Zappy] Closed promotion while waiting for the lobby.")
        sb.wait(0.5)
    return "the member header or Coin Store could not be verified after checking for promotions"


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


def _teach_receipt_probe(sb):
    """True only for one explicit daily receipt; False only for a valid empty read."""
    try:
        observed = _probe(sb, "teach-explicit-receipts")
    except Exception:
        return None
    if not isinstance(observed, list):
        return None
    if not observed:
        return False
    return True if observed == ["daily-receipt"] else None


def _teach_after_no_legacy_dispatch(sb):
    """Only loop exhaustion can reach this independently verified fallback."""
    try:
        fresh = _probe(sb, "daily")
        if (not isinstance(fresh, dict) or _blocked(fresh) or fresh.get("store") is not True
                or fresh.get("notice") or fresh.get("locked")
                or fresh.get("cards", 0) != 0 or fresh.get("candidates", 0) > 1
                or (fresh.get("candidates") == 1 and fresh.get("enabled") is False)):
            return None
        # The legacy scanner deliberately cannot choose a control when an
        # unfamiliar label appears. Independently prove the named free card.
        if _probe(sb, "teach-free-surface") is not True:
            return None
        # Ask for an explicit receipt baseline; a failed read is not empty.
        baseline = _probe(sb, "receipts")
        if not isinstance(baseline, list) or baseline or _teach_receipt_probe(sb) is not False:
            return None
        from teach_claim_fallback import fallback_collect
    except Exception:
        return None
    try:
        result = fallback_collect(sb, "reelzappy", verify_receipt=lambda: _teach_receipt_probe(sb))
    except Exception:
        # Dispatch may have occurred before the optional callback failed.
        return "unverified"
    return result if result in (None, "claimed") else "unverified"


def _run(sb, username, password, evidence):
    issue = _login(sb, username, password, evidence) or _wait_signed_in(sb)
    if issue:
        return UNVERIFIED, f"Sign-in stopped: {issue}.", None
    evidence.checkpoint(sb)
    print("[Reel Zappy] Signed in.")
    teach_run = teach_run_id("reelzappy", sb)
    # Best effort: wallet or a vanished modal cannot become a claim.
    for _ in range(5):
        popup = _probe(sb, "dismiss")
        if popup is not None and not isinstance(popup, (bool, dict, list)):
            observe_teach(sb, "reelzappy", "popup", run=teach_run)
        if not _click(popup):
            break
        sb.wait(0.35)
    try:
        capture_reelzappy_header(sb)
    except Exception as error:
        print(f"[Reel Zappy] Wallet precheck skipped ({type(error).__name__}).")

    opened = _click(_probe(sb, "store"))
    reopened = False
    quiet = 0
    focused_rewards = False
    saved_card = False
    opened_at = monotonic()
    reason = "Get Coins was not reachable in the lobby."
    deadline = monotonic() + 20
    while monotonic() < deadline:
        # A new campaign can cover an already mounted Daily Bonus card.
        popup = _probe(sb, "dismiss")
        if _blocked(popup):
            return UNVERIFIED, f"Daily Bonus stopped: {_blocked(popup)}.", None
        if popup is not None and not isinstance(popup, (bool, dict, list)):
            observe_teach(sb, "reelzappy", "popup", run=teach_run)
        if _click(popup):
            reason = "A popup was still covering the lobby or store."
            quiet = 0
            sb.wait(0.5)
            continue
        state = _probe(sb, "daily")
        if _blocked(state):
            return UNVERIFIED, f"Daily Bonus stopped: {_blocked(state)}.", None
        if isinstance(state, dict) and state.get("locked"):
            observe_teach(sb, "reelzappy", "locked", "unavailable", teach_run)
            return UNAVAILABLE, "The Daily Bonus card is explicitly locked.", _timer(state.get("timer"))
        if isinstance(state, dict) and state.get("daily"):
            reason = "The Daily Bonus card appeared, but Collect was not uniquely reachable."
            if state.get("candidates") == 0:
                reason = "Daily Bonus found, but no eligible Collect control was found on its card."
            elif state.get("candidates", 0) > 1 and not state.get("enabled"):
                reason = "Daily Bonus has multiple possible Collect controls. No click was made."
            _probe(sb, "focus")
            if not saved_card:
                saved_card = bool(evidence.checkpoint(sb))
            if state.get("enabled") is False:
                sb.wait(0.4)
                continue
            before = _probe(sb, "receipts")
            if _blocked(before):
                return UNVERIFIED, f"Daily Bonus stopped: {_blocked(before)}.", None
            if not isinstance(before, list) or before:
                return UNVERIFIED, "Could not establish a clear Daily Bonus state before Collect.", None
            previous = set(before)
            observe_teach(sb, "reelzappy", "before", "ready", teach_run)
            target = _probe(sb, "collect")
            if target is not None and not isinstance(target, (bool, dict, list)):
                try:
                    target.click()
                except (StaleElementReferenceException, ElementClickInterceptedException, ElementNotInteractableException):
                    return UNVERIFIED, "The verified Daily Bonus click was interrupted.", None
                break
        elif isinstance(state, dict) and state.get("notice"):
            reason = "The Daily Bonus reminder is still open. No safe close button was reachable."
            quiet = 0
        elif isinstance(state, dict) and state.get("store"):
            if not focused_rewards and state.get("cards") == 0:
                focused_rewards = _probe(sb, "rewards-focus") is True
            reason = "The Coin Store opened, but no unique Daily Bonus card was found."
            quiet = 0
        else:
            # Re-query the lobby after each dismissal. Retry a lost opening
            # once, only if Get Coins remains exposed and no store appeared.
            quiet += 1
            reason = ("Get Coins was clicked, but the Coin Store did not appear." if opened
                      else "No unique, reachable Get Coins button was found.")
            if quiet >= 2 and (not opened or (not reopened and monotonic() - opened_at >= 4)):
                if _click(_probe(sb, "store")):
                    reopened = opened
                    opened = True
                    opened_at = monotonic()
                    quiet = 0
        sb.wait(0.4)
    else:
        # Legacy Collect always breaks the loop or exits the run, including
        # uncertain dispatch errors. No native Collect was issued here.
        fallback = _teach_after_no_legacy_dispatch(sb)
        if fallback == "claimed":
            observe_teach(sb, "reelzappy", "after", "claimed", teach_run)
            try:
                ending = _probe(sb, "daily")
                timer = _timer(ending.get("timer")) if isinstance(ending, dict) and ending.get("locked") else None
            except Exception:
                timer = None
            return CLAIMED, "Teach fallback verified the free Daily Bonus claim.", timer
        if fallback == "unverified":
            observe_teach(sb, "reelzappy", "after", "unverified", teach_run)
            return UNVERIFIED, "Teach fallback did not verify a claim. No repeat was attempted.", None
        observe_teach(sb, "reelzappy", "unknown", "unverified", teach_run)
        return UNVERIFIED, reason, None

    deadline = monotonic() + 15
    locked = 0
    observed_timer = None
    while monotonic() < deadline:
        confirmed, blocked = _result_snapshot(sb, previous)
        if blocked:
            return UNVERIFIED, f"After Collect: {blocked}.", None
        if confirmed:
            observe_teach(sb, "reelzappy", "after", "claimed", teach_run)
            return CLAIMED, "A new daily reward receipt confirmed the claim.", observed_timer
        now = _probe(sb, "daily")
        if _blocked(now):
            return UNVERIFIED, f"After Collect: {_blocked(now)}.", None
        if isinstance(now, dict) and now.get("locked"):
            observed_timer = _timer(now.get("timer")) or observed_timer
            locked += 1
            if locked >= 3:
                observe_teach(sb, "reelzappy", "after", "claimed", teach_run)
                return CLAIMED, "The available Daily Bonus changed to a stable locked state.", observed_timer
        else:
            locked = 0
        sb.wait(0.4)
    observe_teach(sb, "reelzappy", "after", "unverified", teach_run)
    return UNVERIFIED, "Collect was clicked once; the site did not confirm the claim.", None


async def reelzappy_uc(ctx, channel: discord.abc.Messageable):
    """Stable adapter entry point registered by the original PR."""
    del ctx
    await channel.send("Launching **Reel Zappy**…")
    evidence = Evidence("Reel Zappy", HOSTS)
    status, reason, timer, image = UNVERIFIED, "The Chrome worker did not start.", None, None
    try:
        username, sep, password = (read_login("REELZAPPY") or "").partition(":")
        if not (sep and username.strip() and password):
            reason = "Save Reel Zappy email and password in Dashboard → Credentials or set REELZAPPY."
        else:
            with balance_browser(SB(browser="chrome", uc=True, headed=True, page_load_strategy="eager"), "reelzappy") as sb:
                try:
                    status, reason, timer = _run(sb, username, password, evidence)
                except Exception as error:
                    reason = f"The browser run stopped ({type(error).__name__})."
                finally:
                    image = evidence.final_frame(sb)
                    # Preserve proof before exposing the header to balance_browser on exit.
                    if status == CLAIMED and image:
                        try:
                            # A late promotion can cover the receipt. Re-evaluate
                            # the topmost reachable X after each transition.
                            for _ in range(5):
                                if _click(_probe(sb, "close-receipt")):
                                    sb.wait(0.4)
                                    break
                                if not _click(_probe(sb, "dismiss")):
                                    break
                                sb.wait(0.4)
                        except Exception as error:
                            print(f"[Reel Zappy] Receipt close skipped ({type(error).__name__}).")
    except Exception as error:
        print(f"[Reel Zappy] Could not finish the browser run ({type(error).__name__}).")
    if timer:
        try:
            record_claim_countdown("reelzappy", timer)
            await channel.send(f"Next Reel Zappy Bonus Available in: {timer}")
        except Exception as error:
            print(f"[Reel Zappy] Countdown unavailable ({type(error).__name__}).")
    await evidence.send(channel, status, reason, current=image)
