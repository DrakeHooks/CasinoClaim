# Drake Hooks + WaterTrooper
# Casino Claim 3
# American Luck API — SeleniumBase
#
# Discord output policy:
# - Send the single Launching message.
# - Send one final standardized status with its screenshot.
# - Print detailed diagnostics to the console only.
#
# Behavior:
# 1. Logs in.
# 2. Clears the cookie/privacy panel.
# 3. Detects "YOUR DAILY BONUS IS READY!".
# 4. Clicks "GO TO COIN STORE" inside that popup.
# 5. If that fails, closes blocking popups and clicks GET COINS.
# 6. Finds the card titled exactly "Daily Bonus".
# 7. Clicks Collect only inside that card.
#
# It will not click:
# - Google Grab
# - Connect with Google
# - More Coins
# - Purchase buttons
# - A random global Collect button

from time import monotonic
from typing import List, Optional
from urllib.parse import urlsplit

import discord
from dotenv import load_dotenv
from americanluck_dom import AMERICANLUCK_DOM
from americanluck_evidence import Evidence, first_party
from casino_credentials import read_login
from seleniumbase import SB
from site_access import observe_site_access
from balance_gatherer import _PAGE_GUARD, balance_browser, checkpoint_wallet
from claim_state import accept_cookie_banner, reward_success_signatures, wait_for_daily_confirmation
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webelement import WebElement
from selenium.common.exceptions import (
    ElementClickInterceptedException,
    ElementNotInteractableException,
    StaleElementReferenceException,
    TimeoutException,
    WebDriverException,
)


# ─────────────────────────────────────────────────────────────
# Configuration
# ─────────────────────────────────────────────────────────────

load_dotenv()

LOGIN_URL = "https://americanluck.com/login"

LOBBY_URL = "https://americanluck.com/lobby"
CLAIMED = "American Luck Daily Bonus Claimed!"
UNAVAILABLE = "American Luck Daily Bonus Unavailable."
UNVERIFIED = "American Luck Daily Bonus Unverified."
LOGIN_FAILED = "American Luck Login Failed."
REWARD_CARD_CSS = "div.free-reward-card"
REWARD_CARD_TITLE_CSS = ".free-reward-card__title"

CLAIMED_MARKERS = (
    "already claimed",
    "bonus is claimed",
    "daily bonus claimed",
    "today's bonus is claimed",
    "todays bonus is claimed",
)


def _norm(value: str) -> str:
    return " ".join((value or "").lower().split())


def _safe_text(sb: SB, element: WebElement) -> str:
    try:
        text = element.text
        if text:
            return text
    except Exception:
        pass

    try:
        return (
            sb.execute_script(
                """
                return arguments[0].innerText ||
                       arguments[0].textContent ||
                       '';
                """,
                element,
            )
            or ""
        )
    except Exception:
        return ""


def _is_visible(element: WebElement) -> bool:
    try:
        return element.is_displayed()
    except Exception:
        return False


def _is_enabled(element: WebElement) -> bool:
    try:
        return element.is_enabled()
    except Exception:
        return False


def _is_disabled(element: WebElement) -> bool:
    try:
        if element.get_attribute("disabled") is not None:
            return True

        if _norm(element.get_attribute("aria-disabled") or "") == "true":
            return True

        classes = _norm(element.get_attribute("class") or "")
        if "disabled" in classes:
            return True
    except Exception:
        pass

    return False


def _find_css(sb: SB, css: str) -> List[WebElement]:
    try:
        return sb.driver.find_elements(By.CSS_SELECTOR, css)
    except Exception:
        return []



def _probe(sb, stage, *args):
    if not first_party(sb.get_current_url()):
        raise RuntimeError("Left American Luck")
    result = sb.execute_script(AMERICANLUCK_DOM, stage, *args)
    if isinstance(result, dict) and result.get("blocked"):
        raise RuntimeError("Protected page")
    return result


def _click(button):
    if button is None:
        return False
    try:
        button.click()
        return True
    except (ElementClickInterceptedException, StaleElementReferenceException):
        return False


