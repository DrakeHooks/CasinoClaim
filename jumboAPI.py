# Drake Hooks + WaterTrooper
# Casino Claim 3
# Jumbo API
# Version 3.4
# Updated 2026.11.16

import re
import os
import asyncio
from urllib.parse import urlsplit
import discord
from dotenv import load_dotenv
from casino_credentials import read_login
from balance_gatherer import checkpoint_wallet
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, NoSuchElementException, WebDriverException
from site_access import observe_site_access


# ───────────────────────────────────────────────────────────
# Config & Constants
# ───────────────────────────────────────────────────────────

load_dotenv()

SITE_URL = "https://www.jumbo88.com"
LOGIN_URL = "https://www.jumbo88.com/login"
LOBBY_URL = "https://jumbo88.com/games"
REWARDS_URL = "https://jumbo88.com/rewards"
ACTIVE_URL = "https://jumbo88.com/rewards/active"
CHALLENGES_URL = "https://jumbo88.com/challenges"

LOGIN_BUTTON_XPATH = "//button[contains(@class, 'inline-flex items-center justify-center') and text()='Login']"
EMAIL_INPUT_XPATH = "//input[@type='email']"
PASSWORD_INPUT_XPATH = "//input[@type='password']"
LOGIN_SUBMIT_XPATH = "//button[@type='submit' and text()='Login']"

REWARD_BUTTON_XPATH = "//span[@class='text-micro font-bold uppercase tracking-wider text-text-secondary' and text()='Mystery Spin']"
SPIN_BUTTON_XPATH = "//button[contains(@class, 'inline-flex items-center justify-center') and text()='Spin']"
DONE_BUTTON_XPATH = "//button[contains(@class, 'inline-flex items-center justify-center') and text()='Done']"
SEEALL_BUTTON_XPATH = "//a[@href='/rewards/active']"
COINS_BUTTON_XPATH = "//button[@aria-label='View details: Mystery Spin Coins']"
CLAIM_BUTTON_XPATH = "//button[contains(@class, 'inline-flex items-center justify-center') and text()='Claim Bonus']"


# ───────────────────────────────────────────────────────────
# 0) Helpers
# ───────────────────────────────────────────────────────────

def _is_logged_in(driver) -> bool:
    """Detect if already logged in."""
    try:
        driver.find_element(By.XPATH, "//button[@aria-label='Add funds']")
        return True
    except NoSuchElementException:
        pass
    try:
        driver.find_element(By.XPATH, "//a[@aria-label='Open profile']")
        return True
    except NoSuchElementException:
        return False


def _wait_clickable(driver, by, value, timeout=10):
    return WebDriverWait(driver, timeout).until(EC.element_to_be_clickable((by, value)))


def _wait_present(driver, by, value, timeout=10):
    return WebDriverWait(driver, timeout).until(EC.presence_of_element_located((by, value)))


def _safe_click(driver, element, label="element") -> bool:
    try:
        driver.execute_script(
            "arguments[0].scrollIntoView({block: 'center', inline: 'center'});",
            element
        )
    except Exception:
        pass

    try:
        element.click()
        print(f"[Jumbo] Clicked {label}.")
        return True
    except Exception as e:
        print(f"[Jumbo] Normal click failed for {label}: {e}")

    try:
        driver.execute_script("arguments[0].click();", element)
        print(f"[Jumbo] JS clicked {label}.")
        return True
    except Exception as e:
        print(f"[Jumbo] JS click failed for {label}: {e}")

    return False


async def _send_screenshot(channel, driver, message, filename):
    try:
        driver.save_screenshot(filename)

        await channel.send(
            message,
            file=discord.File(filename)
        )

    except Exception as e:
        print(f"[Jumbo] Screenshot send failed: {e}")
        await channel.send(message)

    finally:
        try:
            os.remove(filename)
        except Exception:
            pass


# ───────────────────────────────────────────────────────────
# Daily Rewards streak countdown (read-only)
# ───────────────────────────────────────────────────────────

