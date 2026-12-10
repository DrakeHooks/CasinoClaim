import unittest
from unittest.mock import AsyncMock, MagicMock, call, patch

import yaycasinoAPI as api


PNG = b"\x89PNG\r\n\x1a\nfixture"


class YayNavigationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.sb = MagicMock()
        self.sb.__enter__.return_value = self.sb
        self.url = api.LOGIN_URL
        self.sb.get_current_url.side_effect = lambda: self.url
        self.email = MagicMock()
        self.password = MagicMock()
        self.rewards = MagicMock()
        self.submit = MagicMock()
        self.sb.wait_for_element_visible.return_value = self.rewards
        self.channel = AsyncMock()
        self.mask = object()
        self.form = {"email": self.email, "password": self.password, "submit": self.submit, "ready": True}
        self.force_missing_form = False
        self.verification = False
        self.daily_timer = []
        self.force_enter_failure = False
        self.authenticated = False
        self.rejected = False
        self.stay_on_login = False

        def script_result(script, *_):
            if script == api._DAILY_TIMER_SCAN:
                return self.daily_timer
            if script == api._LOGIN_SCAN:
                signed_in = self.authenticated or (self.completed_signin() and not self.stay_on_login)
                return {
                    "form": None if self.force_missing_form or signed_in else self.form,
                    "verification": self.verification,
                    "signedIn": signed_in,
                    "rejected": self.rejected,
                }
            return self.mask if script == api._LOGIN_SHOT_MASK else True

        self.sb.execute_script.side_effect = script_result
        self.sb.driver.get_screenshot_as_png.return_value = PNG
        self.collect = MagicMock()
        replacements = {
            "SB": MagicMock(return_value=self.sb),
            "read_login": MagicMock(return_value="person@example.test:sample:password"),
            "accept_cookie_banner": MagicMock(return_value=False),
            "close_google_prompt": MagicMock(return_value=False),
            "daily_card_snapshot": MagicMock(return_value={
                "card": {"button": self.collect, "enabled": 1, "unavailable": False},
            }),
            "reward_success_signatures": MagicMock(return_value=set()),
            "wait_for_daily_confirmation": MagicMock(return_value=True),
            "_send_post_claim": AsyncMock(),
        }
        self.replacements = replacements
        patches = patch.multiple(api, **replacements)
        patches.start()
        self.addCleanup(patches.stop)

    def completed_signin(self):
        return ((not self.force_enter_failure and call(api.Keys.ENTER) in self.password.send_keys.call_args_list)
                or self.submit.click.called)

    async def test_initial_google_redirect_stops_without_typing_or_screenshot(self):
        self.url = "https://accounts.google.com/"
        await api.yaycasino_uc(None, self.channel)
        self.email.send_keys.assert_not_called()
        self.password.send_keys.assert_not_called()
        self.sb.save_screenshot.assert_not_called()
        self.sb.driver.get_screenshot_as_png.assert_not_called()
        self.replacements["accept_cookie_banner"].assert_not_called()
        self.channel.send.assert_awaited_with(api.UNEXPECTED_NAVIGATION)

    async def test_redirect_during_lookup_does_not_fill_returned_element(self):
        script_result = self.sb.execute_script.side_effect
        def redirected(script, *args):
            if script == api._LOGIN_SCAN:
                self.url = "https://accounts.google.com/"
            return script_result(script, *args)
        self.sb.execute_script.side_effect = redirected
        await api.yaycasino_uc(None, self.channel)
        self.email.clear.assert_not_called()
        self.email.send_keys.assert_not_called()
        self.password.send_keys.assert_not_called()
        self.channel.send.assert_awaited_with(api.UNEXPECTED_NAVIGATION)

    async def test_redirect_after_email_stops_before_password(self):
        self.email.send_keys.side_effect = lambda *_: setattr(self, "url", "https://accounts.google.com/")
        await api.yaycasino_uc(None, self.channel)
        self.email.send_keys.assert_called_once_with("person@example.test")
        self.password.send_keys.assert_not_called()
        self.sb.save_screenshot.assert_not_called()
        self.channel.send.assert_awaited_with(api.UNEXPECTED_NAVIGATION)

    async def test_redirect_from_rewards_does_not_scan_or_collect(self):
        self.rewards.click.side_effect = lambda: setattr(self, "url", "https://www.google.com/")
        await api.yaycasino_uc(None, self.channel)
        self.replacements["daily_card_snapshot"].assert_not_called()
        self.collect.click.assert_not_called()
        self.sb.save_screenshot.assert_not_called()
        self.channel.send.assert_awaited_with(api.UNEXPECTED_NAVIGATION)

    async def test_country_gate_or_auth_redirect_before_confirmation_is_reported_as_navigation(self):
        self.collect.click.side_effect = lambda: setattr(self, "url", "https://accounts.google.com/")
        await api.yaycasino_uc(None, self.channel)
        self.collect.click.assert_called_once()
        self.replacements["wait_for_daily_confirmation"].assert_not_called()
        self.replacements["_send_post_claim"].assert_not_awaited()
        self.channel.send.assert_awaited_with(api.UNEXPECTED_NAVIGATION)

    async def test_normal_first_party_email_and_claim_flow(self):
        self.password.send_keys.side_effect = lambda value: setattr(self, "url", "https://yaycasino.com/lobby") if value == api.Keys.ENTER else None
        await api.yaycasino_uc(None, self.channel)
        self.email.send_keys.assert_called_once_with("person@example.test")
        self.assertEqual([c.args[0] for c in self.password.send_keys.call_args_list], ["sample:password", api.Keys.ENTER])
        self.sb.wait.assert_has_calls([call(5), call(10), call(3)], any_order=False)
        self.sb.uc_gui_click_captcha.assert_not_called()
        self.collect.click.assert_called_once()
        self.replacements["_send_post_claim"].assert_awaited_once_with(
            self.sb, self.channel, "yaycasino_claimed.png", "Yay Casino Daily Bonus Claimed!"
        )

    async def test_transient_navigation_after_enter_can_settle_before_rewards(self):
        def enter(value):
            if value == api.Keys.ENTER:
                self.url = "about:blank"

        def wait(seconds):
            if seconds == 3:
                self.url = "https://yaycasino.com/lobby"

        self.password.send_keys.side_effect = enter
        self.sb.wait.side_effect = wait
        await api.yaycasino_uc(None, self.channel)
        self.collect.click.assert_called_once()
        self.sb.scroll_to.assert_called_with(api.COIN_STORE_BTN_XPATH)

    async def test_rewards_native_click_can_retry_after_hover(self):
        self.rewards.click.side_effect = [api.ElementClickInterceptedException("fixture: button moving"), None]
        with patch.object(api, "ActionChains") as actions:
            await api.yaycasino_uc(None, self.channel)
        actions.return_value.move_to_element.assert_called_once_with(self.rewards)
        self.assertEqual(self.rewards.click.call_count, 2)
        self.collect.click.assert_called_once()

    async def test_rewards_fallback_does_not_click_through_overlay(self):
        self.rewards.click.side_effect = api.ElementClickInterceptedException()
        self.sb.execute_script.return_value = False
        self.sb.execute_script.side_effect = None
        with patch.object(api, "ActionChains"):
            self.assertFalse(api._force_click_xpath(self.sb, api.COIN_STORE_BTN_XPATH))
        self.rewards.click.assert_called_once()

    async def test_password_submit_failure_uses_original_login_button(self):
        def send_keys(value):
            if value == api.Keys.ENTER:
                raise RuntimeError("fixture: Enter was not sent")

        self.force_enter_failure = True
        self.password.send_keys.side_effect = send_keys
        self.submit.click.side_effect = lambda: setattr(self, "url", "https://www.yaycasino.com/lobby")
        await api.yaycasino_uc(None, self.channel)
        self.submit.click.assert_called_once()
        self.collect.click.assert_called_once()
        self.sb.uc_gui_click_captcha.assert_not_called()

    async def test_waits_until_ready_before_checking_origin(self):
        self.url = "about:blank"
        self.sb.wait_for_ready_state_complete.side_effect = lambda: setattr(self, "url", api.LOGIN_URL)
        await api.yaycasino_uc(None, self.channel)
        self.email.send_keys.assert_called_once_with("person@example.test")
        self.collect.click.assert_called_once()

    def assert_login_attachment(self, caption=api.LOGIN_FAILED):
        message = self.channel.send.await_args
        self.assertEqual(message.args, (caption,))
        self.assertEqual(message.kwargs["file"].filename, "yaycasino_login_failed.png")

    async def test_login_form_still_visible_sends_masked_screenshot(self):
        self.stay_on_login = True

        def capture():
            self.sb.execute_script.assert_has_calls([
                call(api._LOGIN_SHOT_MASK),
                call(api._LOGIN_SHOT_MASK_ACTIVE, self.mask),
            ])
            return PNG

        self.sb.driver.get_screenshot_as_png.side_effect = capture
        await api.yaycasino_uc(None, self.channel)
        self.sb.driver.get_screenshot_as_png.assert_called_once()
        self.sb.execute_script.assert_called_with("arguments[0].remove();", self.mask)
        self.assert_login_attachment()
        self.collect.click.assert_not_called()

    async def test_missing_login_field_sends_screenshot(self):
        self.force_missing_form = True
        await api.yaycasino_uc(None, self.channel)
        self.assert_login_attachment()
        self.collect.click.assert_not_called()

    async def test_submit_fallback_failure_sends_screenshot(self):
        def send_keys(value):
            if value == api.Keys.ENTER:
                raise RuntimeError("fixture: Enter was not sent")

        self.force_enter_failure = True
        self.password.send_keys.side_effect = send_keys
        self.submit.click.side_effect = RuntimeError("fixture: Click blocked")
        self.rewards.click.side_effect = RuntimeError("fixture: Click blocked")
        await api.yaycasino_uc(None, self.channel)
        self.assert_login_attachment()
        self.collect.click.assert_not_called()

    async def test_mask_failure_sends_text_without_capturing(self):
        self.stay_on_login = True
        original = self.sb.execute_script.side_effect
        self.sb.execute_script.side_effect = lambda script, *a: (
            False if script == api._LOGIN_SHOT_MASK_ACTIVE else original(script, *a)
        )
        await api.yaycasino_uc(None, self.channel)
        self.sb.driver.get_screenshot_as_png.assert_not_called()
        self.channel.send.assert_awaited_with("Yay Casino Login Failed.")

    async def test_screenshot_failure_sends_text_and_removes_mask(self):
        self.stay_on_login = True
        self.sb.driver.get_screenshot_as_png.side_effect = RuntimeError("fixture: capture failed")
        await api.yaycasino_uc(None, self.channel)
        self.sb.execute_script.assert_called_with("arguments[0].remove();", self.mask)
        self.channel.send.assert_awaited_with("Yay Casino Login Failed.")

    async def test_redirect_during_screenshot_discards_attachment(self):
        self.stay_on_login = True

        def capture():
            self.url = "https://accounts.google.com/"
            return PNG

        self.sb.driver.get_screenshot_as_png.side_effect = capture
        await api.yaycasino_uc(None, self.channel)
        self.channel.send.assert_awaited_with(api.UNEXPECTED_NAVIGATION)
        self.assertTrue(all(not message.kwargs for message in self.channel.send.await_args_list))

    async def test_verification_visible_before_login_stops_without_typing(self):
        self.verification = True
        await api.yaycasino_uc(None, self.channel)
        self.email.send_keys.assert_not_called()
        self.password.send_keys.assert_not_called()
        self.sb.uc_gui_click_captcha.assert_not_called()
        self.collect.click.assert_not_called()
        self.assert_login_attachment(api.VERIFICATION_REQUIRED)

    async def test_verification_revealed_after_enter_is_reported_without_retry(self):
        def send_keys(value):
            if value == api.Keys.ENTER:
                self.verification = True

        self.password.send_keys.side_effect = send_keys
        await api.yaycasino_uc(None, self.channel)
        self.submit.click.assert_not_called()
        self.collect.click.assert_not_called()
        self.sb.uc_gui_click_captcha.assert_not_called()
        self.assert_login_attachment(api.VERIFICATION_REQUIRED)

    async def test_already_signed_in_does_not_reenter_credentials(self):
        self.authenticated = True
        self.url = "https://www.yaycasino.com/lobby"
        await api.yaycasino_uc(None, self.channel)
        self.email.send_keys.assert_not_called()
        self.password.send_keys.assert_not_called()
        self.collect.click.assert_called_once()

    async def test_disappearing_form_is_not_a_successful_login(self):
        self.stay_on_login = True
        def enter(value):
            if value == api.Keys.ENTER:
                self.force_missing_form = True
        self.password.send_keys.side_effect = enter
        await api.yaycasino_uc(None, self.channel)
        self.assert_login_attachment()
        self.collect.click.assert_not_called()
        self.password.send_keys.assert_any_call(api.Keys.ENTER)
        self.submit.click.assert_not_called()

    async def test_explicit_rejection_does_not_retry_login(self):
        self.stay_on_login = True
        def enter(value):
            if value == api.Keys.ENTER:
                self.rejected = True
        self.password.send_keys.side_effect = enter
        await api.yaycasino_uc(None, self.channel)
        self.assert_login_attachment()
        self.submit.click.assert_not_called()
        self.collect.click.assert_not_called()

    async def test_locked_daily_timer_uses_standard_discord_message(self):
        self.daily_timer = ["Unlocks in 21h 26m 58s"]
        self.replacements["daily_card_snapshot"].return_value = {
            "card": {"button": None, "enabled": 0, "unavailable": False}
        }
        await api.yaycasino_uc(None, self.channel)
        self.channel.send.assert_awaited_with("Next Yay Casino Bonus Available in: 21:26:58")
        self.collect.click.assert_not_called()

    async def test_invalid_or_zero_timer_keeps_existing_fallback(self):
        self.daily_timer = ["Unlocks in 00:00:00"]
        self.replacements["daily_card_snapshot"].return_value = {
            "card": {"button": None, "enabled": 0, "unavailable": True}
        }
        with patch.object(api, "_send_status_shot", new_callable=AsyncMock) as status:
            await api.yaycasino_uc(None, self.channel)
        self.assertEqual(status.await_args.args[2], "Yay Casino Daily Bonus Unavailable.")
        self.collect.click.assert_not_called()

    async def test_eligible_daily_collect_takes_precedence_over_countdown(self):
        self.daily_timer = ["Unlocks in 1h 1m"]
        self.replacements["wait_for_daily_confirmation"].side_effect = (
            lambda sb, before, observe: observe(sb)
        )
        with patch.object(api, "_send_status_shot", new_callable=AsyncMock) as status:
            await api.yaycasino_uc(None, self.channel)
        self.collect.click.assert_called_once()
        self.assertEqual(status.await_args.args[2], "Yay Casino Daily Bonus Unverified.")

    def test_countdown_parses_shorthands_and_rejects_unrelated_text(self):
        for text, expected in [
            ("Unlocks in21h26m58s", "21:26:58"),
            ("Unlocks in 59s", "00:00:59"),
            ("Unlocks in 09:05:03", "09:05:03"),
            ("Unlocks in 21h 61m 00s", None),
            ("Google Connect unlocks in 3h", None),
            ("Unlocks in", None),
        ]:
            with self.subTest(text=text):
                self.assertEqual(api._format_daily_countdown(text), expected)

    def test_origin_validation_is_exact(self):
        for url in (
            "http://www.yaycasino.com/login",
            "https://yaycasino.com.evil.test/login",
            "https://evil.test/yaycasino.com",
            "https://www.yaycasino.com:8443/login",
            "https://someone@www.yaycasino.com/login",
            "about:blank",
        ):
            with self.subTest(url=url), self.assertRaises(api.UnexpectedYayNavigation):
                self.url = url
                api._require_yay_origin(self.sb)
        for url in ("https://yaycasino.com/login", "https://www.yaycasino.com:443/lobby"):
            with self.subTest(url=url):
                self.url = url
                api._require_yay_origin(self.sb)


if __name__ == "__main__":
    unittest.main()
