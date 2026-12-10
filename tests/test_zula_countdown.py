import unittest
from unittest.mock import AsyncMock, Mock

import zulaAPI as api
from dashboard.bot_bridge import countdown_event


def timer(text, structural=True, score=6):
    return {"text": text, "structural": structural, "score": score}


class ZulaCountdownTests(unittest.IsolatedAsyncioTestCase):
    def test_formats_inline_text_variants(self):
        for text, seconds in (
            ("Unlocks in1h 53m 20s", 6800),
            ("Unlocks in 1 hour 53 minutes 20 seconds", 6800),
            ("Available in 01 : 53 : 20", 6800),
            ("Next Daily Bonus in 3m 2s", 182),
            ("Unlocks in 01:10", 70),
        ):
            with self.subTest(text=text):
                self.assertEqual(api._zula_timer_seconds(text), seconds)

    def test_naked_time_needs_timer_markup_and_values_are_bounded(self):
        self.assertEqual(api._zula_timer_seconds("1h 53m 20s", structural=True), 6800)
        for text in ("1h 53m 20s", "COIN STORE 18:03", "Unlocks in 9h 60m", "Unlocks in 00:00", "Unlocks in 89h", "Unlocks in 48 SC"):
            self.assertIsNone(api._zula_timer_seconds(text))

    def test_prefers_structural_candidate_and_rejects_disagreement(self):
        sb = Mock()
        sb.execute_script.return_value = [timer("Unlocks in 8h", False, 4), timer("Unlocks in 1h 53m 20s")]
        self.assertEqual(api._read_daily_countdown(sb), "01:53:20")
        sb.execute_script.return_value.append(timer("Unlocks in 10h"))
        self.assertIsNone(api._read_daily_countdown(sb))

    async def test_waits_for_late_timer_and_emits_dashboard_compatible_message(self):
        sb = Mock()
        sb.execute_script.side_effect = [[], [], [timer("Unlocks in 1h 53m 20s")]]
        channel = AsyncMock()
        self.assertTrue(await api._send_daily_countdown(sb, channel, attempts=6))
        channel.send.assert_awaited_once_with("Next Zula Bonus Available in: 01:53:20")
        self.assertEqual(countdown_event(channel.send.call_args.args[0], now=10), ("zula", 6810))
        self.assertEqual(sb.wait.call_count, 2)
        sb.click.assert_not_called()

    async def test_absent_timer_does_not_send_or_invent_a_reset(self):
        sb = Mock()
        sb.execute_script.return_value = []
        channel = AsyncMock()
        self.assertFalse(await api._send_daily_countdown(sb, channel, attempts=2))
        channel.send.assert_not_called()
