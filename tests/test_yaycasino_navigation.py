"""Offline regressions for the shipped first-party countdown boundaries.

The former login-scan state machine was removed from the adapter. These tests
exercise the guards and reporting helpers that still exist, without running the
login browser or any CAPTCHA/claim steps.
"""
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

import yaycasinoAPI as api


class YayCountdownNavigationTests(unittest.TestCase):
    def setUp(self):
        self.browser = Mock()
        self.browser.get_current_url.return_value = api.LOBBY_URL

    def test_origin_validation_is_exact(self):
        for url in (
            "http://www.yaycasino.com/login",
            "https://yaycasino.com.evil.test/login",
            "https://evil.test/yaycasino.com",
            "https://www.yaycasino.com:8443/login",
            "https://someone@www.yaycasino.com/login",
            "https://someone:secret@yaycasino.com/lobby",
            "https://yaycasino.com:invalid/lobby",
            "about:blank",
        ):
            with self.subTest(url=url), self.assertRaisesRegex(RuntimeError, "Unexpected YayCasino navigation"):
                self.browser.get_current_url.return_value = url
                api._require_yay_origin(self.browser)
        for url in ("https://yaycasino.com/login", "https://www.yaycasino.com:443/lobby"):
            with self.subTest(url=url):
                self.browser.get_current_url.return_value = url
                api._require_yay_origin(self.browser)

    def test_no_countdown_scan_when_browser_is_offsite(self):
        self.browser.get_current_url.return_value = "https://accounts.google.com/"
        with self.assertRaisesRegex(RuntimeError, "Unexpected YayCasino navigation"):
            api._read_daily_countdown(self.browser)
        self.browser.execute_script.assert_not_called()

    def test_countdown_is_discarded_if_origin_changes_during_scan(self):
        self.browser.get_current_url.side_effect = [api.LOBBY_URL, "https://accounts.google.com/"]
        self.browser.execute_script.return_value = ["Unlocks in 21h 26m 58s"]
        with self.assertRaisesRegex(RuntimeError, "Unexpected YayCasino navigation"):
            api._read_daily_countdown(self.browser)
        self.browser.execute_script.assert_called_once_with(api._DAILY_TIMER_SCAN, api.COUNTDOWN_XPATH)

    def test_scan_error_only_falls_back_if_still_on_yay(self):
        self.browser.execute_script.side_effect = RuntimeError("closed target")
        self.assertIsNone(api._read_daily_countdown(self.browser))
        self.browser.get_current_url.side_effect = [api.LOBBY_URL, "about:blank"]
        with self.assertRaisesRegex(RuntimeError, "Unexpected YayCasino navigation"):
            api._read_daily_countdown(self.browser)

    def test_countdown_requires_one_valid_positive_locked_timer(self):
        for payload, expected in [
            (["Unlocks in 21h 26m 58s"], "21:26:58"),
            (["Unlocks in 59s"], "00:00:59"),
            (["Unlocks in 09:05:03"], "09:05:03"),
            (["Unlocks in 00:00:00"], None),
            (["Unlocks in 21h 61m 00s"], None),
            (["Google Connect unlocks in 3h"], None),
            (["Unlocks in 1h", "Unlocks in 2h"], None),
            ([], None),
            ("Unlocks in 1h", None),
        ]:
            with self.subTest(payload=payload):
                self.browser.execute_script.return_value = payload
                self.assertEqual(api._read_daily_countdown(self.browser), expected)

    def test_post_claim_poll_records_one_stable_origin_reading(self):
        self.browser.execute_script.side_effect = [[], ["Unlocks in 12h 20m 3s"]]
        with patch.object(api, "record_yay_claim_countdown") as save:
            api._record_post_claim_countdown(self.browser)
        save.assert_called_once_with("12:20:03")
        self.browser.wait.assert_called_once_with(0.35)

    def test_post_claim_poll_stops_at_origin_change_without_recording(self):
        self.browser.get_current_url.side_effect = [api.LOBBY_URL, "https://accounts.google.com/"]
        self.browser.execute_script.return_value = ["Unlocks in 1h"]
        with patch.object(api, "record_yay_claim_countdown") as save:
            api._record_post_claim_countdown(self.browser)
        save.assert_not_called()
        self.browser.wait.assert_not_called()


class YayStatusAttachmentTests(unittest.IsolatedAsyncioTestCase):
    async def test_status_screenshot_is_attached_once_and_temporary_file_removed(self):
        browser = Mock()
        channel = AsyncMock()
        paths = []

        def screenshot(raw_path):
            path = Path(raw_path)
            paths.append(path)
            path.write_bytes(b"fixture")

        browser.save_screenshot.side_effect = screenshot

        async def received(caption, *, file):
            try:
                self.assertEqual(caption, "Fixture status")
                self.assertTrue(file.filename.startswith("yay_fixture_"))
                self.assertEqual(file.fp.read(), b"fixture")
            finally:
                file.close()

        channel.send.side_effect = received
        await api._send_status_shot(browser, channel, "Fixture status", "yay_fixture")
        channel.send.assert_awaited_once()
        self.assertEqual(len(paths), 1)
        self.assertFalse(paths[0].exists())

    async def test_capture_error_falls_back_to_text_and_cleans_up(self):
        browser = Mock()
        channel = AsyncMock()
        browser.save_screenshot.side_effect = OSError("fixture capture error")
        await api._send_status_shot(browser, channel, "Fixture status", "yay_fixture")
        channel.send.assert_awaited_once_with("Fixture status")
        self.assertFalse(Path(browser.save_screenshot.call_args.args[0]).exists())
