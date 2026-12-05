import unittest
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import discord

import sportzinoAPI as api


PNG = b"\x89PNG\r\n\x1a\nfixture"


class SportzinoScreenshotTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.sb = MagicMock()
        self.sb.__enter__.return_value = self.sb
        self.sb.get_current_url.return_value = "https://sportzino.com/"
        self.sb.driver.get_screenshot_as_png.return_value = PNG
        self.mask = object()
        self.sb.execute_script.side_effect = lambda js, *args: (
            self.mask if js == api._STATUS_MASK else True
        )
        self.channel = AsyncMock()
        self.messages = []

        async def receive(status, *, file=None):
            self.messages.append((status, (file.filename, file.fp.read()) if file else None))

        self.channel.send.side_effect = receive

    async def test_unverified_attaches_png_with_standard_caption(self):
        await api._send_screenshot(self.sb, self.channel, "No receipt", "sportzino_unverified")
        self.assertEqual(self.messages, [
            ("Sportzino Daily Bonus Unverified.", ("sportzino_unverified.png", PNG)),
        ])
        self.sb.save_screenshot.assert_not_called()
        self.sb.execute_script.assert_called_with("arguments[0].remove();", self.mask)

    async def test_file_capture_fallback_uses_separate_filename_and_folder(self):
        self.sb.driver.get_screenshot_as_png.side_effect = RuntimeError("driver not ready")

        def save(filename, *, folder):
            self.assertEqual(filename, "status.png")
            Path(folder, filename).write_bytes(PNG)
            self.capture_folder = Path(folder)

        self.sb.save_screenshot.side_effect = save
        await api._send_screenshot(self.sb, self.channel, "No receipt", "sportzino_unverified")
        self.assertEqual(self.messages[0][1], ("sportzino_unverified.png", PNG))
        self.assertFalse(self.capture_folder.exists())

    async def test_mask_loss_discards_capture(self):
        self.sb.execute_script.side_effect = [self.mask, True, False, None]
        await api._send_screenshot(self.sb, self.channel, "No receipt", "sportzino_unverified")
        self.assertEqual(self.messages, [("Sportzino Daily Bonus Unverified.", None)])
        self.sb.execute_script.assert_called_with("arguments[0].remove();", self.mask)

    async def test_redirect_discards_capture(self):
        def redirected():
            self.sb.get_current_url.return_value = "https://accounts.google.com/"
            return PNG
        self.sb.driver.get_screenshot_as_png.side_effect = redirected
        await api._send_screenshot(self.sb, self.channel, "No receipt", "sportzino_unverified")
        self.assertEqual(self.messages, [("Sportzino Daily Bonus Unverified.", None)])

    async def test_http_rejection_falls_back_to_text(self):
        response = MagicMock(status=403, reason="Forbidden")
        self.channel.send.side_effect = [discord.Forbidden(response, "Missing Permissions"), None]
        await api._send_screenshot(self.sb, self.channel, "No receipt", "sportzino_unverified")
        first, last = self.channel.send.await_args_list
        self.assertIn("file", first.kwargs)
        self.assertEqual(last.args, ("Sportzino Daily Bonus Unverified.",))
        self.assertFalse(last.kwargs)

    async def test_flow_crash_captures_before_the_browser_closes(self):
        def capture():
            self.sb.__exit__.assert_not_called()
            return PNG
        self.sb.driver.get_screenshot_as_png.side_effect = capture
        with patch.multiple(
            api, SB=MagicMock(return_value=self.sb), SPORTZINO_CRED="test@example.test:fixture",
            _login=MagicMock(side_effect=RuntimeError("fixture crash")),
        ):
            await api.Sportzino(None, None, self.channel)
        self.sb.__exit__.assert_called_once()
        self.assertEqual(self.messages, [
            ("Sportzino Daily Bonus Unverified.", ("sportzino_error.png", PNG)),
        ])

    async def test_normal_unverified_worker_result_captures_from_live_browser(self):
        with patch.multiple(
            api, SB=MagicMock(return_value=self.sb), SPORTZINO_CRED="test@example.test:fixture",
            _login=MagicMock(return_value={"status": "authenticated"}),
            _page_snapshot=MagicMock(return_value={"url": "https://sportzino.com/"}),
            _handle_cookie_consent=MagicMock(), _close_popups_before_rewards=MagicMock(),
            _is_login_page=MagicMock(return_value=False), _open_rewards=MagicMock(return_value=True),
            _rewards_dialog_open=MagicMock(return_value=True),
            _current_state=MagicMock(return_value={"status": "ready"}),
            _daily_claim_observation=MagicMock(return_value={}),
            reward_success_signatures=MagicMock(return_value=set()),
            _click_daily_collect=MagicMock(return_value={"score": 99}),
            _wait_for_claim_result=MagicMock(return_value={"status": "unverified"}),
        ):
            await api.Sportzino(None, None, self.channel)
        self.assertEqual(self.messages, [
            ("Sportzino Daily Bonus Unverified.", ("sportzino_unverified.png", PNG)),
        ])


if __name__ == "__main__":
    unittest.main()
