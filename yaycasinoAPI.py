# Drake Hooks + WaterTrooper
# Casino Claim 2
# YayCasino API (SeleniumBase UC) — modeled after Zula flow
# Exposes: async def yaycasino_uc(ctx, channel)

import os
import re
import tempfile
from urllib.parse import urlsplit

import discord
from dotenv import load_dotenv
from casino_credentials import read_login
from seleniumbase import SB
from balance_gatherer import balance_browser, checkpoint_wallet, record_yay_claim_countdown

load_dotenv()

# Expect "email:password" in YAYCASINO

# ───────────────────────────────────────────────────────────
# Constants
# ───────────────────────────────────────────────────────────
LOGIN_URL = "https://www.yaycasino.com/login"
LOBBY_URL = "https://www.yaycasino.com/lobby"

YAY_HOSTS = frozenset({"yaycasino.com", "www.yaycasino.com"})

# Auth fields
EMAIL_ID = "emailAddress"
PASSWORD_ID = "password"

# Buttons / XPaths
LOGIN_BTN_XPATH = "/html/body/div[1]/div[2]/div[1]/div[2]/div/div/div[1]/form/div[5]/button"
COIN_STORE_BTN_XPATH = "/html/body/div[1]/div[2]/main/div[1]/div/nav/div[2]/button"
COLLECT_BTN_XPATH = "/html/body/div[5]/div/div[1]/div/div/div[2]/div[1]/div[2]/div[1]/div/div[5]/button[1]"
COMMON_POPUP_CLOSE_XPATH = "/html/body/div[1]/div[1]/div/div/div[1]/button"

COUNTDOWN_XPATH = "/html/body/div[6]/div/div[1]/div/div/div[2]/div[3]/div[2]/div[1]/div[1]/div"


# ───────────────────────────────────────────────────────────
# YAY Casino Helpers
# ───────────────────────────────────────────────────────────
async def _send_post_claim(
    sb: SB,
    channel: discord.abc.Messageable,
    path: str,
    caption: str
):
    """Only used on successful claim to avoid screenshot spam."""
    try:
        sb.save_screenshot(path)
        await channel.send(caption, file=discord.File(path))
    finally:
        try:
            if os.path.exists(path):
                os.remove(path)
        except Exception:
            pass


async def _send_status_shot(
    sb: SB,
    channel: discord.abc.Messageable,
    caption: str,
    prefix: str
):
    """
    One-off screenshot for 'unavailable' or 'error' states.
    Creates a temp file, attaches it, and cleans up.
    """
    fd, tmp_path = tempfile.mkstemp(
        prefix=f"{prefix}_",
        suffix=".png",
        dir="/tmp"
    )
    os.close(fd)

    try:
        sb.save_screenshot(tmp_path)
        await channel.send(caption, file=discord.File(tmp_path))
    except Exception:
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


def _force_click_xpath(
    sb: SB,
    xpath: str,
    timeout: float = 12
) -> bool:
    """Robust click chain for stubborn elements."""
    try:
        sb.wait_for_element_visible(xpath, timeout=timeout)
    except Exception:
        return False

    try:
        sb.scroll_to(xpath)
    except Exception:
        pass

    for mode in ("click", "slow", "js", "directjs"):
        try:
            if mode == "click":
                sb.click_xpath(xpath, timeout=2)
            elif mode == "slow":
                sb.slow_click(xpath)
            elif mode == "js":
                sb.js_click(xpath)
            else:
                el = sb.find_element(xpath)
                sb.execute_script("arguments[0].click();", el)

            return True

        except Exception:
            continue

    return False


def _try_click_any(sb: SB, xpaths, timeout_each=10) -> bool:
    for xp in xpaths:
        if _force_click_xpath(sb, xp, timeout=timeout_each):
            return True

    return False


