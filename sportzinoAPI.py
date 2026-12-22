# Drake Hooks + WaterTrooper
# Casino Claim 3
# Sportzino API (SeleniumBase UC)
# Simple login, intelligent Progressive Daily Bonus candidacy, and verified claiming.

import io
import re
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, Iterable, Optional, Sequence, Tuple
from urllib.parse import urlsplit
from uuid import uuid4

import discord
from dotenv import load_dotenv
from casino_credentials import read_login
from seleniumbase import SB
from balance_gatherer import balance_browser, capture_sportzino_header, checkpoint_wallet, emit_casino_event
from sportzino_rewards import REWARDS_DOM
from teach_capture import observe as observe_teach
from teach_hooks import teach_run_id

load_dotenv()

# Expect "email:password" in SPORTZINO

LOGIN_URL = "https://sportzino.com/login"
HOME_URL = "https://sportzino.com/"

EMAIL_LOCATORS: Tuple[str, ...] = (
    # Exact current Sportzino login field from the supplied DevTools markup.
    "#emailAddress",
    "input#emailAddress",
    "input[data-testid='login-email-input']",
    "input[name='username']",
    "input[autocomplete='username']",
    "input[placeholder='@email']",
    "input[type='email']",
    # Absolute XPath is retained only as a final fallback.
    "/html/body/div[1]/div/main/div/div[3]/div/form/div[1]/div/input",
)

PASSWORD_LOCATORS: Tuple[str, ...] = (
    # Exact current Sportzino login field from the supplied DevTools markup.
    "#password",
    "input#password",
    "input[data-testid='login-password-input']",
    "input[name='password']",
    "input[autocomplete='current-password']",
    "input[type='password']",
    # Absolute XPath is retained only as a final fallback.
    "/html/body/div[1]/div/main/div/div[3]/div/form/div[2]/div/input",
)

SUBMIT_LOCATORS: Tuple[str, ...] = (
    # Scope the click to the actual login form so another page button cannot win.
    "form.login-form .login-form-login-button-container button",
    ".login-form-login-button-container button",
    "form.login-form button[type='submit']",
    "form.login-form button[data-testid='login-submit-button']",
    "button[data-testid='login-submit-button']",
    "//form[contains(@class,'login-form')]//button[normalize-space()='Log In']",
    "//form[contains(@class,'login-form')]//button[contains(translate(normalize-space(.), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), 'log in')]",
)

COOKIE_ACCEPT_LOCATORS: Tuple[str, ...] = (
    "#onetrust-accept-btn-handler",
    "button[data-testid='cookie-accept-all']",
    "button[data-testid='accept-all-cookies']",
    "button[aria-label*='Accept All']",
    "button[aria-label*='accept all']",
    "//button[normalize-space()='Accept All']",
    "//button[normalize-space()='Allow All']",
    "//button[normalize-space()='Accept Cookies']",
    "//button[normalize-space()='I Agree']",
    "//button[normalize-space()='Agree']",
    "//button[contains(translate(normalize-space(.), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), 'accept all')]",
    "//button[contains(translate(normalize-space(.), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ', 'abcdefghijklmnopqrstuvwxyz'), 'allow all')]",
)


CLAIMED_MARKERS: Tuple[str, ...] = (
    "TODAY'S BONUS IS CLAIMED",
    "TODAYS BONUS IS CLAIMED",
    "TODAY’S BONUS IS CLAIMED",
    "DAILY BONUS CLAIMED",
    "BONUS IS CLAIMED",
    "ALREADY CLAIMED",
)

LOGIN_ERROR_MARKERS: Tuple[str, ...] = (
    "INVALID EMAIL",
    "INVALID PASSWORD",
    "INVALID CREDENTIALS",
    "EMAIL OR PASSWORD",
    "INCORRECT PASSWORD",
    "ACCOUNT NOT FOUND",
    "PLEASE COMPLETE THE CAPTCHA",
    "CAPTCHA IS REQUIRED",
    "SOMETHING WENT WRONG",
    "TOO MANY ATTEMPTS",
)

CHECKOUT_MARKERS: Tuple[str, ...] = (
    "CHECKOUT",
    "ORDER SUMMARY",
    "PAYMENT METHOD",
    "TOTAL AMOUNT TO PAY",
    "CREDIT/DEBIT",
    "PAY USING",
)


# ───────────────────────────────────────────────────────────
# Generic helpers
# ───────────────────────────────────────────────────────────

def _norm(value: Any) -> str:
    value = "" if value is None else str(value)
    value = value.replace("\xa0", " ").replace("’", "'").replace("`", "'")
    return re.sub(r"\s+", " ", value).strip()


def _up(value: Any) -> str:
    return _norm(value).upper()


def _contains_any(text: Any, markers: Iterable[str]) -> bool:
    upper = _up(text)
    return any(marker in upper for marker in markers)


def _first_marker(text: Any, markers: Iterable[str]) -> str:
    upper = _up(text)
    for marker in markers:
        if marker in upper:
            return marker
    return ""


def _short(text: Any, limit: int = 180) -> str:
    text = _norm(text)
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _safe_js(sb: SB, script: str, *args, default=None):
    try:
        return sb.execute_script(script, *args)
    except Exception as exc:
        print(f"[Sportzino][JS WARN] {exc}")
        return default


def _page_snapshot(sb: SB) -> Dict[str, str]:
    data = _safe_js(
        sb,
        """
        const visible = (el) => {
            if (!el) return false;
            const style = window.getComputedStyle(el);
            const rect = el.getBoundingClientRect();
            return style.display !== 'none'
                && style.visibility !== 'hidden'
                && style.opacity !== '0'
                && rect.width > 0
                && rect.height > 0;
        };

        const body = (document.body?.innerText || '').slice(0, 14000);
        const cues = Array.from(document.querySelectorAll(
            'header button,nav button,form input,[role="alert"],[role="status"],[aria-label],[placeholder]'
        )).slice(0,300).filter(visible).map(el=>[
            el.getAttribute('aria-label'),el.getAttribute('title'),
            el.getAttribute('placeholder'),el.getAttribute('data-testid')
        ].filter(Boolean).join(' ')).join(' ').slice(0,6000);
        const visibleText = body + ' ' + cues;

        return {
            url: window.location.href || '',
            title: document.title || '',
            body: document.body ? (document.body.innerText || document.body.textContent || '') : '',
            visibleText
        };
        """,
        default={},
    )

    if not isinstance(data, dict):
        return {"url": "", "title": "", "text": ""}

    return {
        "url": _norm(data.get("url", "")),
        "title": _norm(data.get("title", "")),
        "text": _norm(
            " ".join(
                [
                    data.get("title", ""),
                    data.get("visibleText", ""),
                ]
            )
        ),
    }


def _locator_visible(sb: SB, locator: str, timeout: float = 1.0) -> bool:
    try:
        sb.wait_for_element_visible(locator, timeout=timeout)
        return True
    except Exception:
        return False


def _first_visible_locator(
    sb: SB,
    locators: Sequence[str],
    timeout_each: float = 1.5,
) -> Optional[str]:
    for locator in locators:
        if _locator_visible(sb, locator, timeout=timeout_each):
            return locator
    return None