_DAILY_STREAK_DOM = r"""
if (!['https://jumbo88.com', 'https://www.jumbo88.com'].includes(location.origin) ||
    !/^\/challenges\/?$/.test(location.pathname)) return null;

const clean = value => (value || '').replace(/\s+/g, ' ').trim();
const visible = node => {
    if (!node.getClientRects().length || node.closest('[hidden],[aria-hidden="true"],[inert]')) return false;
    if (typeof node.checkVisibility === 'function' && !node.checkVisibility({checkOpacity:true, checkVisibilityCSS:true})) return false;
    const style = getComputedStyle(node);
    return style.visibility === 'visible' && style.opacity !== '0';
};
const label = node => clean(node.innerText || node.textContent).toLowerCase();
const viewButtons = root => [...root.querySelectorAll('button,a,[role="button"]')].filter(
    el => visible(el) && !el.disabled && el.getAttribute('aria-disabled') !== 'true' &&
        (label(el) === 'view streak' || clean(el.getAttribute('aria-label')).toLowerCase() === 'view streak')
);
const nextIn = /^next reward in(?=\s|$)/i;
const unlockSeconds = node => {
    // The title in this UI uses the browser's local clock, not UTC.
    const title = clean(node.getAttribute('title'));
    const match = title.match(/^unlocks\s+(\d{1,2})\/(\d{1,2})\/(\d{4}),\s*(\d{1,2}):(\d{2}):(\d{2})\s+([ap]m)$/i);
    if (!match) return null;
    const [,m,d,y,h,mins,secs,period] = match;
    if (+h < 1 || +h > 12 || +mins > 59 || +secs > 59) return null;
    const hours = (+h % 12) + (period.toLowerCase() === 'pm' ? 12 : 0);
    const date = new Date(+y, +m-1, +d, hours, +mins, +secs);
    if (date.getFullYear() !== +y || date.getMonth() !== +m-1 ||
        date.getDate() !== +d || date.getHours() !== hours) return null;
    return Math.ceil((date.getTime() - Date.now()) / 1000);
};

const headings = [...document.querySelectorAll('h1,h2,h3,h4,h5,h6,[role="heading"],strong,p,span,div')]
    .filter(el => label(el) === 'daily rewards' && visible(el) &&
        ![...el.children].some(child => visible(child) && label(child) === 'daily rewards'));
const candidates = new Map();
for (const heading of headings) {
    let root = heading.parentElement;
    for (let depth=0; root && depth<7 && !root.matches('html,body,main'); depth++, root=root.parentElement) {
        // Never let an ancestor that contains a second Daily Rewards panel
        // mix its timer with the active card or dialog.
        if (headings.some(other => other !== heading && root.contains(other))) break;
        const strips = [...root.querySelectorAll('[data-testid="challenge-step-strip"]')].filter(visible);
        const controls = viewButtons(root);
        const dialog = root.closest('dialog[open],[role="dialog"],[aria-modal="true"]');
        const progress = /\bday [1-7] of 7\b/i.test(root.innerText || '');
        if (!(strips.length || controls.length === 1 || (dialog && progress))) continue;
        const scopes = [...strips, root];
        const nodes = scopes.flatMap(scope =>
            [...scope.querySelectorAll('span,[title],time,p,div')].filter(el =>
                visible(el) && nextIn.test(clean(el.innerText || '')) && clean(el.innerText).length <= 85
            )
        );
        const unique = [...new Set(nodes)];
        const timers = unique.filter(el =>
            !unique.some(other => other !== el && el.contains(other)) || /^unlocks\b/i.test(el.title || '')
        ).map(el => ({text: clean(el.innerText), exact: unlockSeconds(el)}));
        // The heading can sit one wrapper above the progress and two above
        // the button. Prefer the nearest ancestor with real timer evidence.
        if (timers.length || dialog || strips.length || controls.length === 1) {
            candidates.set(root, {
                timers, score: (dialog ? 8 : 0) + (strips.length === 1 ? 4 : 0) + (progress ? 2 : 0),
                view: !dialog && controls.length === 1 ? controls[0] : null, dialog: !!dialog
            });
            if (timers.length || controls.length === 1 || dialog) break;
        }
    }
}
const rows = [...candidates.values()];
const insideDialog = rows.some(row => row.dialog);
const eligible = rows.filter(row => !insideDialog || row.dialog);
const timers = eligible.filter(row => row.timers.length);
if (timers.length) {
    const best = Math.max(...timers.map(row => row.score));
    return {timers: timers.filter(row => row.score === best).flatMap(row => row.timers), view: null};
}
const views = [...new Set(eligible.map(row => row.view).filter(Boolean))];
return {timers: [], view: views.length === 1 ? views[0] : null};
"""

_NEXT_REWARD = re.compile(r"^next reward in\s+(.+)$", re.IGNORECASE)
_DURATION = re.compile(
    r"(?:(\d{1,2})\s*(?:hours?|hrs?|h)\s*)?"
    r"(?:(\d{1,2})\s*(?:minutes?|mins?|m)\s*)?"
    r"(?:(\d{1,2})\s*(?:seconds?|secs?|s)\s*)?",
    re.IGNORECASE,
)
_MAX_STREAK_SECONDS = 26 * 3600