def _close_popups_flexible(sb: SB):
    """
    Close common/lobby popups. Supports 0/1/2 layered popups
    gracefully. Mirrors the flexible approach used in zulaAPI.
    """
    popup_xpaths = [
        COMMON_POPUP_CLOSE_XPATH,
        "/html/body/div[4]/div/div[1]/div/div/button",
        "/html/body/div[5]/div/div[1]/div/div/button",
        "//button[contains(.,'Close') or contains(.,'Dismiss') or contains(.,'Got it')]",
        "//div[contains(@class,'modal')]//button[@aria-label='Close']",
        "//div[contains(@class,'modal')]//button[contains(@class,'close')]",
    ]

    closed = 0

    for _ in range(3):
        if _try_click_any(sb, popup_xpaths, timeout_each=6):
            closed += 1
            sb.wait(0.5)
        else:
            break

    if closed:
        print(f"[YayCasino] Closed {closed} popup(s) pre-claim.")

    try:
        sb.press_keys("body", "ESCAPE")
    except Exception:
        pass


# ───────────────────────────────────────────────────────────
# Scoped Daily Bonus Countdown Logic
# ───────────────────────────────────────────────────────────

# The clock is a sibling of the daily reward tile,
# not its child.

_DAILY_TIMER_SCAN = r"""
const norm = s => (s || '').replace(/\s+/g, ' ').trim();

const visible = e => !!(
    e &&
    e.getClientRects().length &&
    !e.closest('[hidden], [inert], [aria-hidden="true"]') &&
    e.checkVisibility({
        checkOpacity: true,
        checkVisibilityCSS: true
    })
);

const all = (root, q) =>
    [...root.querySelectorAll(q)].filter(visible);

const names = 'h1,h2,h3,h4,h5,h6,[role="heading"],p,span,div';

const controls =
    'button, [role="button"], input[type="button"], input[type="submit"]';

const label = e =>
    norm(e.getAttribute('aria-label') || e.innerText || e.value);

const wrapper =
    '.daily-bonus-box-wrap, [data-sentry-component="DailyBonusBox"]';

const timerSelector =
    '.daily-bonus-rolling-timers .countdown-timer, ' +
    '.countdown-timer, [data-sentry-component="CountdownTimer"]';

const clockText = /^unlocks in(?:\s|(?=\d))/i;

const incompatible =
    /\b(?:google (?:connect|grab)|checkout|buy now|special offer|free spins)\b/i;

const candidates = new Map();

const add = (element, score) => {
    if (!visible(element)) return;

    const value = norm(element.innerText);

    if (!clockText.test(value) || value.length > 70) return;

    const wrapped = element.closest(wrapper);
    const base = wrapped || element.parentElement;

    for (
        let root = base, i = 0;
        root && i < 5 && root !== document.body;
        root = wrapped ? null : root.parentElement, i++
    ) {
        const valueInRoot = norm(root.innerText);

        if (
            valueInRoot.length > 650 ||
            incompatible.test(valueInRoot)
        ) break;

        if (
            !all(root, names).some(
                e => /^daily bonus$/i.test(norm(e.innerText))
            )
        ) continue;

        const collect = all(root, controls).filter(e =>
            /^(?:(?:collect|claim)(?: now| daily bonus)?|(?:already )?(?:collected|claimed))$/i.test(label(e))
        );

        if (collect.length !== 1) continue;

        const button = collect[0];

        const locked =
            button.closest(':disabled, [aria-disabled="true"], [disabled]') ||
            /^(?:already )?(?:collected|claimed)$/i.test(label(button));

        if (!locked) break;

        candidates.set(element, {
            value,
            score: score + (wrapped ? 20 : 0)
        });

        break;
    }
};

for (const element of all(document, timerSelector)) {
    add(
        element,
        element.closest('.daily-bonus-rolling-timers') ? 30 : 20
    );
}

const fallback = document.evaluate(
    arguments[0],
    document,
    null,
    XPathResult.FIRST_ORDERED_NODE_TYPE,
    null
).singleNodeValue;

if (fallback && !candidates.has(fallback)) {
    add(fallback, 10);
}

const rows = [...candidates.values()];
const top = Math.max(...rows.map(row => row.score));

return [
    ...new Set(
        rows
            .filter(row => row.score === top)
            .map(row => row.value)
    )
];
"""