def _is_login_page(sb: SB) -> bool:
    snapshot = _page_snapshot(sb)
    url_upper = snapshot["url"].upper()

    email_visible = _first_visible_locator(sb, EMAIL_LOCATORS, timeout_each=0.2) is not None
    password_visible = _first_visible_locator(sb, PASSWORD_LOCATORS, timeout_each=0.2) is not None

    return (
        "/LOGIN" in url_upper
        or (email_visible and password_visible)
        or (
            "LOG IN WITH GOOGLE" in _up(snapshot["text"])
            and "PASSWORD" in _up(snapshot["text"])
        )
    )


def _is_authenticated(sb: SB) -> bool:
    snapshot = _page_snapshot(sb)
    upper = _up(snapshot["text"])
    url_upper = snapshot["url"].upper()

    # Visible login controls always override URL/text guesses.
    email_visible = _first_visible_locator(sb, EMAIL_LOCATORS, timeout_each=0.15) is not None
    password_visible = _first_visible_locator(sb, PASSWORD_LOCATORS, timeout_each=0.15) is not None
    if email_visible or password_visible:
        return False

    if any(
        token in url_upper
        for token in (
            "/LOGIN",
            "/AUTH/CALLBACK",
            "/CONNECT/AUTHORIZE",
            "/ERROR",
            "/ACCESSDENIED",
        )
    ):
        return False

    authenticated_markers = (
        "COIN STORE",
        "GET COINS",
        "REWARDS",
        "MY ACCOUNT",
        "LOG OUT",
        "LOGOUT",
        "WALLET",
    )

    if any(marker in upper for marker in authenticated_markers):
        return True

    # Sportzino normally redirects to the lobby after a successful login. A
    # non-login Sportzino URL with no visible login fields is therefore valid.
    return "SPORTZINO.COM" in url_upper and "/LOGIN" not in url_upper


# ───────────────────────────────────────────────────────────
# Screenshot helper
# ───────────────────────────────────────────────────────────

_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_STATUS_FIELDS = """
const sensitive = 'input, textarea, select, [contenteditable], [role="textbox"], iframe, frame, object, embed';
const fields = root => [
    ...root.querySelectorAll(sensitive),
    ...[...root.querySelectorAll('*')].flatMap(node => node.shadowRoot ? fields(node.shadowRoot) : []),
];
"""
_STATUS_MASK = _STATUS_FIELDS + """
// Stylesheet injection can be blocked by CSP. Set the element's CSSOM
// property instead, then check the computed result before capturing.
const token = arguments[0];
const hidden = fields(document).map(element => [
    element, element.style.getPropertyValue('opacity'), element.style.getPropertyPriority('opacity'),
]);
window[token] = { root: document.documentElement, hidden };
for (const [element] of hidden) element.style.setProperty('opacity', '0', 'important');
return true;
"""
_STATUS_MASK_ACTIVE = _STATUS_FIELDS + """
const state = window[arguments[0]];
return !!state && state.root === document.documentElement &&
    fields(document).every(element => getComputedStyle(element).opacity === '0');
"""
_STATUS_RESTORE = """
const token = arguments[0];
const state = window[token];
if (state) {
    for (const [element, value, priority] of state.hidden) {
        if (element.style.getPropertyValue('opacity') !== '0' ||
            element.style.getPropertyPriority('opacity') !== 'important') continue;
        if (value) element.style.setProperty('opacity', value, priority);
        else element.style.removeProperty('opacity');
    }
    delete window[token];
}
"""

def _on_screenshot_origin(sb: SB) -> bool:
    try:
        url = urlsplit(sb.get_current_url())
        protected = re.search(r"/(?:checkout|payments?|deposit|cashier|redeem|verify|verification|auth/callback|connect/authorize)(?:/|$)", url.path, re.I)
        return (url.scheme == "https" and url.hostname in {"sportzino.com", "www.sportzino.com"}
                and url.port in (None, 443) and url.username is None and url.password is None
                and not protected)
    except Exception:
        return False


def _valid_png(image):
    return isinstance(image, bytes) and len(image) > len(_PNG_SIGNATURE) and image.startswith(_PNG_SIGNATURE)


def _capture_status_png(sb: SB, *, still_valid=None):
    if not _on_screenshot_origin(sb):
        print("[Sportzino] Screenshot skipped: Sportzino page not confirmed")
        return None
    mask = "_ccSportzinoShot" + uuid4().hex

    def safe_frame():
        return (_on_screenshot_origin(sb) and sb.execute_script(_STATUS_MASK_ACTIVE, mask) is True
                and (still_valid is None or still_valid()))

    try:
        if sb.execute_script(_STATUS_MASK, mask) is not True or not safe_frame():
            print("[Sportzino] Screenshot skipped: page, redaction, or confirmation not verified")
            return None
        try:
            image = sb.driver.get_screenshot_as_png()
        except Exception as error:
            print(f"[Sportzino] WebDriver screenshot failed: {type(error).__name__}")
            image = None
        if not _valid_png(image):
            if not safe_frame():
                return None
            # SeleniumBase expects the filename and directory separately.
            with tempfile.TemporaryDirectory(prefix="sportzino-shot-") as folder:
                sb.save_screenshot("status.png", folder=folder)
                image = (Path(folder) / "status.png").read_bytes()

        if _valid_png(image) and safe_frame():
            return image
        print("[Sportzino] Screenshot discarded: invalid image or page/redaction changed during capture")
    except Exception as error:
        print(f"[Sportzino] Screenshot capture failed: {type(error).__name__}")
    finally:
        try:
            sb.execute_script(_STATUS_RESTORE, mask)
        except Exception:
            pass
    return None


async def _send_screenshot(
    sb: SB,
    channel: discord.abc.Messageable,
    caption: str,
    prefix: str,
    discord_message: Optional[str] = None,
    *,
    last_safe: Optional[bytes] = None,
    verified_frame: Optional[bytes] = None,
    capture_current: bool = True,
):
    """Send one concise status with a masked screenshot when available."""
    print(caption)
    status = discord_message or (
        "Sportzino Login Failed." if "login" in prefix or "session_lost" in prefix
        else "Sportzino Daily Bonus Unverified."
    )
    image = verified_frame or (_capture_status_png(sb) if capture_current else None)
    earlier = image is None and last_safe is not None
    if earlier:
        image = last_safe
    if image:
        with io.BytesIO(image) as payload:
            filename = f"{prefix}_earlier.png" if earlier else f"{prefix}.png"
            attachment = discord.File(payload, filename=filename)
            try:
                message = status + "\nScreenshot: earlier Sportzino screen." if earlier else status
                await channel.send(message, file=attachment)
            except discord.HTTPException as error:
                # Discord may reject attachments when the bot lacks Attach Files.
                print(f"[Sportzino] Discord screenshot upload rejected: HTTP {error.status}")
            else:
                return
            finally:
                attachment.close()
    if status in {"Sportzino Daily Bonus Unverified.", "Sportzino Login Failed.", "Sportzino Daily Bonus Claimed!"}:
        status += ("\nDiscord rejected the screenshot attachment." if image else
                   "\nNo safe Sportzino screenshot was available.")
    await channel.send(status)