def _open_coin_store(sb):
    # Re-read after each transition. A promo can appear over an open store.
    opens = quiet = 0
    for step in range(32):
        state = _probe(sb, "navigate") or {}
        if state.get("popup") is not None:
            _click(state["popup"])
            quiet = 0
        elif state.get("store"):
            return True
        elif step in (0, 8, 20) and accept_cookie_banner(sb, passes=1):
            quiet = 0
        elif state.get("open") is not None:
            quiet += 1
            if opens < 2 and (not opens or quiet >= 5) and _click(state["open"]):
                opens += 1
                quiet = 0
        else:
            quiet = 0
        sb.wait(0.5)
    return False


def _scroll_store_to_rewards(sb: SB) -> None:
    try:
        sb.execute_script(
            """
            const dialog =
                document.querySelector('.free-coin-dialog') ||
                document.querySelector('.dialog-container');

            const rewardTitle = [...document.querySelectorAll('h2,h3')]
                .find(el =>
                    /claim free rewards/i.test(
                        el.innerText || el.textContent || ''
                    )
                );

            if (rewardTitle) {
                rewardTitle.scrollIntoView({
                    block: 'center',
                    inline: 'center'
                });
            }

            if (dialog) {
                const scrollContainers = [
                    dialog,
                    ...dialog.querySelectorAll(
                        "[class*='scroll'], [style*='overflow']"
                    )
                ];

                for (const container of scrollContainers) {
                    if (container.scrollHeight > container.clientHeight) {
                        container.scrollTop = container.scrollHeight;
                    }
                }
            }
            """
        )
        sb.wait(1)
    except Exception:
        pass


def _reward_card_title(
    sb: SB,
    card: WebElement,
) -> str:
    try:
        title = card.find_element(By.CSS_SELECTOR, REWARD_CARD_TITLE_CSS)
        return _norm(_safe_text(sb, title))
    except Exception:
        pass

    # Class fallback if title class changes.
    try:
        headings = card.find_elements(By.XPATH, ".//h1 | .//h2 | .//h3 | .//h4")

        for heading in headings:
            text = _norm(_safe_text(sb, heading))
            if text:
                return text
    except Exception:
        pass

    return ""


def _daily_bonus_card(sb):
    cards = [
        card for card in _find_css(sb, REWARD_CARD_CSS)
        if _is_visible(card) and _reward_card_title(sb, card) == "daily bonus"
    ]
    return cards[0] if len(cards) == 1 else None


def _collect_button_inside_card(
    sb: SB,
    card: WebElement,
) -> Optional[WebElement]:
    try:
        buttons = card.find_elements(By.TAG_NAME, "button")
    except Exception:
        buttons = []

    for button in buttons:
        try:
            if not _is_visible(button):
                continue

            if not _is_enabled(button) or _is_disabled(button):
                continue

            text = _norm(_safe_text(sb, button))

            # Exact Collect only.
            if text != "collect":
                continue

            return button
        except StaleElementReferenceException:
            continue
        except Exception:
            continue

    return None


def _appears_already_claimed(sb: SB) -> bool:
    card = _daily_bonus_card(sb)
    if card is None:
        return False
    text = _norm(_safe_text(sb, card))
    return any(marker in text for marker in CLAIMED_MARKERS + (
        "come back tomorrow", "see you tomorrow", "daily bonus unavailable",
        "next daily bonus", "available in",
    )) and _collect_button_inside_card(sb, card) is None


def _retry_login_cookie(sb, attempt):
    # The consent panel can reappear after hydration or intercept submit.
    # Only retry the existing consent handler on the first-party login page.
    if attempt not in (2, 7, 14):
        return False
    url = sb.get_current_url()
    if first_party(url) and url.split("?", 1)[0].split("#", 1)[0].rstrip("/").endswith("/login"):
        return accept_cookie_banner(sb, passes=1)
    return False


_STARTUP_TRANSIENT_ERRORS = (
    "ERR_CONNECTION_TIMED_OUT", "ERR_CONNECTION_CLOSED", "ERR_CONNECTION_RESET",
    "ERR_NAME_NOT_RESOLVED", "ERR_NETWORK_CHANGED",
)


