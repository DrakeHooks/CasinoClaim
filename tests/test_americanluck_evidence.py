"""No live session: check capture, redaction, and final delivery on every exit."""
import asyncio
from contextlib import contextmanager
from pathlib import Path
import subprocess
from unittest.mock import Mock, patch

import discord
import pytest

import americanluckAPI as api
import americanluck_evidence as evidence
from test_americanluck_login import CHROMIUM


PNG = evidence.PNG + b"browser-fixture"


def reporter():
    messages = []

    async def send(text, *, file=None):
        messages.append((text, file.filename if file else None, file.fp.read() if file else None))

    return Mock(send=send), messages


@pytest.mark.parametrize("outcome", [api.CLAIMED, api.UNAVAILABLE, api.UNVERIFIED, api.LOGIN_FAILED])
def test_final_screenshot_for_every_browser_status(outcome):
    callback, sent = reporter()
    browser = Mock()

    @contextmanager
    def open_browser(*_):
        yield browser
        assert len(sent) == 1  # Capture before quitting, deliver afterwards.

    with (
        patch.object(api, "read_login", return_value="user@example.invalid:a:b"),
        patch.object(api, "SB"),
        patch.object(api, "balance_browser", open_browser),
        patch.object(api, "_run", return_value=(outcome, "Test outcome.")) as run,
        patch.object(evidence.Evidence, "final_frame", return_value=PNG) as capture,
    ):
        asyncio.run(api.americanluck_uc(None, callback))
    capture.assert_called_once_with(browser)
    assert run.call_args.args[1:3] == ("user@example.invalid", "a:b")
    assert len(sent) == 2
    assert sent[-1] == (outcome + "\nTest outcome.", "americanluck_status.png", PNG)


def test_captures_unexpected_failure_before_browser_closes():
    callback, sent = reporter()
    browser = Mock()
    alive = False

    @contextmanager
    def open_browser(*_):
        nonlocal alive
        alive = True
        yield browser
        alive = False

    def capture(sb):
        assert alive and sb is browser
        return PNG

    with (
        patch.object(api, "read_login", return_value="user@example.invalid:secret"),
        patch.object(api, "SB"),
        patch.object(api, "balance_browser", open_browser),
        patch.object(api, "_run", side_effect=RuntimeError("private-token")),
        patch.object(evidence.Evidence, "final_frame", side_effect=capture),
    ):
        asyncio.run(api.americanluck_uc(None, callback))
    assert sent[-1][0].startswith(api.UNVERIFIED)
    assert "private-token" not in sent[-1][0]
    assert sent[-1][2] == PNG


def test_missing_browser_uses_labeled_diagnostic_png_without_secrets():
    callback, sent = reporter()
    with patch.object(api, "read_login", return_value="missing-colon-secret"), patch.object(api, "SB") as launch:
        asyncio.run(api.americanluck_uc(None, callback))
    launch.assert_not_called()
    assert sent[-1][0].startswith(api.LOGIN_FAILED)
    assert "missing-colon-secret" not in sent[-1][0]
    assert sent[-1][1] == "americanluck_diagnostic.png"
    assert sent[-1][2].startswith(evidence.PNG)


def test_falls_back_to_last_safe_frame_with_clear_label():
    callback, sent = reporter()
    run = evidence.Evidence()
    run.latest = PNG
    asyncio.run(run.send(callback, api.UNVERIFIED, "No confirmation.", current=None))
    assert sent[-1] == (api.UNVERIFIED + "\nNo confirmation. Screenshot from earlier in this run.",
                        "americanluck_earlier.png", PNG)


def test_capture_rejects_redirect_and_checks_mask_after_frame():
    sb = Mock()
    sb.get_current_url.return_value = "https://accounts.google.com/signin"
    assert evidence.capture(sb) is None
    sb.execute_script.assert_not_called()
    sb.get_current_url.return_value = api.LOGIN_URL
    sb.execute_script.side_effect = [True, True, False, None]
    sb.driver.get_screenshot_as_png.return_value = PNG
    assert evidence.capture(sb) is None
    assert sb.execute_script.call_args.args[0] == evidence._RESTORE