class _StatusEvidence:
    """Keep only this run’s masked checkpoint and verified claim frame."""

    def __init__(self, sb, channel):
        self.sb, self.channel, self.last_safe = sb, channel, None
        self.login_in_progress = False
        self.verified_frame = None

    def checkpoint(self):
        self.last_safe = _capture_status_png(self.sb) or self.last_safe

    def record_confirmation(self, still_valid):
        self.verified_frame = _capture_status_png(self.sb, still_valid=still_valid)

    async def send(self, *args, **kwargs):
        frame = self.verified_frame if kwargs.get("discord_message") == "Sportzino Daily Bonus Claimed!" else None
        await _send_screenshot(self.sb, self.channel, *args, last_safe=self.last_safe, verified_frame=frame, **kwargs)
        event = {
            "Sportzino Daily Bonus Claimed!": "sport_rewards_claimed",
            "Sportzino Daily Bonus Unavailable.": "sport_rewards_unavailable",
        }.get(kwargs.get("discord_message"))
        if event:
            emit_casino_event(event, "sportzino")


# ───────────────────────────────────────────────────────────
# Click and typing helpers
# ───────────────────────────────────────────────────────────

def _force_click(sb: SB, locator: str, timeout: float = 8) -> bool:
    try:
        sb.wait_for_element_visible(locator, timeout=timeout)
    except Exception:
        return False

    try:
        sb.scroll_to(locator)
    except Exception:
        pass

    for mode in ("normal", "slow", "js", "directjs"):
        try:
            if mode == "normal":
                sb.click(locator, timeout=2)
            elif mode == "slow":
                sb.slow_click(locator)
            elif mode == "js":
                sb.js_click(locator)
            else:
                element = sb.find_element(locator)
                sb.execute_script("arguments[0].click();", element)
            return True
        except Exception:
            continue

    return False


def _try_click_any(sb: SB, locators: Sequence[str], timeout_each: float = 5) -> bool:
    for locator in locators:
        if locator and _force_click(sb, locator, timeout=timeout_each):
            return True
    return False


def _fill_input(
    sb: SB,
    locators: Sequence[str],
    value: str,
    field_name: str,
) -> Optional[str]:
    """Fill the first visible input without scrolling the page."""
    for locator in locators:
        try:
            sb.wait_for_element_visible(locator, timeout=4)
            element = sb.find_element(locator)

            # React/Sentry controlled inputs can ignore a plain JS assignment.
            # Use the native HTMLInputElement setter and dispatch the same events
            # a real user action generates.
            actual = _safe_js(
                sb,
                r"""
                const el = arguments[0];
                const value = arguments[1];
                if (!el) return '';

                el.focus({preventScroll: true});
                const descriptor = Object.getOwnPropertyDescriptor(
                    window.HTMLInputElement.prototype,
                    'value'
                );
                descriptor.set.call(el, '');
                el.dispatchEvent(new Event('input', {bubbles: true}));
                descriptor.set.call(el, value);
                el.dispatchEvent(new InputEvent('input', {
                    bubbles: true,
                    inputType: 'insertText',
                    data: value
                }));
                el.dispatchEvent(new Event('change', {bubbles: true}));
                el.blur();
                return el.value || '';
                """,
                element,
                value,
                default="",
            )

            # Selenium keystrokes are a fallback if the framework rewrites the
            # value after the native setter/events above.
            if actual != value:
                try:
                    element.click()
                    element.clear()
                    element.send_keys(value)
                except Exception:
                    pass

                actual = _safe_js(
                    sb,
                    "return arguments[0] ? (arguments[0].value || '') : '';",
                    element,
                    default="",
                )

            if actual == value:
                print(
                    f"[Sportzino] Filled {field_name} using {locator} "
                    f"({len(value)} characters)."
                )
                return locator

        except Exception as exc:
            print(f"[Sportzino] {field_name} locator failed ({locator}): {exc}")

    print(f"[Sportzino] Could not fill {field_name} using any known locator.")
    return None


# ───────────────────────────────────────────────────────────
# Cookie handling
# ───────────────────────────────────────────────────────────

def _js_click_cookie_accept(sb: SB) -> bool:
    """Click Accept only inside a genuine cookie dialog/banner overlay."""
    return bool(
        _safe_js(
            sb,
            r"""
            const visible = (el) => {
                if (!el) return false;
                const style = window.getComputedStyle(el);
                const rect = el.getBoundingClientRect();
                return style.display !== 'none'
                    && style.visibility !== 'hidden'
                    && style.opacity !== '0'
                    && rect.width > 0
                    && rect.height > 0
                    && rect.bottom > 0
                    && rect.top < window.innerHeight;
            };

            const normalize = (value) => (value || '')
                .replace(/\s+/g, ' ')
                .trim()
                .toLowerCase();

            const isOverlay = (node) => {
                if (!visible(node)) return false;
                const style = window.getComputedStyle(node);
                const rect = node.getBoundingClientRect();
                const role = normalize(node.getAttribute('role'));
                const cookieText = normalize([
                    node.innerText,
                    node.textContent,
                    node.getAttribute('aria-label'),
                    node.id,
                    node.className
                ].join(' '));

                const mentionsCookies =
                    cookieText.includes('cookie') ||
                    cookieText.includes('privacy preferences') ||
                    cookieText.includes('we value your privacy');

                const positionedOverlay =
                    style.position === 'fixed' ||
                    style.position === 'sticky' ||
                    role === 'dialog' ||
                    role === 'alertdialog';

                const overlapsViewport =
                    rect.bottom > 0 &&
                    rect.top < window.innerHeight &&
                    rect.right > 0 &&
                    rect.left < window.innerWidth;

                return mentionsCookies && positionedOverlay && overlapsViewport;
            };

            const roots = Array.from(new Set([
                ...document.querySelectorAll(
                    '#onetrust-banner-sdk, #onetrust-pc-sdk, ' +
                    '#CybotCookiebotDialog, .cky-consent-container, ' +
                    '.osano-cm-window, [role="dialog"], [role="alertdialog"], ' +
                    '[data-testid*="cookie" i], [id*="cookie" i], [class*="cookie" i]'
                ),
                ...Array.from(document.querySelectorAll('div, section, aside')).filter(isOverlay)
            ])).filter(isOverlay);

            const preferred = [
                'accept all',
                'allow all',
                'accept cookies',
                'agree and continue',
                'save and accept',
                'i agree',
                'accept'
            ];

            for (const root of roots) {
                // Buttons only. Never click a footer/link named Manage Cookies.
                const controls = Array.from(root.querySelectorAll(
                    'button, input[type="button"], input[type="submit"], [role="button"]'
                )).filter(visible);

                for (const phrase of preferred) {
                    const match = controls.find((el) => {
                        const text = normalize([
                            el.innerText,
                            el.textContent,
                            el.value,
                            el.getAttribute('aria-label'),
                            el.getAttribute('title')
                        ].join(' '));
                        return text === phrase || text.startsWith(`${phrase} `);
                    });

                    if (match) {
                        match.click();
                        return true;
                    }
                }
            }

            return false;
            """,
            default=False,
        )
    )


