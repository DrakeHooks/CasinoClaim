"""No live login: verify selection in Chromium and the submit flow with fake fields."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from unittest.mock import Mock, patch

import pytest

import americanluckAPI as api


CHROMIUM = os.getenv("BALANCE_CHROMIUM") or shutil.which("chromium") or shutil.which("google-chrome")


@pytest.mark.skipif(not CHROMIUM, reason="Chromium is required for DOM fixtures")
def test_only_native_submit_for_visible_email_form():
    scenarios = """
const e = '<input id="emailAddress" type="text"><input id="password" type="password">';
const native = '<button id="native">Log In</button>';
const google = '<button id="google"><span>Login</span><span> with Google</span></button>';
const form = content => '<form action="/login">' + content + '</form>';
const cases = [
    google + form(e + google + native),
    form(e + '<button type="button">Sign in</button>' + google),
    form(e + '<button id="native" aria-label="Sign in" disabled></button>' + google),
    form(e + '<button id="native" data-provider="google">Sign in</button>'),
    form(e + '<button id="native" formaction="https://accounts.google.com/signin">Sign in</button>'),
    form(e + '<button id="native" formtarget="_blank">Sign in</button>'),
    form(e + native + '<input type="submit" value="Log In">'),
    form(e + native) + form(e + native),
    form(e + native) + '<div hidden>' + form(e + native) + '</div>',
    '<form action="/login" id="credentials">' + e + '</form><button form="credentials" id="native">Sign in</button>',
    '<form action="/login"><input autocomplete="username"><input type="password" autocomplete="current-password">'
        + '<button id="native">Continue with email</button></form>',
    form(e.replace('emailAddress', 'different-field') + native),
    '<form action="/login" class="login-v2__form" novalidate><input type="email" id="emailAddress" name="username">' +
        '<input type="password" id="password" name="password" autocomplete="off">' +
        '<button type="button" aria-label="Show password"></button>' +
        '<button id="native" disabled class="rag-button login-v2__submit" data-sentry-component="RagButton">Log in</button></form>',
    '<form action="/login" class="login-v2__form">' + e + '<button type="button" id="native" class="login-v2__submit">Log in</button></form>',
    '<form action="/login" class="login-v2__form">' + e + '<button type="button" id="native" class="login-v2__submit" data-provider="google">Log in</button></form>',
    form(e + '<button id="native" formaction="?provider=google">Sign in</button>'),
];
document.querySelector('#answer').textContent = JSON.stringify(cases.map(markup => {
  document.querySelector('#surface').innerHTML = markup;
  const found = selectLogin();
  return found ? [found.submit.id,found.ready] : null;
}));
"""
    with tempfile.TemporaryDirectory() as folder:
        page = Path(folder) / "fixture.html"
        page.write_text(
            "<!DOCTYPE html><meta charset=utf-8><base href='https://americanluck.com/login'><div id=surface></div><pre id=answer></pre>"
            "<script>function selectLogin(){return (function(location){return function(){"
            + api.AMERICANLUCK_DOM +
            "}})(new URL('https://americanluck.com/login'))('form')}" + scenarios + "</script>"
        )
        dom = subprocess.run(
            [CHROMIUM, "--headless", "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage",
             f"--user-data-dir={folder}/profile", "--dump-dom", page.as_uri()],
            check=True, capture_output=True, text=True, timeout=25,
        ).stdout
    assert json.loads(re.search(r'<pre id="answer">(.*?)</pre>', dom).group(1)) == [
        ["native", True], None, ["native", False], None, None, None, None, None,
        ["native", True], ["native", True], ["native", True], None,
        ["native", False], ["native", True], None, None,
    ]


def test_auth_waits_for_native_submit_to_enable():
    sb = Mock()
    sb.get_current_url.return_value = api.LOGIN_URL
    email, password, submit = Mock(), Mock(), Mock()
    email.get_property.side_effect = ["", "fixture@example.invalid", "fixture@example.invalid"]
    password.get_property.side_effect = ["", "test-only", "test-only"]
    form = {"email": email, "password": password, "submit": submit}
    sb.driver.execute_script.side_effect = [
        {**form, "ready": False}, {**form, "ready": False}, {**form, "ready": True},
    ]
    with patch.object(api, "observe_site_access", return_value=None):
        assert api._email_login(sb, "fixture@example.invalid", "test-only") == "submitted"
    email.send_keys.assert_called_once_with("fixture@example.invalid")
    password.send_keys.assert_called_once_with("test-only")
    submit.click.assert_called_once_with()
    assert [call.args for call in sb.wait.call_args_list] == [(0.25,), (0.25,)]


@pytest.mark.parametrize("url,access,reason", [
    ("https://accounts.google.com/signin", None, "unexpected sign-in page"),
    ("https://americanluck.com.evil.invalid/login", None, "unexpected sign-in page"),
    (api.LOGIN_URL, "human_verification", "human_verification"),
    (api.LOGIN_URL, "access_denied", "access_denied"),
])
def test_does_not_interact_with_other_origins_or_verification(url, access, reason):
    sb = Mock()
    sb.get_current_url.return_value = url
    with patch.object(api, "observe_site_access", return_value=access):
        assert api._email_login(sb, "fixture@example.invalid", "test-only") == reason
    sb.driver.execute_script.assert_not_called()


def test_refills_one_control_if_a_render_resets_it():
    sb = Mock()
    sb.get_current_url.return_value = api.LOGIN_URL
    email, password, submit = Mock(), Mock(), Mock()
    email.get_property.side_effect = ["fixture@example.invalid"] * 3
    password.get_property.side_effect = ["", "", "test-only"]
    sb.driver.execute_script.return_value = {
        "email": email, "password": password, "submit": submit, "ready": True,
    }
    with patch.object(api, "observe_site_access", return_value=None):
        assert api._email_login(sb, "fixture@example.invalid", "test-only") == "submitted"
    email.send_keys.assert_not_called()
    assert password.send_keys.call_count == 2
    submit.click.assert_called_once()


def test_allows_a_slow_lobby_without_resubmitting():
    sb = Mock()
    sb.execute_script.return_value = True
    sb.get_current_url.side_effect = [api.LOGIN_URL] * 8 + [api.LOBBY_URL] * 3
    with patch.object(api, "observe_site_access", return_value=None):
        assert api._wait_for_lobby(sb) == "authenticated"
    assert sb.wait.call_count == 4


@pytest.mark.parametrize("first_url", ["about:blank", "chrome-error://chromewebdata/"])
def test_navigation_uses_uc_reconnect_and_retries_only_a_browser_error(first_url):
    from selenium.common.exceptions import TimeoutException

    sb = Mock()
    sb.driver.current_url = first_url

    def landing(_url, _delay):
        if sb.uc_open_with_reconnect.call_count == 1:
            raise TimeoutException()
        sb.driver.current_url = api.LOGIN_URL

    sb.uc_open_with_reconnect.side_effect = landing
    sb.get_current_url.return_value = api.LOGIN_URL
    with patch.object(api, "observe_site_access", return_value=None):
        assert api._navigate_to_native_login(sb) == "login"
    assert [call.args for call in sb.uc_open_with_reconnect.call_args_list] == [(api.LOGIN_URL, 8), (api.LOGIN_URL, 8)]
    sb.driver.set_page_load_timeout.assert_called_once_with(14)
    sb.open.assert_not_called()


@pytest.mark.parametrize(("url", "access", "result"), [
    ("https://accounts.google.com/signin", None, "American Luck opened an unexpected sign-in page"),
    (api.LOGIN_URL, "human_verification", "human_verification"),
    (api.LOGIN_URL, "access_denied", "access_denied"),
])
def test_navigation_never_retries_an_external_redirect_or_access_gate(url, access, result):
    sb = Mock()
    sb.driver.current_url = url
    with patch.object(api, "observe_site_access", return_value=access):
        assert api._navigate_to_native_login(sb) == result
    sb.uc_open_with_reconnect.assert_called_once_with(api.LOGIN_URL, 8)
    sb.wait.assert_not_called()


def test_header_position_must_still_be_get_coins():
    other, coins = Mock(text="Purchase"), Mock(text="GET COINS")
    for button in (other, coins):
        button.get_attribute.return_value = None
    with patch.object(api, "_find_xpath", side_effect=[[other], [other, coins]]):
        assert api._get_coins_button(Mock()) is coins


@pytest.mark.parametrize("locked", [True, False])
def test_ready_popup_wallet_and_guarded_daily_reward(locked):
    sb, button = Mock(), Mock()
    with (
        patch.object(api, "_sign_in", return_value="authenticated"),
        patch.object(api, "checkpoint_wallet") as wallet,
        patch.object(api, "_store_dialog_open", side_effect=[False, False, True]),
        patch.object(api, "_handle_cookie_popup", return_value=False),
        patch.object(api, "_handle_daily_ready_popup", return_value="store_clicked") as ready,
        patch.object(api, "_scroll_store_to_rewards"),
        patch.object(api, "_probe", side_effect=[{"store": True}, True]),
        patch.object(api, "_appears_already_claimed", return_value=locked),
        patch.object(api, "_daily_bonus_card", return_value=None),
        patch.object(api, "_exact_collect_xpath_guarded", return_value=button) as find,
        patch.object(api, "reward_success_signatures", return_value=set()),
        patch.object(api, "wait_for_daily_confirmation", return_value=True) as verify,
    ):
        status, _ = api._run(sb, "fixture", "fixture", Mock())
    wallet.assert_called_once_with("americanluck", sb)
    ready.assert_called_once_with(sb)
    if locked:
        assert status == api.UNAVAILABLE
        find.assert_not_called()
        button.click.assert_not_called()
    else:
        assert status == api.CLAIMED
        button.click.assert_called_once_with()
        verify.assert_called_once()
