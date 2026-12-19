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
        self.sb.execute_script.return_value = True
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
        start, *_, finish = self.sb.execute_script.call_args_list
        self.assertEqual(start.args[0], api._STATUS_MASK)
        self.assertEqual(finish.args, (api._STATUS_RESTORE, start.args[1]))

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
        self.sb.execute_script.side_effect = [True, True, False, None]
        await api._send_screenshot(self.sb, self.channel, "No receipt", "sportzino_unverified")
        self.assertEqual(self.messages, [("Sportzino Daily Bonus Unverified.\nNo safe Sportzino screenshot was available.", None)])
        start, *_, finish = self.sb.execute_script.call_args_list
        self.assertEqual(start.args[0], api._STATUS_MASK)
        self.assertEqual(finish.args, (api._STATUS_RESTORE, start.args[1]))

    async def test_redirect_discards_capture(self):
        def redirected():
            self.sb.get_current_url.return_value = "https://accounts.google.com/"
            return PNG
        self.sb.driver.get_screenshot_as_png.side_effect = redirected
        await api._send_screenshot(self.sb, self.channel, "No receipt", "sportzino_unverified")
        self.assertEqual(self.messages, [("Sportzino Daily Bonus Unverified.\nNo safe Sportzino screenshot was available.", None)])

    async def test_http_rejection_falls_back_to_text(self):
        response = MagicMock(status=403, reason="Forbidden")
        self.channel.send.side_effect = [discord.Forbidden(response, "Missing Permissions"), None]
        await api._send_screenshot(self.sb, self.channel, "No receipt", "sportzino_unverified")
        first, last = self.channel.send.await_args_list
        self.assertIn("file", first.kwargs)
        self.assertEqual(last.args, ("Sportzino Daily Bonus Unverified.\nDiscord rejected the screenshot attachment.",))
        self.assertFalse(last.kwargs)

    async def test_flow_crash_captures_before_the_browser_closes(self):
        def capture():
            self.sb.__exit__.assert_not_called()
            return PNG
        self.sb.driver.get_screenshot_as_png.side_effect = capture
        with patch.multiple(
            api, SB=MagicMock(return_value=self.sb), read_login=lambda _: "test@example.test:fixture",
            _login=MagicMock(side_effect=RuntimeError("fixture crash")),
        ):
            await api.Sportzino(None, None, self.channel)
        self.sb.__exit__.assert_called_once()
        self.assertEqual(self.messages, [
            ("Sportzino Login Failed.", ("sportzino_login_failed.png", PNG)),
        ])

    async def test_login_failures_attach_the_current_redacted_screen(self):
        self.sb.get_current_url.return_value = "https://sportzino.com/login"
        for outcome in ("login_fields_missing", "login_typing_failed", "submit_failed", "login_error", "login_pending"):
            with self.subTest(outcome=outcome):
                self.messages.clear()
                with patch.multiple(
                    api, SB=MagicMock(return_value=self.sb), read_login=lambda _: "person@example.test:fixture",
                    _login=MagicMock(return_value={"status": outcome, "reason": "fixture"}),
                ):
                    await api.Sportzino(None, None, self.channel)
                self.assertEqual(self.messages, [
                    ("Sportzino Login Failed.", ("sportzino_login_failed.png", PNG)),
                ])

    async def test_login_redirect_sends_only_the_earlier_first_party_frame(self):
        def lose_origin(sb, username, password, *, checkpoint):
            sb.get_current_url.return_value = "https://sportzino.com/login"
            checkpoint()
            sb.get_current_url.return_value = "https://accounts.google.com/"
            return {"status": "login_pending", "reason": "fixture"}

        with patch.multiple(
            api, SB=MagicMock(return_value=self.sb), read_login=lambda _: "person@example.test:fixture",
            _login=MagicMock(side_effect=lose_origin),
        ):
            await api.Sportzino(None, None, self.channel)
        self.sb.driver.get_screenshot_as_png.assert_called_once()
        self.assertEqual(self.messages, [
            ("Sportzino Login Failed.\nScreenshot: earlier Sportzino screen.",
             ("sportzino_login_failed_earlier.png", PNG)),
        ])

    async def test_login_failure_explains_a_discord_attachment_rejection(self):
        response = MagicMock(status=403, reason="Forbidden")
        self.channel.send.side_effect = [discord.Forbidden(response, "Missing Permissions"), None]
        await api._send_screenshot(self.sb, self.channel, "Login timed out", "sportzino_login_failed")
        self.assertIn("file", self.channel.send.await_args_list[0].kwargs)
        self.assertEqual(self.channel.send.await_args.args, (
            "Sportzino Login Failed.\nDiscord rejected the screenshot attachment.",
        ))

    async def test_login_does_not_capture_a_checkout_redirect(self):
        self.sb.get_current_url.return_value = "https://sportzino.com/checkout"
        await api._send_screenshot(self.sb, self.channel, "Unexpected route", "sportzino_login_failed")
        self.sb.driver.get_screenshot_as_png.assert_not_called()
        self.assertEqual(self.messages, [
            ("Sportzino Login Failed.\nNo safe Sportzino screenshot was available.", None),
        ])

    async def test_missing_credentials_gives_status_instead_of_silence(self):
        with patch.multiple(api, SB=MagicMock(), read_login=lambda _: ""):
            await api.Sportzino(None, None, self.channel)
            api.SB.assert_not_called()
        self.assertEqual(self.messages, [
            ("Sportzino Login Failed. Missing Sportzino credentials; no browser was opened.", None),
        ])

    def test_login_checkpoint_is_saved_before_first_field_lookup(self):
        checkpoint = MagicMock()
        self.sb.wait_for_element_visible.side_effect = RuntimeError("field not found")
        with patch.object(api, "_handle_cookie_consent"):
            outcome = api._login(self.sb, "person@example.test", "fixture", checkpoint=checkpoint)
        self.assertEqual(outcome["status"], "login_fields_missing")
        checkpoint.assert_called_once_with()
        self.sb.get_attribute.assert_not_called()
        self.sb.type.assert_not_called()

    def ready_worker(self, result):
        return patch.multiple(
            api, SB=MagicMock(return_value=self.sb), read_login=lambda _: "test@example.test:fixture",
            _login=MagicMock(return_value={"status": "authenticated"}),
            _page_snapshot=MagicMock(return_value={"url": "https://sportzino.com/"}),
            _handle_cookie_consent=MagicMock(), _close_popups_before_rewards=MagicMock(),
            _is_login_page=MagicMock(return_value=False), _open_rewards=MagicMock(return_value=True),
            _rewards_dialog_open=MagicMock(return_value=True),
            _current_state=MagicMock(return_value={"status": "ready"}),
            _daily_claim_observation=MagicMock(return_value={}),
            _daily_receipts=MagicMock(return_value=set()),
            _click_daily_collect=MagicMock(return_value={"score": 99}),
            _wait_for_claim_result=MagicMock(side_effect=result),
        )

    async def test_claimed_uses_receipt_frame_after_coin_store_is_closed(self):
        receipt = PNG + b"verified-receipt"
        states = iter([set(), {"New scoped receipt"}, {"New scoped receipt"}, {"New scoped receipt"}])

        def verify(sb, before, timeout, *, on_verified):
            # The receipt takes over the lobby, not the Coin Store.
            return original(sb, before, timeout, on_verified=on_verified)

        original = api._wait_for_claim_result
        self.sb.driver.get_screenshot_as_png.side_effect = [PNG, PNG, receipt]
        with self.ready_worker(verify), \
             patch.object(api, "_rewards_dialog_open", side_effect=[True, False]), \
             patch.object(api, "_current_state", side_effect=[{"status": "rewards"}, {"status": "overlay"}]), \
             patch.object(api, "_daily_receipts", side_effect=lambda *args: next(states)):
            await api.Sportzino(None, None, self.channel)
        self.assertEqual(self.messages, [
            ("Sportzino Daily Bonus Claimed!", ("sportzino_claimed.png", receipt)),
        ])

    async def test_receipt_that_disappears_during_capture_is_not_labeled_confirmation(self):
        original = api._wait_for_claim_result
        states = iter([set(), {"New scoped receipt"}, {"New scoped receipt"}, set()])
        self.sb.driver.get_screenshot_as_png.side_effect = [PNG, PNG, PNG + b"blank"]
        with self.ready_worker(original), \
             patch.object(api, "_current_state", side_effect=[{"status": "rewards"}, {"status": "overlay"}]), \
             patch.object(api, "_daily_receipts", side_effect=lambda *args: next(states)):
            await api.Sportzino(None, None, self.channel)
        self.assertEqual(self.messages, [
            ("Sportzino Daily Bonus Claimed!\nScreenshot: earlier Sportzino screen.",
             ("sportzino_claimed_earlier.png", PNG)),
        ])

    async def test_normal_unverified_worker_result_captures_from_live_browser(self):
        with self.ready_worker(lambda *args, **kwargs: {"status": "unverified"}):
            await api.Sportzino(None, None, self.channel)
        self.assertEqual(self.messages, [
            ("Sportzino Daily Bonus Unverified.", ("sportzino_unverified.png", PNG)),
        ])

    async def test_redirect_after_claim_uses_earlier_redacted_rewards_screen(self):
        def redirect(*args, **kwargs):
            self.sb.get_current_url.return_value = "https://accounts.google.com/"
            return {"status": "unverified"}

        earlier_rewards = PNG + b"rewards"
        self.sb.driver.get_screenshot_as_png.side_effect = [PNG, earlier_rewards]
        with self.ready_worker(redirect):
            await api.Sportzino(None, None, self.channel)
        self.assertEqual(self.sb.driver.get_screenshot_as_png.call_count, 2)
        self.assertEqual(self.messages, [
            ("Sportzino Daily Bonus Unverified.\nScreenshot: earlier Sportzino screen.",
             ("sportzino_unverified_earlier.png", earlier_rewards)),
        ])

    async def test_checkout_is_not_captured_and_uses_same_run_checkpoint(self):
        with self.ready_worker(lambda *args, **kwargs: {"status": "checkout"}):
            await api.Sportzino(None, None, self.channel)
        self.assertEqual(self.sb.driver.get_screenshot_as_png.call_count, 2)
        self.assertEqual(self.messages[0][1], ("sportzino_checkout_false_positive_earlier.png", PNG))

    async def test_dead_driver_keeps_lobby_checkpoint_if_rewards_capture_fails(self):
        def lose_session(*args, **kwargs):
            self.sb.get_current_url.side_effect = RuntimeError("session ended")
            raise RuntimeError("could not verify")

        def responsive_once(*args):
            responsive_once.calls += 1
            return responsive_once.calls <= 3 or args[0] == api._STATUS_RESTORE
        responsive_once.calls = 0
        self.sb.execute_script.side_effect = responsive_once
        with self.ready_worker(lose_session):
            await api.Sportzino(None, None, self.channel)
        self.assertEqual(self.sb.driver.get_screenshot_as_png.call_count, 1)
        self.assertEqual(self.messages[0][1], ("sportzino_error_earlier.png", PNG))

    async def test_pre_rewards_redirect_keeps_lobby_picture(self):
        def opening_rewards(_sb):
            self.sb.get_current_url.return_value = "https://accounts.google.com/"
            return False

        with self.ready_worker(lambda *args, **kwargs: {"status": "unverified"}), \
             patch.object(api, "_open_rewards", side_effect=opening_rewards):
            await api.Sportzino(None, None, self.channel)
        self.assertEqual(self.sb.driver.get_screenshot_as_png.call_count, 1)
        self.assertEqual(self.messages[0][1], ("sportzino_rewards_missing_earlier.png", PNG))


if __name__ == "__main__":
    unittest.main()
