import unittest
from pathlib import Path

import discord
from unittest.mock import AsyncMock, Mock, patch

from selenium.common.exceptions import TimeoutException, WebDriverException

import funrizeAPI as api


class Driver:
    def __init__(self, pages):
        self.pages = pages
        self.current_url = "about:blank"
        self.visits = []

    def get(self, url):
        self.visits.append(url)
        self.current_url = url

    def execute_script(self, script, *args):
        return {"title": "Funrize", "body": self.pages.get(self.current_url, "")}


class FunrizeAccessTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        for replacement in (
            patch.object(api.asyncio, "sleep", new_callable=AsyncMock),
            patch.object(api, "read_login", return_value="example@example.test:secret"),
        ):
            replacement.start()
            self.addCleanup(replacement.stop)
        self.channel = Mock(send=AsyncMock())

    async def test_stop_at_human_check_without_probing_claim_or_login(self):
        driver = Driver({api.STORE_URL: "Performing security verification. Please verify you are human."})
        with patch.object(api, "wait_clickable") as wait:
            await api.funrize_flow(None, driver, self.channel)
        wait.assert_not_called()
        self.assertEqual(driver.visits, [api.STORE_URL])
        self.channel.send.assert_awaited_once_with(
            "[Funrize] Human Verification Required. No further attempts this run."
        )

    async def test_already_blocked_same_site_is_not_reloaded(self):
        driver = Driver({api.SITE_URL: "Sorry, you have been blocked."})
        driver.current_url = api.SITE_URL
        await api.funrize_casino(None, driver, self.channel)
        self.assertEqual(driver.visits, [])
        self.channel.send.assert_awaited_once_with(
            "Funrize Access Blocked by Site. No further attempts this run."
        )

    async def test_missing_reward_after_login_does_not_repeat_login(self):
        driver = Driver({})
        def surface(_, mode):
            if mode == "popup" and driver.visits == [api.STORE_URL]:
                return {"state": "login"}
            return {"state": "idle"}
        with (patch.object(api, "_surface", side_effect=surface),
              patch.object(api, "wait_clickable", return_value=Mock()),
              patch.object(api, "safe_click"), patch.object(api, "wait_present", return_value=Mock())):
            await api.funrize_flow(None, driver, self.channel)
        self.assertEqual(driver.visits, [api.STORE_URL, api.SITE_URL, api.STORE_URL])
        self.assertTrue(self.channel.send.await_args.args[0].startswith("Funrize Daily Bonus Unverified."))

    async def test_unverified_overlay_attaches_masked_current_png(self):
        png = b"\x89PNG\r\n\x1a\nfixture"
        driver = Driver({})
        driver.current_url = api.STORE_URL
        seen = []

        def scripts(script, *args):
            if script == api.FUNRIZE_SURFACE:
                return {"state": "safe" if args == ("evidence",) else "overlay"}
            if script == api._MASK_INPUTS:
                seen.append("mask")
                return True
            if script == api._MASK_ACTIVE:
                return True
            if script == api._RESTORE_INPUTS:
                seen.append("restore")
            return {}

        def screenshot():
            self.assertEqual(seen, ["mask"])
            seen.append("capture")
            return png

        async def sent(message, file=None):
            self.assertEqual(message, "Funrize Daily Bonus Unverified.")
            self.assertEqual(file.filename, "funrize_unverified.png")
            self.assertEqual(file.fp.read(), png)
            self.assertEqual(seen, ["mask", "capture", "restore"])

        driver.execute_script = scripts
        driver.get_screenshot_as_png = screenshot
        self.channel.send.side_effect = sent
        self.assertFalse(await api._after_popup_check(driver, self.channel))
        self.channel.send.assert_awaited_once()

    def evidence_driver(self):
        driver = Driver({})
        driver.current_url = api.STORE_URL
        driver.execute_script = Mock(side_effect=lambda script, *args:
            True if script in (api._MASK_INPUTS, api._MASK_ACTIVE)
            else {"state": "safe" if args == ("evidence",) else "clear"} if script == api.FUNRIZE_SURFACE else {})
        driver.get_screenshot_as_png = Mock(return_value=api._PNG + b"fixture")
        driver.save_screenshot = Mock(return_value=False)
        return driver

    async def test_screenshot_falls_back_to_native_file_and_restores(self):
        driver = self.evidence_driver()
        driver.get_screenshot_as_png.side_effect = WebDriverException("unavailable")
        def save(path):
            Path(path).write_bytes(api._PNG + b"file-fixture")
            return True
        driver.save_screenshot.side_effect = save
        async def sent(text, *, file):
            self.assertEqual(text, "Funrize Daily Bonus Unverified.")
            self.assertEqual(file.fp.read(), api._PNG + b"file-fixture")
        self.channel.send.side_effect = sent
        await api._send_unverified(driver, self.channel)
        self.channel.send.assert_awaited_once()
        driver.save_screenshot.assert_called_once()
        token = next(c.args[1] for c in driver.execute_script.call_args_list if c.args[0] == api._MASK_INPUTS)
        driver.execute_script.assert_called_with(api._RESTORE_INPUTS, token)

    async def test_browser_loss_uses_only_this_runs_redacted_checkpoint(self):
        driver = self.evidence_driver()
        async def runner(*_args, **_kwargs):
            api._remember_screenshot(driver)
            driver.get_screenshot_as_png.side_effect = WebDriverException("closed")
            driver.current_url = "https://example.test/account"
            await api._send_unverified(driver, self.channel)
        async def sent(message, *, file):
            self.assertIn("earlier Funrize screen from this run", message)
            self.assertEqual(file.filename, "funrize_unverified_earlier.png")
            self.assertEqual(file.fp.read(), api._PNG + b"fixture")
        self.channel.send.side_effect = sent
        with patch.object(api, "_daily_flow", side_effect=runner):
            await api.funrize_flow(None, driver, self.channel)
        self.assertIsNone(api._EVIDENCE.get())
        driver.get_screenshot_as_png.assert_called_once()
        driver.save_screenshot.assert_not_called()

    async def test_discord_attachment_rejection_preserves_status(self):
        driver = self.evidence_driver()
        denied = discord.Forbidden(Mock(status=403, reason="Forbidden"), {"code": 50013})
        self.channel.send.side_effect = [denied, None]
        await api._send_unverified(driver, self.channel)
        self.assertIsNotNone(self.channel.send.await_args_list[0].kwargs.get("file"))
        self.assertIn("Attach Files permission", self.channel.send.await_args.args[0])

    async def test_screenshot_is_discarded_if_mask_lost_mid_capture(self):
        driver = self.evidence_driver()
        def script(operation, *args):
            if operation == api._MASK_ACTIVE:
                return driver.get_screenshot_as_png.call_count == 0
            if operation == api._MASK_INPUTS:
                return True
            return {"state": "safe"} if operation == api.FUNRIZE_SURFACE else {}
        driver.execute_script.side_effect = script
        await api._send_unverified(driver, self.channel)
        self.assertIn("not a screenshot", self.channel.send.await_args.args[0])
        self.assertEqual(self.channel.send.await_args.kwargs["file"].filename, "funrize_run_diagnostic.png")
        driver.save_screenshot.assert_not_called()

    async def test_unverified_does_not_capture_offsite_or_access_check(self):
        for url, body in [("https://example.test/login", ""), (api.STORE_URL, "Sorry, you have been blocked.")]:
            with self.subTest(url=url):
                driver = Driver({url: body})
                driver.current_url = url
                driver.get_screenshot_as_png = Mock()
                await api._send_unverified(driver, self.channel)
                driver.get_screenshot_as_png.assert_not_called()

    async def test_browser_image_survives_missing_reward_probe_then_navigation(self):
        driver = self.evidence_driver()
        driver.current_url = "https://funrize.com/en-US/rewards/"
        def scripts(script, *args):
            if script == api.FUNRIZE_SURFACE:
                return {"state": "safe"} if args == ("evidence",) else {}
            return True if script in (api._MASK_INPUTS, api._MASK_ACTIVE) else {}
        driver.execute_script.side_effect = scripts
        def broken_navigation(url):
            driver.current_url = "https://funrize.com/unknown"
            raise WebDriverException("fixture: browser navigation failed")
        driver.get = Mock(side_effect=broken_navigation)
        async def sent(text, *, file):
            self.assertIn("earlier Funrize screen", text)
            self.assertEqual(file.fp.read(), api._PNG + b"fixture")
        self.channel.send.side_effect = sent
        await api.funrize_flow(None, driver, self.channel)
        driver.get.assert_called_once_with(api.STORE_URL)
        driver.get_screenshot_as_png.assert_called_once()
        self.channel.send.assert_awaited_once()

    async def test_no_browser_image_attaches_valid_diagnostic_png(self):
        driver = self.evidence_driver()
        driver.get_screenshot_as_png.side_effect = WebDriverException("session gone")
        async def sent(text, *, file):
            self.assertIn("not a screenshot", text)
            self.assertEqual(file.filename, "funrize_run_diagnostic.png")
            with api.Image.open(file.fp) as diagnostic:
                self.assertEqual(diagnostic.format, "PNG")
                diagnostic.verify()
        self.channel.send.side_effect = sent
        await api._send_unverified(driver, self.channel)
        self.channel.send.assert_awaited_once()

    async def test_human_check_after_submit_stops_before_store_navigation(self):
        driver = Driver({})
        password = Mock()
        password.send_keys.side_effect = lambda *_: driver.pages.update({
            api.SITE_URL: "Performing security verification. Please verify you are human.",
        })
        with (patch.object(api, "wait_clickable", return_value=Mock()),
              patch.object(api, "safe_click"),
              patch.object(api, "wait_present", side_effect=[Mock(), password])):
            await api.funrize_casino(None, driver, self.channel)
        self.assertEqual(driver.visits, [api.SITE_URL])
        self.channel.send.assert_awaited_once_with(
            "[Funrize] Human Verification Required. No further attempts this run."
        )

    async def test_login_timeout_uses_bracketed_label(self):
        driver = Driver({})
        with (patch.object(api, "wait_clickable", side_effect=TimeoutException()),
              patch.object(api, "send_screenshot", new_callable=AsyncMock) as screenshot):
            await api.funrize_casino(None, driver, self.channel)
        self.channel.send.assert_awaited_once_with("[Funrize] login timed out, will retry later.")
        screenshot.assert_awaited_once()

    async def test_login_stops_after_redirect_before_touching_fields(self):
        driver = Driver({})
        driver.get = Mock(side_effect=lambda _: setattr(driver, "current_url", "https://example.test/login"))
        with patch.object(api, "wait_clickable") as wait:
            await api.funrize_casino(None, driver, self.channel)
        wait.assert_not_called()
        self.channel.send.assert_awaited_once_with("Funrize Stopped: Unexpected Navigation.")