def _navigate_to_native_login(sb):
    """Keep startup and form interaction on the same connected WebDriver."""
    driver = sb.driver
    driver.set_page_load_timeout(14)
    for attempt in range(2):
        print(f"[American Luck] Opening the native login page (attempt {attempt + 1}).")
        retryable = False
        try:
            # SeleniumBase.open() may change transport in UC mode; keep
            # navigation, classification and credential input on WebDriver.
            driver.get(LOGIN_URL)
        except TimeoutException:
            retryable = True
        except WebDriverException as exc:
            msg = (exc.msg or "").upper()
            if not any(signal in msg for signal in _STARTUP_TRANSIENT_ERRORS):
                return "browser navigation failed"
            retryable = True

        try:
            url = driver.current_url
        except WebDriverException:
            return "browser session became unavailable before login"
        if first_party(url):
            gate = observe_site_access(driver)
            if gate:
                return gate
            if _on_login_page(sb):
                return "login"
            # A previously authenticated site can send the browser straight to
            # its lobby. The caller still checks the lobby before touching it.
            if urlsplit(url).path.rstrip("/") in {urlsplit(LOBBY_URL).path, "", "/casino"}:
                return "lobby"
            return "American Luck opened an unexpected sign-in page"
        # Never retry over access or sign-in redirects to another host. The
        # only retry is a read-only GET after a blank/native network error.
        if url not in {"about:blank", "data:,", "chrome-error://chromewebdata/"}:
            return "American Luck opened an unexpected sign-in page"
        if not retryable or attempt:
            return "the American Luck login page did not load"
        sb.wait(0.6)
    return "the American Luck login page did not load"


def _on_login_page(sb: SB) -> bool:
    try:
        url = sb.get_current_url()
        return first_party(url) and urlsplit(url).path.rstrip("/").lower() == "/login"
    except (WebDriverException, ValueError, TypeError):
        return False


def _email_login(sb: SB, username: str, password: str, timeout: float = 16) -> str:
    """Use only the native credential form, including after a React re-render."""
    deadline = monotonic() + timeout
    driver = sb.driver
    attempt = 0
    while True:
        changed = False
        if not _on_login_page(sb):
            return "unexpected sign-in page"
        access = observe_site_access(driver)
        if access:
            return access
        try:
            surface = driver.execute_script(AMERICANLUCK_DOM, "form")
            if surface and surface.get("blocked"):
                return "protected sign-in page"
            if surface:
                fields = ((surface["email"], username), (surface["password"], password))
                for field, expected in fields:
                    if field.get_property("value") == expected:
                        continue
                    if not _on_login_page(sb) or observe_site_access(driver):
                        return "sign-in page changed while filling"
                    field.clear()
                    field.send_keys(expected)
                    changed = True
                if surface["ready"] and not changed:
                    # Re-scan on the next iteration whenever field updates can
                    # replace or enable the button. Never fall back to OAuth.
                    if not _on_login_page(sb) or observe_site_access(driver):
                        return "sign-in page changed before submit"
                    surface["submit"].click()
                    return "submitted"
        except (ElementClickInterceptedException, ElementNotInteractableException, StaleElementReferenceException):
            if monotonic() >= deadline:
                return "native sign-in form was obscured or replaced"
        if monotonic() >= deadline:
            return "no enabled, unambiguous native sign-in button"
        _retry_login_cookie(sb, attempt)
        attempt += 1
        sb.wait(0.25)


def _wait_for_lobby(sb, timeout=24):
    deadline = monotonic() + timeout
    while True:
        if not first_party(sb.get_current_url()):
            return "sign-in left American Luck"
        access = observe_site_access(sb.driver)
        if access:
            return access
        if not _on_login_page(sb) and _probe(sb, "signed-in") is True:
            return "authenticated"
        if monotonic() >= deadline:
            return "native sign-in did not reach the lobby"
        sb.wait(0.5)


def _sign_in(sb, username, password, evidence):
    landing = _navigate_to_native_login(sb)
    if landing not in {"login", "lobby"}:
        return landing
    evidence.checkpoint(sb)
    if landing == "login":
        accept_cookie_banner(sb, passes=2)
        result = _email_login(sb, username, password)
        if result != "submitted":
            return result
    return _wait_for_lobby(sb)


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