def _neutralize_cookie_overlay(sb: SB) -> bool:
    """Hide only a fixed/sticky cookie overlay that blocks the login form."""
    return bool(
        _safe_js(
            sb,
            r"""
            const visible = (el) => {
                if (!el) return false;
                const style = window.getComputedStyle(el);
                const rect = el.getBoundingClientRect();
                return style.display !== 'none'
                    && style.visibility !== 'hidden'
                    && rect.width > 0
                    && rect.height > 0
                    && rect.bottom > 0
                    && rect.top < window.innerHeight;
            };

            const normalize = (value) => (value || '')
                .replace(/\s+/g, ' ')
                .trim()
                .toLowerCase();

            let changed = false;
            const nodes = Array.from(document.querySelectorAll(
                '#onetrust-banner-sdk, #onetrust-pc-sdk, #CybotCookiebotDialog, ' +
                '.cky-consent-container, .osano-cm-window, [role="dialog"], ' +
                '[role="alertdialog"], div, section, aside'
            ));

            for (const node of nodes) {
                if (!visible(node)) continue;

                const style = window.getComputedStyle(node);
                const role = normalize(node.getAttribute('role'));
                const text = normalize([
                    node.innerText,
                    node.textContent,
                    node.getAttribute('aria-label'),
                    node.id,
                    node.className
                ].join(' '));

                const looksLikeCookie =
                    text.includes('cookie') ||
                    text.includes('privacy preferences') ||
                    text.includes('we value your privacy');

                const overlayLike =
                    style.position === 'fixed' ||
                    style.position === 'sticky' ||
                    role === 'dialog' ||
                    role === 'alertdialog';

                if (looksLikeCookie && overlayLike) {
                    node.style.setProperty('display', 'none', 'important');
                    node.style.setProperty('visibility', 'hidden', 'important');
                    node.style.setProperty('pointer-events', 'none', 'important');
                    changed = true;
                }
            }

            if (changed) {
                document.documentElement.style.removeProperty('overflow');
                document.body && document.body.style.removeProperty('overflow');
            }
            return changed;
            """,
            default=False,
        )
    )


def _handle_cookie_consent(sb: SB) -> bool:
    """Handle only an on-screen cookie overlay; never touch footer links."""
    accepted = _js_click_cookie_accept(sb)
    if accepted:
        print("[Sportzino] Cookie consent accepted from an active overlay.")
        sb.wait(0.4)
        return True

    neutralized = _neutralize_cookie_overlay(sb)
    if neutralized:
        print("[Sportzino] Blocking cookie overlay neutralized.")
        sb.wait(0.2)

    return neutralized


# ───────────────────────────────────────────────────────────
# Login flow
# ───────────────────────────────────────────────────────────

def _simple_login_button_enabled(sb: SB) -> bool:
    """Return True when the real Sportzino Log In button is enabled."""
    try:
        return bool(
            sb.execute_script(
                """
                const button = document.querySelector(
                    'form.login-form .login-form-login-button-container button'
                );

                return Boolean(
                    button &&
                    !button.disabled &&
                    button.getAttribute('aria-disabled') !== 'true'
                );
                """
            )
        )
    except Exception:
        return False


def _simple_click_login_button(sb: SB) -> bool:
    """
    Click only the Log In button inside Sportzino's email/password form.

    This intentionally follows the same simple approach used by the working
    American Luck login instead of changing React input values through JS.
    """
    locators = (
        "form.login-form .login-form-login-button-container button",
        ".login-form-login-button-container button",
        "//form[contains(@class,'login-form')]"
        "//div[contains(@class,'login-form-login-button-container')]//button",
        "//form[contains(@class,'login-form')]"
        "//button[normalize-space()='Log In']",
    )

    for locator in locators:
        try:
            sb.wait_for_element_visible(locator, timeout=4)
            sb.click(locator)
            print(f"[Sportzino] Clicked Log In using: {locator}")
            return True
        except Exception as error:
            print(
                f"[Sportzino] Login click locator failed "
                f"({locator}): {error}"
            )

    # Same hard-click fallback style used by American Luck.
    try:
        button = sb.find_element(
            "form.login-form .login-form-login-button-container button"
        )
        sb.execute_script(
            "arguments[0].scrollIntoView({block:'center'});",
            button,
        )
        sb.wait(0.3)
        button.click()
        print("[Sportzino] Clicked Log In with WebElement fallback.")
        return True
    except Exception:
        pass

    try:
        button = sb.find_element(
            "form.login-form .login-form-login-button-container button"
        )
        sb.execute_script("arguments[0].click();", button)
        print("[Sportzino] Clicked Log In with JS fallback.")
        return True
    except Exception:
        return False


def _simple_login_error(sb: SB) -> str:
    snapshot = _page_snapshot(sb)
    return _first_marker(snapshot["text"], LOGIN_ERROR_MARKERS)


def _login(sb: SB, username: str, password: str, *, checkpoint=None) -> Dict[str, str]:
    """
    Simple Sportzino login modeled after the working American Luck login:

    1. Open the login page.
    2. Type directly into #emailAddress and #password with SeleniumBase.
    3. Click the Cloudflare challenge when needed.
    4. Click the form's real Log In button.
    5. Wait for the login form to disappear or the URL to leave /login.

    No JavaScript value injection is used for the credentials.
    """
    sb.uc_open_with_reconnect(LOGIN_URL, 8)

    try:
        sb.wait_for_ready_state_complete()
    except Exception:
        pass

    sb.wait(2)
    print("[Sportzino] Login page loaded.")
    # Keep a masked first-party frame before form entry in case the login
    # redirects or loses the browser. This does not affect the login decisions.
    if checkpoint is not None:
        checkpoint()

    # Handle only a real on-screen cookie overlay. This cannot click the
    # footer's Manage Cookies link.
    _handle_cookie_consent(sb)

    try:
        sb.wait_for_element_visible("#emailAddress", timeout=20)
        sb.wait_for_element_visible("#password", timeout=20)
    except Exception as error:
        return {
            "status": "login_fields_missing",
            "reason": "The Sportzino email/password fields did not appear",
            "evidence": str(error),
        }

    # Keep the form in view before typing.
    try:
        sb.execute_script(
            """
            const email = document.querySelector('#emailAddress');
            if (email) {
                email.scrollIntoView({
                    block: 'center',
                    inline: 'nearest'
                });
            }
            """
        )
    except Exception:
        pass

    # IMPORTANT: Use normal SeleniumBase typing exactly like American Luck.
    # The previous JS/React setter could make the fields look populated while
    # Sportzino's form state still submitted blank values.
    try:
        sb.click("#emailAddress")
        sb.type("#emailAddress", username)
        print(
            "[Sportzino] Typed email directly into #emailAddress "
            f"({len(username)} characters)."
        )

        sb.click("#password")
        sb.type("#password", password)
        print(
            "[Sportzino] Typed password directly into #password "
            f"({len(password)} characters)."
        )
    except Exception as error:
        return {
            "status": "login_typing_failed",
            "reason": "Could not type into the Sportzino login fields",
            "evidence": str(error),
        }

    # Confirm the browser truly contains the credentials before touching
    # Cloudflare or the submit button.
    try:
        typed_email = sb.get_attribute("#emailAddress", "value") or ""
        typed_password = sb.get_attribute("#password", "value") or ""
    except Exception:
        typed_email = ""
        typed_password = ""

    print(
        "[Sportzino] Field check before captcha: "
        f"email_chars={len(typed_email)} "
        f"password_chars={len(typed_password)}"
    )

    if typed_email != username or typed_password != password:
        return {
            "status": "login_fields_rejected",
            "reason": "Sportzino did not retain the typed credentials",
            "evidence": (
                f"email_chars={len(typed_email)} "
                f"password_chars={len(typed_password)}"
            ),
        }

    # Same Cloudflare handling sequence as American Luck.
    try:
        sb.uc_gui_click_captcha()
        print("[Sportzino] Cloudflare click attempted.")
    except Exception as error:
        print(
            "[Sportzino] Cloudflare click was unnecessary or unavailable: "
            f"{error}"
        )

    sb.wait(1.5)

    # Give Turnstile a reasonable amount of time to enable the form button.
    # Do not repeatedly submit or rewrite the fields.
    for second_half in range(30):
        if _simple_login_button_enabled(sb):
            break

        if second_half == 15:
            try:
                sb.uc_gui_click_captcha()
                print("[Sportzino] Retried the Cloudflare click once.")
            except Exception:
                pass

        sb.wait(0.5)

    # A GUI captcha interaction may have moved the viewport. Return only to
    # the login form, then click its exact Log In button.
    try:
        sb.execute_script(
            """
            const button = document.querySelector(
                'form.login-form .login-form-login-button-container button'
            );
            if (button) {
                button.scrollIntoView({
                    block: 'center',
                    inline: 'nearest'
                });
            }
            """
        )
    except Exception:
        pass

    # Verify that Cloudflare interaction did not erase the inputs.
    try:
        typed_email = sb.get_attribute("#emailAddress", "value") or ""
        typed_password = sb.get_attribute("#password", "value") or ""
    except Exception:
        typed_email = ""
        typed_password = ""

    print(
        "[Sportzino] Field check before submit: "
        f"email_chars={len(typed_email)} "
        f"password_chars={len(typed_password)}"
    )

    if typed_email != username or typed_password != password:
        # One simple normal-typing retry, still with no JS value injection.
        try:
            sb.type("#emailAddress", username)
            sb.type("#password", password)
            typed_email = sb.get_attribute("#emailAddress", "value") or ""
            typed_password = sb.get_attribute("#password", "value") or ""
        except Exception:
            pass

    if typed_email != username or typed_password != password:
        return {
            "status": "login_fields_lost",
            "reason": "The credentials disappeared before Log In was clicked",
            "evidence": (
                f"email_chars={len(typed_email)} "
                f"password_chars={len(typed_password)}"
            ),
        }

    if not _simple_click_login_button(sb):
        # Final American-Luck-style Enter fallback.
        try:
            sb.press_keys("#password", "\n")
            print("[Sportzino] Submitted login with Enter fallback.")
        except Exception as error:
            return {
                "status": "submit_failed",
                "reason": "Could not click or submit the Sportzino login form",
                "evidence": str(error),
            }

    # Wait for either success, a visible login error, or timeout.
    for index in range(60):
        error_hit = _simple_login_error(sb)
        if error_hit:
            return {
                "status": "login_error",
                "reason": "Sportzino displayed a login error",
                "evidence": error_hit,
            }

        if _is_authenticated(sb):
            snapshot = _page_snapshot(sb)
            return {
                "status": "authenticated",
                "reason": "Sportzino left the login page",
                "evidence": snapshot["url"],
            }

        # Some Turnstile forms accept the first click only after the token
        # settles. Retry the exact button once, without retyping anything.
        if index == 20 and _simple_login_button_enabled(sb):
            _simple_click_login_button(sb)

        sb.wait(0.5)

    snapshot = _page_snapshot(sb)
    return {
        "status": "login_pending",
        "reason": "Still on the login page after the simple login attempt",
        "evidence": snapshot["url"],
    }


