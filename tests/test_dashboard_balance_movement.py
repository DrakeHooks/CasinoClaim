"""The historical wallet widget must never invent cash earnings."""
from datetime import date, datetime, timedelta, timezone
import json
import os
import unittest
from unittest.mock import patch

import test_dashboard_server as fixture


class WalletMovementTests(unittest.TestCase):
    setUp = fixture.DashboardTests.setUp
    new_dashboard = fixture.DashboardTests.new_dashboard
    save_config = fixture.DashboardTests.save_config
    request = fixture.DashboardTests.request
    control = fixture.DashboardTests.control

    def set_clock(self, year, month, day, hour=12, minute=0):
        self.now = int(datetime(year, month, day, hour, minute, tzinfo=timezone.utc).timestamp())
        clock = patch("dashboard.server.time.time", side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)

    def movement(self, period="day"):
        status, _, response = self.request("GET", f"/api/balance-movement?period={period}")
        self.assertEqual(status, 200)
        return response

    def test_authenticated_read_only_route_and_pin(self):
        self.set_clock(2026, 12, 7)
        route = "/api/balance-movement?period=week"
        self.assertEqual(self.request("GET", route, header=False)[0], 401)
        self.assertEqual(self.request("GET", route, extra={"Host": "other.test"})[0], 403)
        self.assertEqual(self.request("POST", route, {})[0], 404)
        for query in ("period=mon", "period=day&period=week", "period=", "past=30"):
            self.assertEqual(self.request("GET", "/api/balance-movement?" + query)[0], 400)
        status, headers, response = self.request("GET", route)
        self.assertEqual(status, 200)
        self.assertIn("no-store", headers["Cache-Control"])
        self.assertEqual(("2026-12-01", "2026-12-07"), (response["start"], response["end"]))
        self.assertEqual(response["unit"], "SC")
        self.assertEqual(len(response["points"]), 7)
        self.assertTrue(all(point["net_cents"] is None for point in response["points"]))
        self.assertEqual(response["totals"]["comparisons"], 0)
        widgets = [{"id": "balance-movement", "width": 8, "height": 4, "pinned": True}]
        status, _, response = self.request("POST", "/api/workspace", {"page": "home", "widgets": widgets})
        self.assertEqual(status, 200)
        self.assertEqual(response["workspace"]["home"], widgets)
        self.assertEqual(self.new_dashboard().snapshot()["workspace"]["home"], widgets)

    def test_only_trusted_consecutive_per_site_observations_count(self):
        self.set_clock(2026, 12, 7)
        self.dashboard.record_balance("zula", balance=70.16, redeemable=5)
        self.dashboard.record_balance("chanced", balance=100)
        self.assertIsNone(self.movement()["totals"]["net_cents"])
        self.now += 61
        self.dashboard.record_balance("zula", balance=71.88, redeemable=40)
        self.dashboard.record_balance("chanced", balance=99.08)
        self.dashboard.record_balance("chanced", balance=99.08)  # repeated checkpoint
        self.dashboard.record_balance("zula", redeemable=42)  # not account SC
        self.dashboard.record_balance("unknown", balance=3000)
        result = self.movement()
        self.assertEqual(result["points"][0]["date"], "2026-12-07")
        self.assertEqual(result["totals"], {
            "net_cents": 80, "increase_cents": 172, "decrease_cents": 92, "comparisons": 2,
        })
        self.now += 3600
        self.dashboard.record_balance("zula", balance=71.88)
        self.assertEqual(self.movement()["totals"]["comparisons"], 3)
        self.assertEqual(self.movement()["totals"]["net_cents"], 80)
        restarted = self.new_dashboard()
        self.assertEqual(restarted.balance_movement_snapshot("period=day")["totals"],
                         self.movement()["totals"])
        self.assertNotIn("_movement_account_baseline", json.dumps(restarted.snapshot()))
        self.now += 86400
        restarted.record_balance("zula", balance=73)
        self.assertEqual(restarted.balance_movement_snapshot("period=day")["totals"]["net_cents"], 112)
        self.assertEqual(restarted.balance_movement_snapshot("period=week")["totals"]["net_cents"], 192)

    def test_manual_edit_clear_and_removing_a_site_reset_only_that_baseline(self):
        self.set_clock(2026, 12, 7)
        self.dashboard.record_balance("zula", balance=1)
        self.dashboard.record_balance("chanced", balance=5)
        for field, amount in (("balance", 99), ("balance", None), ("redeemable", 6)):
            self.now += 61
            status, _, _ = self.request("POST", "/api/balance", {"id":"zula", "action":"record", field: amount})
            self.assertEqual(status, 200)
        self.dashboard.record_balance("zula", balance=100)
        self.dashboard.record_balance("chanced", balance=6)
        self.assertEqual(100, self.movement()["totals"]["net_cents"])
        for action in ("remove", "add"):
            self.assertEqual(self.request("POST", "/api/sites", {"id":"chanced", "action":action})[0], 200)
        self.now += 61
        self.dashboard.record_balance("chanced", balance=30)
        self.assertEqual(100, self.movement()["totals"]["net_cents"])
        # A manual change to redeemable does not erase the account baseline.
        self.assertEqual(self.request("POST", "/api/balance", {
            "id":"zula", "action":"record", "redeemable":8,
        })[0], 200)
        self.dashboard.record_balance("zula", balance=101)
        self.assertEqual(200, self.movement()["totals"]["net_cents"])

    def test_timezone_boundary_missing_days_and_long_gaps(self):
        self.set_clock(2026, 12, 7, hour=4, minute=58)
        with patch.dict(os.environ, {"DASHBOARD_TIMEZONE": "America/New_York"}):
            dashboard = self.new_dashboard()
        dashboard.record_balance("zula", balance=1)
        self.now += 60
        dashboard.record_balance("zula", balance=2)
        self.now += 60
        dashboard.record_balance("zula", balance=3)
        # Switch across the local midnight (05:00 UTC), not UTC date.
        points = dashboard.balance_movement_snapshot("period=week")
        self.assertEqual(points["timezone"], "America/New_York")
        self.assertEqual([("2026-12-06", 100), ("2026-12-07", 100)],
                         [(row["date"], row["net_cents"]) for row in points["points"][-2:]])
        self.now += 48 * 3600 + 1
        dashboard.record_balance("zula", balance=102)
        points = dashboard.balance_movement_snapshot("period=month")
        self.assertEqual(len(points["points"]), 30)
        self.assertEqual(points["end"], "2026-12-09")
        self.assertIsNone(points["points"][-1]["net_cents"])
        self.assertEqual(200, points["totals"]["net_cents"])

    def test_legacy_records_and_old_history_do_not_create_movement(self):
        self.set_clock(2026, 12, 7)
        old = self.dashboard._default_state()
        old.pop("balance_movement")
        row = next(site for site in old["sites"] if site["id"] == "zula")
        row.update(recorded_balance=1, balance_source="auto", balance_recorded_at=self.now - 60)
        old["history"] = [{"date":"2026-12-01", "total_balance":1, "total_redeemable":None}]
        self.state_file.write_text(json.dumps(old))
        upgraded = self.new_dashboard()
        upgraded.record_balance("zula", balance=999)
        self.assertIsNone(upgraded.balance_movement_snapshot("period=day")["totals"]["net_cents"])
        self.assertEqual(upgraded.snapshot()["history"][0], old["history"][0])

    def test_history_retains_at_most_366_days(self):
        self.set_clock(2026, 12, 7)
        old = self.dashboard._default_state()
        current = date(2026, 12, 7)
        days = [(current - timedelta(days=i)).isoformat() for i in range(1, 367)]
        old["balance_movement"] = {key: {"increase_cents":1, "decrease_cents":0, "comparisons":1} for key in days}
        self.state_file.write_text(json.dumps(old))
        dashboard = self.new_dashboard()
        dashboard.record_balance("zula", balance=3)
        self.now += 60
        dashboard.record_balance("zula", balance=4)
        persisted = json.loads(self.state_file.read_text())["balance_movement"]
        self.assertEqual(len(persisted), 366)
        self.assertNotIn(days[-1], persisted)
        self.assertEqual(persisted[current.isoformat()]["increase_cents"], 100)