def _teach_receipt_probe(sb):
    try:
        observed = sb.execute_script(_TEACH_RECEIPT_DOM, "americanluck.com")
    except Exception:
        return None
    if not isinstance(observed, list):
        return None
    if not observed:
        return False
    return True if observed == ["daily-receipt"] else None


def _teach_after_no_legacy_dispatch(sb):
    try:
        from teach_claim_fallback import fallback_available, fallback_collect
        if not fallback_available(sb, "americanluck"):
            return None
        page = _probe(sb, "navigate")
        if (not isinstance(page, dict) or page.get("store") is not True
                or page.get("popup") is not None or _probe(sb, "signed-in") is not True
                or _daily_bonus_card(sb) is None or _appears_already_claimed(sb)
                or _teach_receipt_probe(sb) is not False):
            return None
    except Exception:
        return None
    try:
        outcome = fallback_collect(sb, "americanluck", verify_receipt=lambda: _teach_receipt_probe(sb))
    except Exception:
        return "unverified"
    return outcome if outcome in (None, "claimed") else "unverified"


def _run(sb, username, password, evidence):
    result = _sign_in(sb, username, password, evidence)
    if result != "authenticated":
        return LOGIN_FAILED, f"Sign-in stopped: {result.replace('_', ' ')}."
    print("[American Luck] Signed in.")
    evidence.checkpoint(sb)
    try:
        checkpoint_wallet("americanluck", sb)
    except Exception as error:
        print(f"[American Luck] Wallet unavailable ({type(error).__name__}).")
    if not _open_coin_store(sb):
        return UNVERIFIED, "Could not reach the Coin Store."

    _scroll_store_to_rewards(sb)
    possible_dispatch = False
    for _ in range(12):
        state = _probe(sb, "navigate") or {}
        if state.get("popup") is not None:
            _click(state["popup"])
        elif state.get("store"):
            if _appears_already_claimed(sb):
                return UNAVAILABLE, "Daily Bonus is locked."
            card = _daily_bonus_card(sb)
            button = _collect_button_inside_card(sb, card) if card is not None else None
            if button is not None:
                sb.execute_script("arguments[0].scrollIntoView({block:'center'})", button)
                evidence.checkpoint(sb)
                before = reward_success_signatures(sb, allow_congratulations=True)
                can_dispatch = _probe(sb, "collect", button) is True
                if can_dispatch:
                    possible_dispatch = True
                if can_dispatch and _click(button):
                    if wait_for_daily_confirmation(
                        sb, before, lambda: _appears_already_claimed(sb),
                        allow_congratulations=True,
                    ):
                        return CLAIMED, "Daily Bonus confirmed."
                    return UNVERIFIED, "Collect clicked once without confirmation."
        sb.wait(0.5)
    if not possible_dispatch:
        fallback = _teach_after_no_legacy_dispatch(sb)
        if fallback == "claimed":
            return CLAIMED, "Teach fallback verified the free Daily Bonus receipt."
        if fallback == "unverified":
            return UNVERIFIED, "Teach fallback did not verify a claim. No fallback repeat attempted."
    return UNVERIFIED, "No reachable Daily Bonus Collect button."


async def americanluck_uc(ctx, channel: discord.abc.Messageable) -> None:
    await channel.send("Launching **American Luck**…")
    evidence = Evidence()
    status, reason, image = UNVERIFIED, "The browser did not start.", None
    try:
        username, sep, password = (read_login("AMERICANLUCK") or "").partition(":")
        if not sep or not username.strip() or not password or any(
            c in username + password for c in "\r\n"
        ):
            status, reason = LOGIN_FAILED, "Check the saved American Luck credentials."
        else:
            with balance_browser(
                SB(browser="chrome", uc=False, headed=True, page_load_strategy="eager"),
                "americanluck",
            ) as sb:
                try:
                    status, reason = _run(sb, username, password, evidence)
                except Exception as error:
                    reason = f"The browser run stopped ({type(error).__name__})."
                finally:
                    image = evidence.final_frame(sb)
    except Exception as error:
        print(f"[American Luck] Browser error ({type(error).__name__}).")
    await evidence.send(channel, status, reason, current=image)