# ───────────────────────────────────────────────────────────
# Lobby/rewards helpers
# ───────────────────────────────────────────────────────────

def _rewards_stage(sb):
    row = _safe_js(sb, REWARDS_DOM, "observe")
    return row.get("stage", "loading") if isinstance(row, dict) else "loading"


def _log_rewards_stage(sb, stage, previous):
    if stage != previous:
        info = _safe_js(sb, REWARDS_DOM, "observe", default={})
        if not isinstance(info, dict):
            info = {}
        # No query strings, account routes, rendered page dumps, or form values.
        path = info.get("path", "")
        route = path if re.fullmatch(r"/(?:(?:en/)?(?:lobby|casino|coinstore|coin-store|free-rewards)/?)?", path) else "other"
        kind = info.get("kind", "") if stage in {"promo", "overlay"} else ""
        count = info.get("closeCount") if stage in {"promo", "inbox"} else info.get("storeCount")
        print(f"[Sportzino] Rewards stage={stage} route={route} popup={kind or '-'} candidates={count} close={info.get('dismissal', '-')}")
        event = {
            "lobby": "sport_rewards_lobby", "promo": "sport_rewards_promo", "overlay": "sport_rewards_overlay",
            "rewards": "sport_rewards_store", "protected": "sport_rewards_blocked",
        }.get(stage)
        if event:
            emit_casino_event(event, "sportzino")
    return stage


def _daily_receipts(sb):
    receipts = _safe_js(sb, REWARDS_DOM, "receipts", default=[])
    return set(receipts) if isinstance(receipts, list) else set()


def _click_rewards_control(sb, action):
    target = _safe_js(sb, REWARDS_DOM, action)
    if target is None or isinstance(target, dict):
        return False
    try:
        # A native click still refuses to click through an overlay. Do not
        # force JavaScript clicks or guess by absolute button position.
        target.click()
        return True
    except Exception as error:
        print(f"[Sportzino] {action} control was not clickable: {type(error).__name__}")
        return False


def _close_popups_before_rewards(sb: SB):
    for _ in range(3):
        state = _rewards_stage(sb)
        if state not in {"promo", "inbox"} or not _click_rewards_control(sb, "dismiss"):
            return
        print(f"[Sportzino] Dismissed {state} before opening Coin Store.")
        sb.wait(0.45)


def _inbox_panel_open(sb: SB) -> bool:
    return _rewards_stage(sb) == "inbox"


def _open_rewards(sb: SB) -> bool:
    """Wait for the real store and its daily panel, not just a header button."""
    sent = False
    opened_for = 0
    interrupted = False
    reopened = False
    lobby_after_dismissal = 0
    previous = None
    for _ in range(42):
        state = _rewards_stage(sb)
        previous = _log_rewards_stage(sb, state, previous)
        if state == "protected":
            return False
        if state == "rewards":
            return True
        if state in {"inbox", "promo"} and _click_rewards_control(sb, "dismiss"):
            print(f"[Sportzino] Dismissed {state} during rewards navigation.")
            emit_casino_event("sport_rewards_dismissed", "sportzino")
            # The transition can mount another promo or reveal the store.
            # Only reset the settling interval, not the overall budget.
            opened_for = 0
            interrupted = interrupted or sent
        if sent and interrupted and not reopened:
            # A known popup can cancel the first opening attempt. Recover
            # once, only after a stable, independently verified clean lobby.
            lobby_after_dismissal = lobby_after_dismissal + 1 if state == "lobby" else 0
            if lobby_after_dismissal >= 4:
                reopened = True
                if _click_rewards_control(sb, "store"):
                    opened_for = 0
                    print("[Sportzino] Reopened Coin Store after a popup returned to the lobby.")
        if sent:
            opened_for += 1
            # A late-mounted panel is normal. Never reload or click over a
            # partial/unknown dialog while it is still opening.
            if opened_for >= 26:
                break
        elif state == "lobby":
            sent = _click_rewards_control(sb, "store")
            if sent:
                print("[Sportzino] Opened the verified header Coin Store control.")
        sb.wait(0.45)
    print(f"[Sportzino] Coin Store did not finish opening (last stage: {state}).")
    return False


def _rewards_dialog_open(sb: SB) -> bool:
    return _rewards_stage(sb) == "rewards"


