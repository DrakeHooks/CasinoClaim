import ast
import asyncio
import datetime as dt
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from dashboard.claim_outcomes import ClaimOutcomeParser
from dashboard.local_runtime import capture_bot_output
from dashboard import server
import test_dashboard_server as fixture


STAMP = dt.datetime(2026, 12, 18, 12, 0, tzinfo=dt.timezone.utc)


class ClaimOutcomesTest(unittest.TestCase):
    def setUp(self):
        self.parser = ClaimOutcomeParser({
            "zula": "Zula Casino", "fortunecoins": "Fortune Wins", "sportzino": "Sportzino",
            "funrize": "Funrize", "jefebet": "JefeBet", "yaycasino": "Yay Casino",
            "chanced": "Chanced", "globalpoker": "Global Poker", "luckybird": "LuckyBird",
        })

    def test_reads_standard_and_reviewed_legacy_outcomes(self):
        rows = {
            "Sportzino Daily Bonus Claimed!": ("sportzino", "claimed"),
            "Sportzino Daily Bonus Unverified.\nA screenshot was not available.": ("sportzino", "unverified"),
            "JefeBet 6-Hour Bonus Claimed!": ("jefebet", "claimed"),
            "[JefeBet] Bonus claimed successfully!": ("jefebet", "claimed"),
            "LuckyBird Daily Bonus Claimed!": ("luckybird", "claimed"),
            "Chanced.com Bonus is unavailable right now.": ("chanced", "unavailable"),
            "[Global Poker] No bonus was claimed. All buttons were attempted, but none were clickable.":
                ("globalpoker", "unverified"),
            "[Sportzino] The browser reached a protected page after the claim attempt. Not marking as claimed.":
                ("sportzino", "unverified"),
            "[Fortune Wins] Bonus unavailable, likely already collected.": ("fortunecoins", "unavailable"),
            "[YayCasino] Bonus Unavailable (or auth failed).": ("yaycasino", "unverified"),
            "[Zula] Bonus unavailable — today's bonus is already claimed.": ("zula", "unavailable"),
            "[Zula] Claim click happened, but no success popup or claimed-state text was found. Not marking as claimed.": ("zula", "unverified"),
        }
        for caption, expected in rows.items():
            with self.subTest(caption=caption):
                self.assertEqual(self.parser.parse(caption), expected)

    def test_ignores_non_outcomes_and_unreviewed_captions(self):
        for caption in (
            "Next Zula Bonus Available in: 12:01:02",
            "Could not confirm: Sportzino Daily Bonus Claimed!",
            "Funrize Daily Bonus Claimed? No.",
            "Example Casino Daily Bonus Claimed!",
            "I pasted a transcript\nZula Daily Bonus Claimed!",
            "Zula Login Failed.",
            "Funrize Daily Bonus Claimed. Here is raw browser content.",
        ):
            with self.subTest(caption=caption):
                self.assertIsNone(self.parser.parse(caption))


class RecentClaimsHTTPTest(unittest.TestCase):
    # Reuse the local authenticated HTTP harness without importing its tests
    # into unittest discovery a second time.
    setUp = fixture.DashboardTests.setUp
    new_dashboard = fixture.DashboardTests.new_dashboard
    save_config = fixture.DashboardTests.save_config
    control = fixture.DashboardTests.control
    request = fixture.DashboardTests.request
    state = fixture.DashboardTests.state

    def test_outcomes_are_private_bounded_deduplicated_and_durable(self):
        path = "/api/recent-claims"
        self.assertEqual(self.request("GET", path, header=False)[0], 401)
        self.assertEqual(self.request("GET", path)[2], {"entries": []})
        with patch.object(server, "MAX_CLAIM_OUTCOMES", 2):
            self.dashboard.record_claim_outcome("zula", "claimed", 100, STAMP)
            self.dashboard.record_claim_outcome("zula", "unavailable", 100, STAMP)
            self.dashboard.record_claim_outcome("chanced", "unavailable", 101, STAMP)
            self.dashboard.record_claim_outcome("zula", "unverified", 102, STAMP)
            saved = self.new_dashboard().recent_claims_snapshot()
        code, _, body = self.request("GET", path)
        self.assertEqual(code, 200)
        self.assertEqual(saved, body)
        self.assertEqual([row["status"] for row in body["entries"]], ["unverified", "unavailable"])
        self.assertEqual(set(body["entries"][0]), {"id", "site", "site_id", "status", "timestamp"})
        self.assertNotIn("claim_outcomes", self.state())
        logs = self.request("GET", "/api/logs")[2]["entries"]
        self.assertEqual([row["message"] for row in logs if "Daily bonus" in row["message"]], [
            "Daily bonus claimed.", "Daily bonus unavailable.", "Daily bonus outcome could not be verified.",
        ])
        raw = json.loads(self.state_file.read_text())["claim_outcomes"]
        self.assertEqual(set(raw[0]), {"id", "site_id", "status", "timestamp"})

    def test_widget_is_optional_and_can_be_pinned(self):
        self.assertEqual(self.state()["workspace"], {})
        widget = {"id": "recent-claims", "width": 6, "height": 3, "pinned": True}
        code, _, state = self.request("POST", "/api/workspace", {"page": "home", "widgets": [widget]})
        self.assertEqual(code, 200)
        self.assertEqual(state["workspace"]["home"], [widget])


class GatewayCaptureTest(unittest.IsolatedAsyncioTestCase):
    async def test_scheduled_and_manual_results_only_for_bot_own_messages(self):
        root = Path(__file__).resolve().parents[1]
        tree = ast.parse((root / "main.py").read_text())
        handler = next(node for node in tree.body if isinstance(node, ast.AsyncFunctionDef) and node.name == "on_message")
        handler.decorator_list = []
        parser = ClaimOutcomeParser({"zula": "Zula Casino", "funrize": "Funrize"})
        dashboard = SimpleNamespace(identify_claim_outcome=parser.parse, record_claim_outcome=Mock())
        countdown = Mock(return_value=None)
        bot = SimpleNamespace(
            user=SimpleNamespace(id=1), process_commands=AsyncMock(), awaiting_2fa_for=None,
        )
        namespace = {
            "discord": SimpleNamespace(Message=object), "asyncio": asyncio, "bot": bot,
            "DISCORD_CHANNEL": 2, "_dashboard": dashboard, "_dashboard_countdown_event": countdown,
            "capture_bot_output": capture_bot_output,
        }
        exec(compile(ast.Module(body=[handler], type_ignores=[]), "main.py", "exec"), namespace)

        def message(site_text, message_id, author=1, channel=2):
            return SimpleNamespace(
                content=site_text, id=message_id, author=SimpleNamespace(id=author),
                channel=SimpleNamespace(id=channel), created_at=STAMP,
            )

        await namespace["on_message"](message("Zula Daily Bonus Claimed!", 100))
        await namespace["on_message"](message("Funrize Daily Bonus Unavailable.", 101, channel=3))
        await namespace["on_message"](message("Zula Daily Bonus Claimed!", 102, author=4))
        self.assertEqual([call.args for call in dashboard.record_claim_outcome.call_args_list], [
            ("zula", "claimed", 100, STAMP), ("funrize", "unavailable", 101, STAMP),
        ])
        countdown.assert_called_once_with("Zula Daily Bonus Claimed!")

        with patch("builtins.print") as log:
            await namespace["on_message"](message("123456", 103, author=4))
        self.assertEqual(bot.two_fa_code, "123456")
        self.assertNotIn("123456", str(log.call_args_list))