def _streak_duration(text):
    match = _NEXT_REWARD.fullmatch(" ".join(text.split())) if isinstance(text, str) else None
    if not match:
        return None
    value = match[1].strip()
    timer = re.fullmatch(r"(\d{1,2})\s*:\s*(\d{1,2})(?:\s*:\s*(\d{1,2}))?", value)
    if timer:
        # HH:MM:SS or MM:SS if the hours field is absent.
        groups = timer.groups()
        h, m, s = map(int, groups if groups[2] is not None else ("0", *groups[:2]))
    else:
        timer = _DURATION.fullmatch(value)
        if not timer or not any(timer.groups()):
            return None
        h, m, s = (int(n or 0) for n in timer.groups())
    if m > 59 or s > 59 or h * 3600 + m * 60 + s > _MAX_STREAK_SECONDS:
        return None
    return h * 3600 + m * 60 + s


def _choose_streak_timer(raw):
    """Prefer a plausible exact deadline consistent with the visible timer."""
    if not isinstance(raw, dict) or not isinstance(raw.get("timers"), list):
        return None
    exacts, readings = [], []
    for row in raw["timers"]:
        if not isinstance(row, dict):
            continue
        text = row.get("text")
        if not isinstance(text, str) or not _NEXT_REWARD.fullmatch(" ".join(text.split())):
            continue
        visible = _streak_duration(text)
        exact = row.get("exact")
        if type(exact) is int:
            if not 0 < exact <= _MAX_STREAK_SECONDS:
                return None
            if visible is not None and abs(exact - visible) > 119:
                return None
            exacts.append(exact)
        if visible is not None:
            readings.append(visible)
    values = exacts + readings
    if not values or max(values) - min(values) > 119:
        return None
    seconds = min(exacts or readings)
    if seconds <= 0:
        return None
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def _on_jumbo(driver, *, challenges=False):
    url = urlsplit(driver.current_url)
    return (url.scheme == "https" and url.hostname in {"jumbo88.com", "www.jumbo88.com"}
            and url.port in (443, None) and url.username is None and url.password is None
            and (url.path.rstrip("/") == "/challenges" if challenges else url.path.rstrip("/") != "/login"))


async def _read_streak_countdown(driver):
    if not _on_jumbo(driver) or observe_site_access(driver):
        return None
    driver.get(CHALLENGES_URL)
    opened = False
    for i in range(16):
        if not _on_jumbo(driver, challenges=True) or observe_site_access(driver):
            return None
        raw = driver.execute_script(_DAILY_STREAK_DOM)
        timer = _choose_streak_timer(raw)
        if timer and _on_jumbo(driver, challenges=True):
            return timer
        # Give the card time to render. If needed, open only its view-only
        # details control with a normal WebDriver click, never a JS click.
        if (i >= 5 and not opened and isinstance(raw, dict) and raw.get("view") is not None
                and _on_jumbo(driver, challenges=True) and not observe_site_access(driver)):
            opened = True
            try:
                raw["view"].click()
            except WebDriverException:
                pass
        if i < 15:
            await asyncio.sleep(0.4)
    return None


async def _claim_and_report_streak(ctx, driver, channel):
    try:
        await claim_jumbo_bonus(ctx, driver, channel)
    finally:
        try:
            timer = await _read_streak_countdown(driver)
            if timer:
                await channel.send(f"Next Jumbo Bonus Available in: {timer}")
            else:
                print("[Jumbo] No verified Daily Rewards streak countdown.")
        except (ValueError, WebDriverException) as error:
            print(f"[Jumbo] Countdown unavailable: {type(error).__name__}")


# ───────────────────────────────────────────────────────────
# 1) Login Flow
# ───────────────────────────────────────────────────────────