def _wait_for_daily_surface(sb: SB):
    """Wait for the daily control to enable; recover one lobby reset."""
    previous = None
    revisited = False
    store_idle = 0
    used_daily_tab = False
    scroll_budget = 6
    focus_budget = 4
    locked_polls = 0
    for _ in range(40):
        state = _rewards_stage(sb)
        previous = _log_rewards_stage(sb, state, previous)
        if state == "protected":
            return
        if state != "rewards":
            locked_polls = 0
        if state in {"promo", "inbox"}:
            if _click_rewards_control(sb, "dismiss"):
                print(f"[Sportzino] Dismissed {state} over the Daily Bonus view.")
                emit_casino_event("sport_rewards_dismissed", "sportzino")
        elif state == "rewards":
            pending = _daily_claim_observation(sb)
            locked_polls = locked_polls + 1 if _daily_unavailable(pending) else 0
            if pending.get("readyCollectCount") == 1 or locked_polls >= 3:
                return
            if focus_budget and pending.get("dailyRootCount") == 1:
                # Bring the proven card into view even while its action is
                # pending. Some cards finish loading only in the viewport.
                if _safe_js(sb, REWARDS_DOM, "daily-focus", default=False) is True:
                    focus_budget -= 1
                    print("[Sportzino] Daily Bonus scrolled into view; waiting for an unobstructed Collect.")
            if not pending.get("dailyRootCount") and not pending.get("busy"):
                store_idle += 1
                if store_idle >= 3:
                    if not used_daily_tab and _click_rewards_control(sb, "daily-tab"):
                        used_daily_tab = True
                        print("[Sportzino] Opened the Coin Store's dedicated Free Rewards tab.")
                    elif scroll_budget:
                        scroll_budget -= 1
                        if _safe_js(sb, REWARDS_DOM, "daily-scroll", default=False) is True:
                            print("[Sportzino] Advanced the Coin Store to look for the Daily Bonus section.")
            else:
                store_idle = 0
        elif state == "lobby" and not revisited:
            revisited = True
            if not _open_rewards(sb):
                return
        sb.wait(0.45)


def _visible_checkout_detected(sb: SB) -> bool:
    """
    Detect only a visible checkout/payment dialog.

    The previous implementation searched all body text, including hidden
    application markup, which falsely classified the open Coin Store as
    checkout.
    """
    return bool(
        _safe_js(
            sb,
            r"""
            const visible = (el) => {
                if (!el) return false;
                const style = window.getComputedStyle(el);
                const rect = el.getBoundingClientRect();

                return (
                    style.display !== 'none' &&
                    style.visibility !== 'hidden' &&
                    style.opacity !== '0' &&
                    rect.width > 0 &&
                    rect.height > 0
                );
            };

            const normalize = (value) => (value || '')
                .replace(/\s+/g, ' ')
                .trim()
                .toLowerCase();

            const roots = Array.from(document.querySelectorAll(
                '[role="dialog"], .dialog-modal, ' +
                '[class*="checkout" i], [class*="payment" i], ' +
                '[class*="order-summary" i]'
            )).filter(visible);

            return roots.some((root) => {
                const text = normalize(
                    root.innerText || root.textContent || ''
                );

                const isCoinStore =
                    text.includes('claim free rewards') &&
                    text.includes('purchase store packs');

                if (isCoinStore) return false;

                const checkoutSignals = [
                    'order summary',
                    'payment method',
                    'total amount to pay',
                    'credit/debit',
                    'pay using',
                    'complete purchase',
                    'billing information'
                ];

                return checkoutSignals.some(
                    (signal) => text.includes(signal)
                );
            });
            """,
            default=False,
        )
    )


def _click_daily_collect(sb: SB, *, on_no_dispatch=None) -> bool:
    open_now = _rewards_dialog_open(sb)
    if _visible_checkout_detected(sb):
        print("[Sportzino] Claim canceled: checkout is open.")
        return False
    if open_now:
        _safe_js(sb, REWARDS_DOM, "daily-focus", default=False)
    # A repaint or an ordinary promo can happen between waiting for the card
    # and capturing a screenshot. Re-find the target when no click has been
    # attempted; a native dispatch (even one that raises) is never repeated.
    for attempt in range(6):
        if attempt:
            sb.wait(0.25)
        if attempt or not open_now:
            state = _rewards_stage(sb)
            if state == "protected" or _visible_checkout_detected(sb):
                return False
            if state in {"promo", "inbox"}:
                _click_rewards_control(sb, "dismiss")
                continue
            if state != "rewards":
                continue
        if attempt:
            _safe_js(sb, REWARDS_DOM, "daily-focus", default=False)
        target = _safe_js(sb, REWARDS_DOM, "daily-target")
        if target is None or isinstance(target, dict):
            continue
        try:
            target.click()
        except Exception as error:
            print(f"[Sportzino] Daily Collect click did not complete: {type(error).__name__}; not repeating.")
            return False
        print("[Sportzino] Clicked the verified Progressive Daily Bonus control.")
        emit_casino_event("sport_rewards_clicked", "sportzino")
        return True
    print("[Sportzino] No unique, unobstructed Progressive Daily Bonus control.")
    # Only true exhaustion reaches this boundary. An attempted native click,
    # checkout, or protected state has already returned above.
    if on_no_dispatch is not None:
        on_no_dispatch()
    return False


def _daily_claim_observation(sb: SB) -> Dict[str, Any]:
    data = _safe_js(sb, REWARDS_DOM, "daily", default={})
    if not isinstance(data, dict) or "dailyRootCount" not in data:
        return {}
    return data


def _daily_unavailable(observation) -> bool:
    if observation.get("busy") or observation.get("enabledCollectCount"):
        return False
    if observation.get("empty"):
        return True
    if observation.get("dailyRootCount") != 1:
        return False
    daily = observation.get("dailyText", "")
    return _contains_any(daily, CLAIMED_MARKERS + (
        "ALREADY COLLECTED", "DAILY BONUS HAS BEEN COLLECTED", "DAILY BONUS UNAVAILABLE", "REWARD UNAVAILABLE",
    )) or bool(
        re.search(r"(?:available (?:again )?in|next (?:daily )?(?:bonus|reward)(?: in)?)[ :]+"
                  r"(?:\d{1,2}:\d{2}(?::\d{2})?|\d+\s*[hms]\b)", daily, re.I)
    )


def _claim_lock_cues(observation) -> set[str]:
    """Read specific lock cues without treating a generic error as a receipt."""
    text = _up(observation.get("dailyText", ""))
    cues = set()
    if re.search(
        r"\b(?:(?:ALREADY|SUCCESSFULLY) (?:CLAIMED|COLLECTED)|"
        r"(?:DAILY |TODAY(?:['’]S|S)? )?(?:BONUS|REWARD|PRIZE) "
        r"(?:(?:HAS BEEN|IS|WAS) )?(?:CLAIMED|COLLECTED))\b", text
    ):
        cues.add("claimed")
    if re.search(
        r"\b(?:AVAILABLE (?:AGAIN )?IN|NEXT (?:DAILY )?(?:BONUS|REWARD)(?: IN)?)[ :]+"
        r"(?:\d{1,2}:\d{2}(?::\d{2})?|\d+\s*[HMS]\b)", text
    ):
        cues.add("cooldown")
    return cues


