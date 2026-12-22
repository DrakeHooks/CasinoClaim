import asyncio
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from dashboard.bot_bridge import countdown_event
from dashboard.local_runtime import LocalReportChannel, runtime_mode
from dashboard.server import Dashboard


class RuntimeModeTest(unittest.TestCase):
    def test_fresh_default_does_not_require_discord(self):
        env = {"DASHBOARD_PASSWORD": "local-password-fake"}
        self.assertFalse(runtime_mode(env).discord_enabled)
        self.assertIsNone(runtime_mode(env).token)
        self.assertIsNone(runtime_mode({**env, "DISCORD_TOKEN": "", "DISCORD_CHANNEL": ""}).channel_id)

    def test_existing_discord_config_is_unchanged(self):
        mode = runtime_mode({"DISCORD_TOKEN": "fake-token", "DISCORD_CHANNEL": "42"})
        self.assertEqual((mode.discord_enabled, mode.token, mode.channel_id), (True, "fake-token", 42))
        for incomplete, message in (({"DISCORD_TOKEN": "token"}, "DISCORD_CHANNEL"),
                                    ({"DISCORD_CHANNEL": "42"}, "DISCORD_TOKEN")):
            with self.subTest(incomplete=incomplete), self.assertRaisesRegex(ValueError, message):
                runtime_mode(incomplete)

    def test_explicit_override_ignores_stored_discord_values_but_requires_auth(self):
        env = {"DISCORD_TOKEN": "fake-token", "DISCORD_CHANNEL": "42",
               "CASINOCLAIM_DASHBOARD_ONLY": "1"}
        with self.assertRaisesRegex(ValueError, "DASHBOARD_PASSWORD"):
            runtime_mode(env)
        mode = runtime_mode({**env, "DASHBOARD_PASSWORD": "local-password-fake"})
        self.assertEqual((mode.discord_enabled, mode.token, mode.channel_id), (False, None, None))
        with self.assertRaisesRegex(ValueError, "must be 1 or 0"):
            runtime_mode({**env, "CASINOCLAIM_DASHBOARD_ONLY": "invalid"})


class LocalTransportTest(unittest.IsolatedAsyncioTestCase):
    async def test_local_outputs_round_trip_without_storing_captions_or_attachments(self):
        config = {"casinos": []}
        catalog = [{"id": "zula", "name": "Zula Casino", "mode": "auto", "url": "https://fixture.example"},
                   {"id": "funrize", "name": "Funrize", "mode": "auto", "url": "https://fixture.example"}]
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {
            "DASHBOARD_PASSWORD": "fixture-password-12345",
            "DASHBOARD_STATE_PATH": str(Path(temp) / "dashboard.json"),
            "DASHBOARD_DISCORD_INVITE": "https://discord.gg/existing",
            "DASHBOARD_TIMEZONE": "UTC",
        }):
            def fresh():
                return Dashboard(lambda: config, Mock(), Mock(), catalog=catalog, discord_enabled=False)

            dashboard = fresh()
            reporter = LocalReportChannel(dashboard, countdown_event)
            self.assertIs(reporter.get_channel(0), reporter)
            self.assertIsNone(reporter.get_channel(123))
            attachment = Mock()
            await reporter.send("Zula Daily Bonus Claimed!", file=attachment)
            await reporter.send("Funrize Daily Bonus Unavailable.")
            await reporter.send("Funrize Daily Bonus Unverified.")
            await reporter.send("A debug message with private-text-placeholder")
            await reporter.send("Next Zula Bonus Available in: 05:00:00")
            attachment.close.assert_called_once()
            statuses = fresh().recent_claims_snapshot()["entries"]
            self.assertEqual([row["status"] for row in statuses], ["unverified", "unavailable", "claimed"])
            self.assertEqual(len({row["id"] for row in statuses}), 3)
            state = fresh().snapshot()
            self.assertEqual(state["discord"], {"connected": False, "invite": None, "discord_enabled": False})
            self.assertNotIn("private-text-placeholder", (Path(temp) / "dashboard.json").read_text())
            self.assertGreater(next(row for row in state["sites"] if row["id"] == "zula")["available_at"], 0)
