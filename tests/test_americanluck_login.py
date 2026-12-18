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
const form = content => '<form>' + content + '</form>';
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
    '<form id="credentials">' + e + '</form><button form="credentials" id="native">Sign in</button>',
    '<form><input autocomplete="username"><input type="password" autocomplete="current-password">'
        + '<button id="native">Continue with email</button></form>',
    form(e.replace('emailAddress', 'different-field') + native),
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
            "<!DOCTYPE html><meta charset=utf-8><div id=surface></div><pre id=answer></pre>"
            "<script>function selectLogin(){" + api._NATIVE_LOGIN_FORM + "}" + scenarios + "</script>"
        )
        dom = subprocess.run(
            [CHROMIUM, "--headless", "--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage",
             f"--user-data-dir={folder}/profile", "--dump-dom", page.as_uri()],
            check=True, capture_output=True, text=True, timeout=25,
        ).stdout
    assert json.loads(re.search(r'<pre id="answer">(.*?)</pre>', dom).group(1)) == [
        ["native", True], None, ["native", False], None, None, None, None, None,
        ["native", True], ["native", True], ["native", True], None,
    ]


def test_auth_waits_for_native_submit_to_enable():
    sb = Mock()
    sb.get_current_url.return_value = api.LOGIN_URL
    email, password, submit = Mock(), Mock(), Mock()
    form = {"email": email, "password": password, "submit": submit}
    sb.driver.execute_script.side_effect = [
        {**form, "ready": False}, {**form, "ready": False}, {**form, "ready": True},
    ]
    with patch.object(api, "observe_site_access", return_value=None):
        assert api._email_login(sb, "fixture@example.invalid", "test-only") == "submitted"
    email.send_keys.assert_called_once_with("fixture@example.invalid")
    password.send_keys.assert_called_once_with("test-only")
    submit.click.assert_called_once_with()
    sb.wait.assert_called_once_with(0.25)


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