def _current_state(sb: SB) -> Dict[str, str]:
    if _is_login_page(sb):
        return {"status":"login", "reason":"Login page still visible"}
    stage = _rewards_stage(sb)
    if stage == "protected":
        return {"status":"protected", "reason":"Browser is on a protected or unexpected page"}
    if stage in {"promo", "overlay", "inbox"}:
        return {"status":stage, "reason":"A popup is still covering the rewards flow"}
    if _visible_checkout_detected(sb):
        return {"status":"checkout", "reason":"Visible checkout/payment dialog"}
    if stage == "rewards":
        observation = _daily_claim_observation(sb)
        if _daily_unavailable(observation):
            return {"status":"unavailable", "reason":"Coin Store Daily Bonus card is explicitly locked"}
        return {"status":"rewards", "reason":"Coin Store rewards view is open"}
    return {"status":stage, "reason":"No recognizable rewards interface open"}


def _teach_receipt_probe(sb):
    """True only for one explicit daily receipt; False only for a valid empty read."""
    try:
        observed = _safe_js(sb, REWARDS_DOM, "teach-explicit-receipts")
    except Exception:
        return None
    if not isinstance(observed, list):
        return None
    if not observed:
        return False
    return True if observed == ["daily-receipt"] else None


def _teach_after_no_legacy_dispatch(sb):
    try:
        if _current_state(sb).get("status") != "rewards":
            return None
        daily = _daily_claim_observation(sb)
        if (daily.get("dailyRootCount") != 1 or daily.get("busy") or daily.get("empty")
                or _daily_unavailable(daily) or _claim_lock_cues(daily)
                or daily.get("enabledCollectCount", 0) > 1
                or (not daily.get("enabledCollectCount") and daily.get("disabledCollectCount"))):
            return None
        # Preserve the distinction between an empty receipt list and a failed
        # DOM read. Neither a wallet change nor an unrelated toast is proof.
        baseline = _safe_js(sb, REWARDS_DOM, "receipts")
        if not isinstance(baseline, list) or baseline or _teach_receipt_probe(sb) is not False:
            return None
        from teach_claim_fallback import fallback_collect
    except Exception:
        return None
    try:
        result = fallback_collect(sb, "sportzino", verify_receipt=lambda: _teach_receipt_probe(sb))
    except Exception:
        return "unverified"
    return result if result in (None, "claimed") else "unverified"


def _wait_for_claim_result(
    sb: SB, before: Dict[str, Any], timeout: float = 18, *, on_verified=None
) -> Dict[str, str]:
    """Verify one native click; overlays and generic toasts are not success."""
    step = 0.5
    loops = max(1, int(timeout / step))
    stable_locked = 0
    previous = None
    prior_lock_cues = _claim_lock_cues(before)
    prior_receipts = before.get("successSignatures", set())

    def record(still_valid):
        if on_verified is not None:
            try:
                on_verified(still_valid)
            except Exception as error:
                print(f"[Sportzino] Could not save verified screenshot: {type(error).__name__}")

    for _ in range(loops):
        state = _current_state(sb)
        status = state["status"]
        if status in {"login", "checkout", "protected"}:
            return state
        if status in {"promo", "inbox"}:
            if _click_rewards_control(sb, "dismiss"):
                print(f"[Sportzino] Dismissed {status} while verifying the one-shot claim.")
            stable_locked = 0
        else:
            fresh_receipts = _daily_receipts(sb) - prior_receipts
            if fresh_receipts:
                # The Coin Store often closes automatically when the receipt
                # arrives. Capture now, before leaving this verification poll.
                record(lambda: bool(_daily_receipts(sb) - prior_receipts))
                return {"status":"success", "reason":"New scoped Daily Bonus receipt after Coin Store click"}
            obs = _daily_claim_observation(sb) if status in {"rewards", "unavailable"} else {}
            if (status == "unavailable" and before.get("dailyRootCount") == 1 and
                    before.get("enabledCollectCount") == 1 and
                    obs.get("dailyRootCount") == 1 and _daily_unavailable(obs) and
                    _claim_lock_cues(obs) - prior_lock_cues):
                stable_locked += 1
                if stable_locked >= 3:
                    def still_confirmed():
                        if _daily_receipts(sb) - prior_receipts:
                            return True
                        if _rewards_stage(sb) != "rewards":
                            return False
                        current = _daily_claim_observation(sb)
                        return _daily_unavailable(current) and bool(_claim_lock_cues(current) - prior_lock_cues)

                    record(still_confirmed)
                    return {"status":"success", "reason":"Coin Store daily card changed from available to explicitly claimed or locked"}
            else:
                stable_locked = 0
        if status != previous or stable_locked:
            print(f"[Sportzino] Verifying claim: state={status} stable_locked={stable_locked}")
        previous = status
        sb.wait(step)
    return {"status":"unverified", "reason":"No confirmed Daily Bonus receipt or lock after the one-shot click"}


@asynccontextmanager
async def _report_browser_errors(channel):
    # Catch a crash inside the context so Chrome is still available for the
    # diagnostic; the browser is already closed in an outer exception handler.
    with balance_browser(SB(uc=True, headed=True), "sportzino") as sb:
        evidence = _StatusEvidence(sb, channel)
        try:
            yield sb, evidence
        except Exception as error:
            await evidence.send(
                f"[Sportzino] Automation failed: {type(error).__name__}",
                "sportzino_login_failed" if evidence.login_in_progress else "sportzino_error",
            )


