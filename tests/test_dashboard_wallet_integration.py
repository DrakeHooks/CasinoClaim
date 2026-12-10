"""Check the private dashboard through the production shared-wallet hook."""
import json
import unittest
from unittest.mock import Mock

import balance_gatherer as gatherer
import test_dashboard_server as fixture


class SharedWalletDashboardTests(unittest.TestCase):
    setUp = fixture.DashboardTests.setUp
    new_dashboard = fixture.DashboardTests.new_dashboard
    save_config = fixture.DashboardTests.save_config
    request = fixture.DashboardTests.request
    control = fixture.DashboardTests.control

    def test_latest_valid_sources_and_private_wallet_log(self):
        self.addCleanup(gatherer.configure_balance_gatherer, [], None)
        gatherer.configure_balance_gatherer(
            [{"id": "chanced", "mode": "auto", "url": "https://chanced.com/"}],
            self.dashboard.record_balance,
            event_sink=self.dashboard.log_event,
        )
        driver = Mock()
        driver.current_url = "https://chanced.com/"
        driver.execute_script.return_value = {"balance": 138.72, "redeemable": 24.32}

        gatherer.capture_shared_balance("chanced", driver)
        status, _, res = self.request("POST", "/api/balance", {
            "id": "chanced", "action": "record", "balance": 104.87,
        })
        self.assertEqual(status, 200)
        site = next(row for row in res["sites"] if row["id"] == "chanced")
        self.assertEqual((site["recorded_balance"], site["balance_source"]), (104.87, "manual"))
        self.assertEqual((site["recorded_redeemable"], site["redeemable_source"]), (24.32, "auto"))

        # If the wallet isn't visible or only one figure can be verified,
        # never wipe the previous value for the missing field.
        driver.execute_script.return_value = {}
        gatherer.capture_shared_balance("chanced", driver)
        site = next(row for row in self.request("GET", "/api/state")[2]["sites"] if row["id"] == "chanced")
        self.assertEqual(site["recorded_balance"], 104.87)

        driver.execute_script.return_value = {"balance": 218.64}
        gatherer.capture_shared_balance("chanced", driver)
        site = next(row for row in self.request("GET", "/api/state")[2]["sites"] if row["id"] == "chanced")
        self.assertEqual((site["recorded_balance"], site["balance_source"]), (218.64, "auto"))
        self.assertEqual(site["recorded_redeemable"], 24.32)

        self.assertEqual(self.request("GET", "/api/logs", header=False)[0], 401)
        logs = self.request("GET", "/api/logs")[2]["entries"]
        rendered = json.dumps(logs)
        for amount in ("138.72", "104.87", "218.64", "24.32"):
            self.assertNotIn(amount, rendered)
        self.assertIn("Saved account and redeemable SC.", rendered)
        self.assertIn("Manual balance change saved.", rendered)
        self.assertIn("no verified SC balance", rendered)
        self.assertIn("Saved account SC", rendered)