async def jumbo_casino(ctx, driver, channel):
    credentials = read_login("JUMBO")
    if not credentials:
        await channel.send("❌ Missing `JUMBO` as 'email:password' in your .env.")
        return

    username, password = credentials.split(":", 1)

    print("[Jumbo] Navigating to site...")
    driver.get(SITE_URL)
    await asyncio.sleep(10)

    if _is_logged_in(driver):
        print("[Jumbo] Already logged in.")
        await _claim_and_report_streak(ctx, driver, channel)
        return

    print("[Jumbo] Attempting to login...")
    try:
        try:
            login = _wait_clickable(driver, By.XPATH, LOGIN_BUTTON_XPATH, timeout=10)
            _safe_click(driver, login, "login button")
            await asyncio.sleep(10)
        except Exception as e:
            print(f"[Jumbo] Login button failed: {e}")

            try:
                print("[Jumbo] Trying direct signin URL...")
                driver.get(LOGIN_URL)
                await asyncio.sleep(10)
            except Exception:
                pass

        try:
            email = _wait_present(driver, By.XPATH, EMAIL_INPUT_XPATH, timeout=10)
            email.clear()
            email.send_keys(username)
            await asyncio.sleep(5)
        except Exception as e:
            print(f"[Jumbo] Email input failed: {e}")

        try:
            pw = _wait_present(driver, By.XPATH, PASSWORD_INPUT_XPATH, timeout=10)
            pw.clear()
            pw.send_keys(password)
            await asyncio.sleep(5)
        except Exception as e:
            print(f"[Jumbo] Password input failed: {e}")

        try:
            submit = _wait_clickable(driver, By.XPATH, LOGIN_SUBMIT_XPATH, timeout=10)
            _safe_click(driver, submit, "login submit button")
            print("[Jumbo] Submitted credentials.")
            await asyncio.sleep(10)
        except Exception as e:
            print(f"[Jumbo] Submit failed: {e}")

        await _claim_and_report_streak(ctx, driver, channel)

    except TimeoutException as e:
        print(f"[Jumbo] Login timeout: {e}")

        await _send_screenshot(
            channel,
            driver,
            "Jumbo login timed out.",
            "jumbo_login_error.png"
        )


# ───────────────────────────────────────────────────────────
# 2) Claim Bonus
# ───────────────────────────────────────────────────────────

async def claim_jumbo_bonus(ctx, driver, channel):
    checkpoint_wallet("jumbo", driver)

    print("[Jumbo] Navigating to rewards...")
    try:
        driver.get(REWARDS_URL)
        await asyncio.sleep(10)
    except Exception as e:
        print(f"[Jumbo] Rewards navigation error: {e}")


    print ("[Jumbo] Attempting to click reward button")
    try:
        reward = _wait_clickable(driver, By.XPATH, REWARD_BUTTON_XPATH, timeout=10)
        _safe_click(driver, reward, "reward button")
        await asyncio.sleep(10)
    except Exception as e:
        print(f"[Jumbo] Reward failed: {e}")

    print ("[Jumbo] Attempting to click spin button")
    try:
        spin = _wait_clickable(driver, By.XPATH, SPIN_BUTTON_XPATH, timeout=10)
        _safe_click(driver, spin, "spin button")
        await asyncio.sleep(10)
    except Exception as e:
        print(f"[Jumbo] Spin failed: {e}")

    print ("[Jumbo] Attempting to click done button")
    try:
        done = _wait_clickable(driver, By.XPATH, DONE_BUTTON_XPATH, timeout=10)
        _safe_click(driver, done, "done button")
        await asyncio.sleep(10)
    except Exception as e:
        print(f"[Jumbo] Done failed: {e}")

    print ("[Jumbo] Attempting to click see all button")
    try:
        seeall = _wait_clickable(driver, By.XPATH, SEEALL_BUTTON_XPATH, timeout=10)
        _safe_click(driver, seeall, "see all button")
        await asyncio.sleep(10)
    except Exception as e:
        print(f"[Jumbo] See all failed: {e}")

        try:
            print("[Jumbo] Trying direct active URL...")
            driver.get(ACTIVE_URL)
            await asyncio.sleep(10)
        except Exception:
            pass

    print ("[Jumbo] Attempting to click coins button")
    try:
        coins = _wait_clickable(driver, By.XPATH, COINS_BUTTON_XPATH, timeout=10)
        _safe_click(driver, coins, "coins button")
        await asyncio.sleep(10)
    except Exception as e:
        print(f"[Jumbo] Coins failed: {e}")

    print("[Jumbo] Attempting to claim daily bonus...")
    try:
        claim = _wait_clickable(driver, By.XPATH, CLAIM_BUTTON_XPATH, timeout=10)
        _safe_click(driver, claim, "claim button")

        await asyncio.sleep(5)

        # 📸 success screenshot
        screenshot = "jumbo_claim.png"
        driver.save_screenshot(screenshot)

        await channel.send("Jumbo Daily Bonus Claimed!",file=discord.File(screenshot))

        os.remove(screenshot)

    except Exception as e:
        print(f"[Jumbo] Claim failed: {e}")

        # 📸 error screenshot
        screenshot = "jumbo_claim_error.png"
        driver.save_screenshot(screenshot)

        await channel.send("Jumbo Daily Bonus Unavailable.",file=discord.File(screenshot))

        os.remove(screenshot)