_CLOCK_UNITS = re.compile(
    r"unlocks\s+in\s*(?:(\d{1,3})\s*h\s*)?"
    r"(?:(\d{1,2})\s*m\s*)?"
    r"(?:(\d{1,2})\s*s\s*)?",
    re.IGNORECASE,
)

_CLOCK_COLON = re.compile(
    r"unlocks\s+in\s*(\d{1,3}):(\d{2}):(\d{2})",
    re.IGNORECASE,
)


def _format_daily_countdown(value):
    """Normalize the countdown into HH:MM:SS format."""
    if not isinstance(value, str):
        return None

    match = (
        _CLOCK_COLON.fullmatch(value.strip())
        or _CLOCK_UNITS.fullmatch(value.strip())
    )

    if not match or not any(match.groups()):
        return None

    h, m, sec = (int(part or 0) for part in match.groups())

    if m >= 60 or sec >= 60 or h + m + sec == 0:
        return None

    return f"{h:02d}:{m:02d}:{sec:02d}"


def _require_yay_origin(sb: SB):
    """Ensure countdown observation stays on YayCasino."""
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
        raise RuntimeError("Unexpected YayCasino navigation.")


def _read_daily_countdown(sb: SB):
    """
    Read only a countdown associated with a locked Daily Bonus.
    Ignore unrelated reward timers and ambiguous matches.
    """
    _require_yay_origin(sb)

    try:
        raw = sb.execute_script(
            _DAILY_TIMER_SCAN,
            COUNTDOWN_XPATH
        )
    except Exception as error:
        _require_yay_origin(sb)

        print(
            "[YayCasino] Countdown observation failed: "
            f"{type(error).__name__}"
        )

        return None

    _require_yay_origin(sb)

    if not isinstance(raw, list) or len(raw) != 1:
        return None

    return _format_daily_countdown(raw[0])


# ───────────────────────────────────────────────────────────
# Main UC-based flow (Zula-style)
# ───────────────────────────────────────────────────────────
def _record_post_claim_countdown(sb: SB):
    """Store the new locked timer privately without a follow-up Discord message."""
    for attempt in range(3):
        try:
            remaining = _read_daily_countdown(sb)
            if remaining:
                record_yay_claim_countdown(remaining)
                return
            if attempt < 2:
                sb.wait(0.35)
        except Exception as error:
            print("[YayCasino] Post-claim countdown observation skipped: "
                  f"{type(error).__name__}")
            return