async def Sportzino(ctx, driver, channel: discord.abc.Messageable):
    """
    Sportzino via SeleniumBase UC.

    Discord behavior:
    - The surrounding command/worker may send its normal launch messages.
    - On success, send: Sportzino Daily Bonus Claimed!
    - When unavailable, send: Sportzino Daily Bonus Unavailable.
    - Attach a masked screenshot to the final status when safe to capture.
    - Detailed scoring and errors are printed locally.

    Claim safety:
    - Requires one visible and enabled Collect/Claim on the named daily card.
    - Requires a strong Progressive Daily Bonus / daily-bonus DOM signal.
    - Rejects Facebook, Google, purchase, checkout, and ambiguous candidates.
    - Verifies success using a scoped confirmation or a persistent daily card change.
    - Never retries a claim merely because a result timed out.
    """
    del ctx, driver

    username, separator, password = read_login("SPORTZINO").partition(":")
    if not (separator and username.strip() and password):
        print(
            "[Sportzino][ERROR] SPORTZINO is missing from .env. "
            "Expected email:password."
        )
        await channel.send("Sportzino Login Failed. Missing Sportzino credentials; no browser was opened.")
        return

    try:
        async with _report_browser_errors(channel) as (sb, evidence):
            # ── Step 1: login ──

            evidence.login_in_progress = True
            login_result = _login(sb, username, password, checkpoint=evidence.checkpoint)
            evidence.login_in_progress = False
            print(f"[Sportzino] Login result: {login_result}")

            if login_result["status"] != "authenticated":
                await evidence.send(
                                        (
                        "[Sportzino] Login did not complete — "
                        f"{login_result['reason']}. "
                        "Not attempting a claim."
                    ),
                    "sportzino_login_failed",
                )
                return

            teach_run = teach_run_id("sportzino", sb)
            # ── Step 2: normalize to lobby and open Coin Store ──

            current_url = _page_snapshot(sb)["url"]

            if (
                not current_url or
                any(
                    token in current_url.lower()
                    for token in (
                        "/auth/callback",
                        "/connect/authorize",
                        "/login",
                    )
                )
            ):
                sb.open(HOME_URL)

            try:
                sb.wait_for_ready_state_complete()
            except Exception:
                pass

            sb.wait(4)
            _handle_cookie_consent(sb)
            observe_teach(sb, "sportzino", "popup", run=teach_run)
            _close_popups_before_rewards(sb)

            if _is_login_page(sb):
                await evidence.send(
                                        (
                        "[Sportzino] Login session did not persist after "
                        "the lobby redirect."
                    ),
                    "sportzino_session_lost",
                )
                return

            # Keep a masked lobby view in case rewards navigation loses the
            # tab or leaves Sportzino before the final diagnostic.
            evidence.checkpoint()
            checkpoint_wallet("sportzino", sb)
            capture_sportzino_header(sb)
            opened_rewards = _open_rewards(sb)

            if not opened_rewards:
                state = _current_state(sb)
                print(
                    "[Sportzino] Could not open Coin Store. "
                    f"Current state: {state}"
                )

                await evidence.send(
                                        (
                        "[Sportzino] Coin Store was not found after "
                        "confirmed login."
                    ),
                    "sportzino_rewards_missing",
                    discord_message="Sportzino Daily Bonus Unverified.",
                    capture_current=state.get("status") not in {"protected", "checkout", "login"},
                )
                return

            print("[Sportzino] Coin Store / rewards interface confirmed.")

            # ── Step 3: inspect the Progressive Daily Bonus ──

            # The modal can open before the rewards card hydrates. Keep
            # polling the confirmed surface (not the wallet or the lobby).
            _wait_for_daily_surface(sb)
            pre_state = _current_state(sb)
            before = _daily_claim_observation(sb)
            before['successSignatures'] = _daily_receipts(sb)
            print(f"[Sportzino] Pre-claim state={pre_state['status']} "
                  f"daily_cards={before.get('dailyRootCount', 0)} "
                  f"enabled_collect={before.get('enabledCollectCount', 0)} "
                  f"ready_collect={before.get('readyCollectCount', 0)} "
                  f"disabled_collect={before.get('disabledCollectCount', 0)} "
                  f"busy={bool(before.get('busy'))} "
                  f"selection={before.get('selection', 'no-daily-scope')}")

            if pre_state["status"] == "login":
                await evidence.send(
                                        "[Sportzino] Login expired before the claim could run.",
                    "sportzino_login_expired",
                )
                return

            # Checkout is now based only on an actually visible payment dialog.
            if pre_state["status"] in {"checkout", "protected"}:
                await evidence.send(
                                        (
                        "[Sportzino] The browser reached a protected page. "
                        "No claim button was clicked."
                    ),
                    "sportzino_checkout_pre", capture_current=False,
                )
                return

            if pre_state["status"] in {"inbox", "promo", "overlay"}:
                observe_teach(sb, "sportzino", "popup", "unverified", teach_run)
                await evidence.send(f'[Sportzino] A popup ({pre_state["status"]}) blocked the Daily Bonus. No claim attempted.',
                    'sportzino_rewards_popup', discord_message='Sportzino Daily Bonus Unverified.')
                return

            # Keep a masked Coin Store checkpoint before reporting or clicking.
            if _rewards_dialog_open(sb):
                evidence.checkpoint()
            if pre_state["status"] == "unavailable" and _daily_unavailable(before):
                observe_teach(sb, "sportzino", "locked", "unavailable", teach_run)
                await evidence.send(
                                        "Sportzino Daily Bonus Unavailable.",
                    "sportzino_already_claimed",
                    discord_message="Sportzino Daily Bonus Unavailable.",
                    capture_current=_rewards_dialog_open(sb),
                )
                return

            # ── Step 4: scoped daily card and guarded click ──

            observe_teach(sb, "sportzino", "before", run=teach_run)
            fallback_result = None

            def after_no_dispatch():
                nonlocal fallback_result
                fallback_result = _teach_after_no_legacy_dispatch(sb)

            if not _click_daily_collect(sb, on_no_dispatch=after_no_dispatch):
                if fallback_result == "claimed":
                    # The fallback verified its taught result independently.
                    # Only use the native receipt as evidence for a screenshot.
                    try:
                        evidence.record_confirmation(lambda: _teach_receipt_probe(sb) is True)
                    except Exception:
                        pass
                    observe_teach(sb, "sportzino", "after", "claimed", teach_run)
                    await evidence.send("[Sportzino] Teach fallback verified the free Daily Bonus claim.",
                        "sportzino_claimed", discord_message="Sportzino Daily Bonus Claimed!", capture_current=False)
                    return
                if fallback_result == "unverified":
                    observe_teach(sb, "sportzino", "after", "unverified", teach_run)
                    await evidence.send("[Sportzino] Teach fallback did not verify a claim. No repeat was attempted.",
                        "sportzino_unverified", discord_message="Sportzino Daily Bonus Unverified.", capture_current=False)
                    return
                after_scan = _daily_claim_observation(sb)

                print(
                    "[Sportzino] No safe Progressive Daily Bonus Collect "
                    "candidate was available."
                )
                print(f"[Sportzino] After scan daily_cards={after_scan.get('dailyRootCount', 0)} "
                      f"enabled_collect={after_scan.get('enabledCollectCount', 0)} "
                      f"busy={bool(after_scan.get('busy'))}")

                status = _current_state(sb)
                if status["status"] == "unavailable" and _daily_unavailable(after_scan):
                    observe_teach(sb, "sportzino", "locked", "unavailable", teach_run)
                    await evidence.send('Sportzino Daily Bonus Unavailable.',
                        'sportzino_no_safe_claim',
                        discord_message='Sportzino Daily Bonus Unavailable.',
                        capture_current=_rewards_dialog_open(sb))
                else:
                    observe_teach(sb, "sportzino", "unknown", "unverified", teach_run)
                    await evidence.send('[Sportzino] No verified daily bonus button found; check screenshot.',
                        'sportzino_no_verified_claim')
                return

            # ── Step 5: verify the result ──

            result = _wait_for_claim_result(
                sb,
                before=before,
                timeout=18,
                on_verified=evidence.record_confirmation,
            )

            print(f"[Sportzino] Final claim result: {result}")

            if result["status"] in ("success", "claimed"):
                observe_teach(sb, "sportzino", "after", "claimed", teach_run)
                await evidence.send(
                                        "Sportzino Daily Bonus Claimed!",
                    "sportzino_claimed",
                    discord_message="Sportzino Daily Bonus Claimed!",
                    capture_current=False,
                )
                return

            if result["status"] in ('inbox', 'unavailable'):
                observe_teach(sb, "sportzino", "after", "unverified", teach_run)
                await evidence.send('[Sportzino] Claim result not confirmed; state: ' + result['status'],
                    'sportzino_post_claim_uncertain')
                return

            if result["status"] in {"checkout", "protected"}:
                await evidence.send(
                                        (
                        "[Sportzino] The browser reached a protected page "
                        "after the claim attempt. Not marking as claimed."
                    ),
                    "sportzino_checkout_false_positive", capture_current=False,
                )
                return

            if result["status"] == "login":
                await evidence.send(
                                        (
                        "[Sportzino] Login expired immediately after the "
                        "claim interaction."
                    ),
                    "sportzino_post_click_login",
                )
                return

            await evidence.send(
                                (
                    "[Sportzino] The Progressive Daily Bonus button was "
                    "clicked, but the claim could not be verified."
                ),
                "sportzino_unverified",
            )

    except Exception as error:
        print(f"[Sportzino] Browser or status delivery failed: {type(error).__name__}")
        await channel.send("Sportzino Daily Bonus Unverified.\nBrowser or status delivery failed.")
