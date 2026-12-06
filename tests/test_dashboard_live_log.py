import asyncio
import json
import threading
import unittest
from datetime import datetime
from unittest.mock import AsyncMock, Mock

from dashboard.live_log import LiveLog, MAX_EVENTS
from dashboard.restart import BotRestart
import test_dashboard_server


class DashboardLiveLogTests(unittest.TestCase):
    # Reuse the server's real, authenticated loopback client without inheriting
    # the unrelated test cases.
    setUp = test_dashboard_server.DashboardTests.setUp
    new_dashboard = test_dashboard_server.DashboardTests.new_dashboard
    save_config = test_dashboard_server.DashboardTests.save_config
    request = test_dashboard_server.DashboardTests.request

    def control(self, action):
        self.actions.append(action)
        if action == "restart":
            def complete():
                self.actions.append("after-reply")
                self.committed.set()
            return complete

    def test_live_events_require_auth_and_omit_raw_content(self):
        self.dashboard.log_event("scheduled_error", "zula")
        self.dashboard.log_event("account@example.invalid:secret", "zula")
        self.dashboard.log_event("manual_error", "account@example.invalid:secret")
        self.assertEqual(self.request("GET", "/api/logs?after=0", header=False)[0], 401)
        self.assertEqual(self.request("GET", "/api/logs", extra={"Host": "elsewhere.test"})[0], 403)
        code, headers, data = self.request("GET", "/api/logs?after=0")
        self.assertEqual(code, 200)
        self.assertIn("no-store", headers["Cache-Control"])
        self.assertNotIn("secret", json.dumps(data))
        self.assertNotIn("server-only", json.dumps(data))
        self.assertEqual([entry["level"] for entry in data["entries"]], ["INFO", "ERROR", "ERROR"])
        self.assertEqual([entry["source"] for entry in data["entries"]], ["Dashboard", "Zula", "Discord"])
        self.assertIsNotNone(datetime.fromisoformat(data["entries"][0]["timestamp"]).tzinfo)
        cursor, stream = data["cursor"], data["stream"]
        self.dashboard.log_event("scheduler_started")
        incremental = self.request("GET", f"/api/logs?after={cursor}&stream={stream}")[2]
        self.assertEqual([row["id"] for row in incremental["entries"]], [cursor + 1])
        for bad in ("after=-1", "after=1&after=2", "stream=bad", "anything=1", "after=%0A"):
            self.assertEqual(self.request("GET", f"/api/logs?{bad}")[0], 400)

    def test_wallet_gatherer_feed_reports_outcomes_without_readings_or_raw_content(self):
        for event in ("wallet_check", "wallet_account", "wallet_redeemable", "wallet_both",
                      "wallet_no_read", "wallet_conflicting", "wallet_not_tracked", "wallet_read_error"):
            self.dashboard.log_event(event, "zula")
        self.assertEqual(self.request("POST", "/api/balance", {
            "id":"chanced", "action":"record", "balance":123.42,
        })[0], 200)
        data = self.request("GET", "/api/logs")[2]
        messages = [entry["message"] for entry in data["entries"][1:]]
        self.assertEqual([row["level"] for row in data["entries"][1:]],
                         ["DEBUG", "INFO", "INFO", "INFO", "INFO", "INFO", "DEBUG", "WARNING", "INFO"])
        self.assertEqual([row["source"] for row in data["entries"][1:]], ["Zula"] * 8 + ["Chanced"])
        for text in ("Saved account SC", "Saved redeemable SC", "Saved account and redeemable SC",
                     "no verified SC balance", "did not settle", "not tracked", "no reading was saved", "Manual balance"):
            self.assertTrue(any(text in message for message in messages), text)
        self.assertNotIn("123.42", json.dumps(data))
        self.assertNotIn("server-only", json.dumps(data))

    def test_logs_geometry_and_pin_round_trip(self):
        row = {"id": "logs", "width": 6, "height": 3, "pinned": True}
        code, _, response = self.request("POST", "/api/workspace", {"page": "home", "widgets": [row]})
        self.assertEqual(code, 200)
        self.assertEqual(response["workspace"]["home"], [row])
        self.assertEqual(self.new_dashboard().snapshot()["workspace"]["home"], [row])
        row["pinned"] = "true"
        self.assertEqual(self.request("POST", "/api/workspace", {"page": "home", "widgets": [row]})[0], 400)

    def test_restart_uses_the_existing_control_auth_and_receipt(self):
        body = {"action": "restart"}
        self.assertEqual(self.request("POST", "/api/control", body, header=False)[0], 401)
        self.assertEqual(self.request("POST", "/api/control", body, extra={"Origin": "https://elsewhere.test"})[0], 403)
        self.assertEqual(self.request("POST", "/api/control", {**body, "command": "arbitrary"})[0], 400)
        self.assertEqual(self.actions, [])
        self.committed = threading.Event()
        self.assertEqual(self.request("POST", "/api/control", body)[0], 200)
        self.assertTrue(self.committed.wait(timeout=1))
        self.assertEqual(self.actions, ["restart", "after-reply"])

    def test_settings_and_live_log_assets_require_authentication(self):
        for path in ("/settings", "/settings.js", "/live-logs.js"):
            self.assertEqual(self.request("GET", path, header=False)[0], 401)
            self.assertEqual(self.request("GET", path)[0], 200)


class LiveLogBufferTests(unittest.TestCase):
    def test_bounded_and_resets_cursor_for_a_restarted_stream(self):
        log = LiveLog({})
        for _ in range(MAX_EVENTS + 10):
            log.record("scheduler_stopped")
        snapshot = log.snapshot()
        self.assertEqual(len(snapshot["entries"]), MAX_EVENTS)
        self.assertEqual(snapshot["entries"][0]["id"], 11)
        self.assertEqual(log.snapshot(snapshot["cursor"], snapshot["stream"])["entries"], [])
        snapshot["entries"][0]["message"] = "injected"
        self.assertNotEqual(log.snapshot()["entries"][0]["message"], "injected")

        new = LiveLog({})
        new.record("dashboard_started")
        self.assertEqual(len(new.snapshot(1, snapshot["stream"])["entries"]), 1)


class RestartTests(unittest.IsolatedAsyncioTestCase):
    async def test_dashboard_defers_until_commit_and_preserves_discord_emergency_restart(self):
        closed = AsyncMock()
        exited = asyncio.Event()
        record = Mock()
        exit_process = Mock(side_effect=lambda _code: exited.set())
        restart = BotRestart(busy=lambda: True, close=closed, exit_process=exit_process, record=record)
        with self.assertRaisesRegex(ValueError, "job is still running"):
            restart.reserve("dashboard")
        self.assertFalse(restart.pending)
        complete = restart.reserve("discord")
        self.assertTrue(restart.pending)
        with self.assertRaisesRegex(ValueError, "already queued"):
            restart.reserve("discord")
        closed.assert_not_called()
        complete()
        complete()
        await asyncio.wait_for(exited.wait(), timeout=2)
        closed.assert_awaited_once()
        exit_process.assert_called_once_with(0)
        record.assert_called_once_with("restart_discord")
