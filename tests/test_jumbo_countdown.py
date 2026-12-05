import unittest
from unittest.mock import AsyncMock, Mock, patch

from selenium.common.exceptions import ElementClickInterceptedException

import jumboAPI as api
from dashboard.bot_bridge import countdown_event


def scan(text=None, exact=None, view=None):
    return {"timers": [{"text": text, "exact": exact}] if text else [], "view": view}


class JumboCountdownTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.driver = Mock(current_url=api.REWARDS_URL)
        self.driver.get.side_effect = lambda url: setattr(self.driver, "current_url", url)
        self.channel = AsyncMock()

    def test_screenshot_value_and_exact_deadline(self):
        self.assertEqual(api._choose_streak_timer(scan("Next reward in 16h 45m")), "16:45:00")
        self.assertEqual(api._choose_streak_timer(scan("Next reward in 16h 45m", 60331)), "16:45:31")
        self.assertEqual(api._choose_streak_timer(scan("Next reward in 12:03")), "00:12:03")
        self.assertEqual(api._choose_streak_timer(scan("Next reward in 00:00:59")), "00:00:59")

    def test_rejects_unrelated_expired_out_of_range_and_conflicting_values(self):
        for value in (
            scan("Other challenge ends in 16h 45m", 60331), scan("Next reward in 16h 75m"),
            scan("Next reward in 16h 45m", -1), scan("Next reward in 16h 45m", 4000),
            scan("Next reward in 75h"), scan("Next reward in 0s"),
            {"timers": [scan("Next reward in 16h")["timers"][0], scan("Next reward in 17h")["timers"][0]]},
        ):
            with self.subTest(value=value):
                self.assertIsNone(api._choose_streak_timer(value))

    async def test_standard_message_after_existing_claim_and_dashboard_alias(self):
        async def existing_claim(ctx, driver, channel):
            await channel.send("Jumbo Daily Bonus Claimed!")

        self.driver.execute_script.return_value = scan("Next reward in 16h 45m")
        with patch.object(api, "claim_jumbo_bonus", side_effect=existing_claim), patch.object(api, "observe_site_access", return_value=None):
            await api._claim_and_report_streak(None, self.driver, self.channel)
        self.driver.get.assert_called_once_with(api.CHALLENGES_URL)
        messages = [call.args[0] for call in self.channel.send.await_args_list]
        self.assertEqual(messages, ["Jumbo Daily Bonus Claimed!", "Next Jumbo Bonus Available in: 16:45:00"])
        self.assertEqual(countdown_event(messages[1], 10), ("jumbo", 60310))

    async def test_falls_back_to_opening_only_the_streak_details(self):
        view = Mock()
        self.driver.execute_script.side_effect = [scan(view=view)] * 6 + [scan("Next reward in 10m")]
        with patch.object(api, "observe_site_access", return_value=None), patch.object(api.asyncio, "sleep", new_callable=AsyncMock):
            self.assertEqual(await api._read_streak_countdown(self.driver), "00:10:00")
        view.click.assert_called_once_with()

    async def test_intercepted_details_click_is_not_forced_or_retried(self):
        view = Mock()
        view.click.side_effect = ElementClickInterceptedException()
        self.driver.execute_script.return_value = scan(view=view)
        with patch.object(api, "observe_site_access", return_value=None), patch.object(api.asyncio, "sleep", new_callable=AsyncMock):
            self.assertIsNone(await api._read_streak_countdown(self.driver))
        view.click.assert_called_once_with()

    async def test_human_verification_stops_countdown_scan(self):
        with patch.object(api, "observe_site_access", side_effect=[None, "human_verification"]):
            self.assertIsNone(await api._read_streak_countdown(self.driver))
        self.driver.execute_script.assert_not_called()

    async def test_offsite_and_invalid_paths_are_not_scanned(self):
        self.driver.current_url = "https://jumbo88.com.other.example/challenges"
        self.assertIsNone(await api._read_streak_countdown(self.driver))
        self.driver.get.assert_not_called()
        self.driver.current_url = api.REWARDS_URL
        self.driver.get.side_effect = lambda url: setattr(self.driver, "current_url", "https://jumbo88.com/login")
        with patch.object(api, "observe_site_access", return_value=None):
            self.assertIsNone(await api._read_streak_countdown(self.driver))
        self.driver.execute_script.assert_not_called()