def test_capture_falls_back_to_seleniumbase_file_in_private_temp_directory():
    sb = Mock()
    sb.get_current_url.return_value = api.LOGIN_URL
    sb.execute_script.return_value = True
    sb.driver.get_screenshot_as_png.side_effect = RuntimeError()
    sb.save_screenshot.side_effect = lambda file, folder: (Path(folder) / file).write_bytes(PNG)
    assert evidence.capture(sb) == PNG


def test_discord_attachment_rejection_does_not_duplicate_claim_status():
    messages = []

    async def send(text, **kwargs):
        if kwargs:
            raise discord.Forbidden(Mock(status=403, reason="Forbidden"), "No Attach Files")
        messages.append(text)

    asyncio.run(evidence.Evidence().send(Mock(send=send), api.UNVERIFIED, "No confirmation.", current=PNG))
    assert messages == [api.UNVERIFIED + "\nNo confirmation. Discord rejected the image attachment."]


@pytest.mark.skipif(not CHROMIUM, reason="Chromium is required for DOM fixtures")
def test_masks_values_echoed_in_page_text_and_restores_styles(tmp_path):
    page = tmp_path / "fixture.html"
    page.write_text(
        '<!doctype html><input id="user" name="username" value="some-user" style="opacity:.5">'
        '<input type="password" value="fake-password"><p id="error">Error for some-user</p>'
        '<p id="email">test@example.invalid</p><p id="other">Login failed</p><pre id="answer"></pre>'
        '<script>function mask(){' + evidence._MASK + '}function active(){' + evidence._MASK_ACTIVE +
        '}function restore(){' + evidence._RESTORE + '}'
        'const input=document.querySelector("#user");const err=document.querySelector("#error");'
        'const email=document.querySelector("#email");const other=document.querySelector("#other");'
        'const op=e=>getComputedStyle(e).opacity;mask("token");'
        'const result=[active("token"),op(input),op(err),op(email),op(other)];'
        'const newInput=document.createElement("input");document.body.append(newInput);'
        'result.push(active("token"));restore("token");result.push(op(input),op(err));'
        'document.querySelector("#answer").textContent=JSON.stringify(result);</script>',
        encoding="utf-8",
    )
    result = subprocess.run(
        [CHROMIUM, "--headless", "--no-sandbox", "--dump-dom", page.as_uri()],
        capture_output=True, text=True, timeout=25, check=True,
    )
    assert '<pre id="answer">[true,"0","0","0","1",false,"0.5","1"]</pre>' in result.stdout


def test_worker_navigates_on_connected_webdriver_before_checking_the_login_form():
    callback, sent = reporter()
    browser = Mock()
    browser.driver.current_url = api.LOGIN_URL
    browser.get_current_url.return_value = api.LOGIN_URL

    @contextmanager
    def open_browser(*_):
        yield browser

    def login(*_):
        browser.driver.get.assert_called_once_with(api.LOGIN_URL)
        browser.open.assert_not_called()
        return "form test failure"

    with (
        patch.object(api, "read_login", return_value="user@example.invalid:secret"),
        patch.object(api, "SB") as browser_manager,
        patch.object(api, "balance_browser", open_browser),
        patch.object(api, "observe_site_access", return_value=None),
        patch.object(api, "accept_cookie_banner"),
        patch.object(api, "_email_login", side_effect=login),
        patch.object(evidence.Evidence, "final_frame", return_value=PNG),
    ):
        asyncio.run(api.americanluck_uc(None, callback))
    browser_manager.assert_called_once_with(
        browser="chrome", uc=False, headed=True, page_load_strategy="eager",
    )
    assert sent[-1] == (api.LOGIN_FAILED + "\nSign-in stopped: form test failure.",
                        "americanluck_status.png", PNG)