async def yaycasino_uc(ctx, channel: discord.abc.Messageable):
    """
    YayCasino via SeleniumBase (uc=True).

    - Sends exactly one screenshot on successful claim.
    - Sends countdown without a screenshot when Daily Bonus
      is locked and a valid countdown is detected.
    - After a claim, a newly observed countdown goes to the dashboard only.
    - On unavailable/auth fail, sends one concise status line
      with a one-off screenshot.
    """

    await channel.send("Launching **YayCasino** (UC)…")

    credentials = read_login("YAYCASINO")
    if ":" not in credentials:
        await channel.send(
            "❌ Missing `YAYCASINO` as 'email:password' in your .env."
        )
        return

    username, password = credentials.split(":", 1)

    try:
        with balance_browser(SB(uc=True, headed=True), "yaycasino") as sb:

            # 1) Login
            sb.uc_open_with_reconnect(LOGIN_URL, 4)
            sb.wait_for_ready_state_complete()

            print("[YayCasino] Login page loaded.")

            try:
                sb.type(f"input[id='{EMAIL_ID}']", username)
                sb.wait(5)

                sb.type(f"input[id='{PASSWORD_ID}']", password)

                try:
                    sb.wait(5)
                    sb.uc_gui_click_captcha()
                    sb.wait(5)
                except Exception:
                    pass

            except Exception as e:
                print(
                    f"[YayCasino][ERROR] Login fields not found: {e}"
                )

                await _send_status_shot(
                    sb,
                    channel,
                    "YayCasino: countdown not available (or auth failed).",
                    "yaycasino_unavailable"
                )
                return

            # Submit login
            # Enter on password; fallback to explicit button

            submitted = False

            try:
                sb.press_keys(
                    f"input[id='{PASSWORD_ID}']",
                    "\n"
                )
                submitted = True

            except Exception:
                pass

            if not submitted:
                submitted = _try_click_any(
                    sb,
                    [
                        LOGIN_BTN_XPATH,
                        "//button[@type='submit']"
                    ],
                    timeout_each=10
                )

            if not submitted:
                print("[YayCasino][ERROR] Could not submit login.")

                await _send_status_shot(
                    sb,
                    channel,
                    "[YayCasino] Bonus Unavailable (or auth failed).",
                    "yaycasino_unavailable"
                )
                return

            # 2) Post login settle breaking Yay Casino
            # claim function, so commented out for now.

            # sb.wait(8)
            # sb.refresh_page()
            # sb.wait_for_ready_state_complete()
            # print("[YayCasino] Post-login refresh complete (lobby expected).")

            # (Optional) Force open lobby URL
            # try:
            #     sb.open(LOBBY_URL)
            #     sb.wait_for_ready_state_complete()
            # except Exception:
            #     pass

            # 3) Close popups
            _close_popups_flexible(sb)
            # The scanner itself must verify the signed-in wallet surface.
            checkpoint_wallet("yaycasino", sb)

            # 4) Open Rewards / Get Coins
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

                await _send_status_shot(
                    sb,
                    channel,
                    "Rewards/Coins button not found.",
                    "yaycasino_unavailable"
                )
                return

            # Allow rewards modal to render fully
            sb.wait(10)

            print(
                "[YayCasino] Rewards modal should be open (proceeding)."
            )

            # ───────────────────────────────────────────────
            # 5) Check Scoped Daily Bonus Countdown
            # ───────────────────────────────────────────────

            countdown = _read_daily_countdown(sb)

            if countdown:
                print(
                    f"[YayCasino] Next Daily Bonus in: {countdown}"
                )

                await channel.send(
                    f"Next Yay Casino Bonus Available in: {countdown}"
                )

                return

            # ───────────────────────────────────────────────
            # 6) Original Collect / Claim Logic
            # ───────────────────────────────────────────────

            collected = _try_click_any(
                sb,
                [
                    COLLECT_BTN_XPATH,
                    "//button[contains(.,'Collect') and not(@disabled)]",
                    "//button[.//span[contains(.,'Collect')] and not(@disabled)]",
                    "//button[contains(.,'Claim') and not(@disabled)]",
                ],
                timeout_each=12,
            )

            if collected:
                sb.wait(3)

                try:
                    await _send_post_claim(
                        sb,
                        channel,
                        "yaycasino_claimed.png",
                        "Yay Casino Daily Bonus Claimed!"
                    )
                    print("[YayCasino] Claimed successfully.")
                finally:
                    _record_post_claim_countdown(sb)
                    # balance_browser reads the same session on exit, after
                    # the claim and the original Discord success screenshot.

            else:
                print(
                    "[YayCasino] No claim available (likely already claimed)."
                )

                await _send_status_shot(
                    sb,
                    channel,
                    "[YayCasino] Bonus Unavailable (or auth failed).",
                    "yaycasino_unavailable"
                )

    except Exception as e:
        print(
            f"[YayCasino][ERROR] Exception during automation: {e}"
        )

        try:
            with SB(uc=True, headed=True) as sb_fallback:
                await _send_status_shot(
                    sb_fallback,
                    channel,
                    "[YayCasino] Bonus Unavailable (or auth failed).",
                    "yaycasino_error"
                )

        except Exception:
            await channel.send(
                "[YayCasino] Bonus Unavailable (or auth failed)."
            )
