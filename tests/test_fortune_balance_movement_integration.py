"""Check native Fortune Coins through the wallet hook and authenticated chart API."""
import unittest
from unittest.mock import Mock

import balance_gatherer as gatherer
from dashboard import Dashboard
import test_dashboard_server as fixture


FORTUNE = {
    "id": "fortunecoins", "name": "Fortune Wins", "mode": "auto",
    "url": "https://fortunewins.com/public-lobby/lobby",
}


class FortuneMovementIntegrationTests(unittest.TestCase):
    setUp = fixture.DashboardTests.setUp
    save_config = fixture.DashboardTests.save_config
    request = fixture.DashboardTests.request
    control = fixture.DashboardTests.control

    def new_dashboard(self):
        return Dashboard(lambda: self.config, self.save_config, self.control,
                         catalog=[*fixture.CATALOG, FORTUNE])

    def test_wallet_conversion_and_day_week_month_share_normalized_units(self):
        self.addCleanup(gatherer.configure_balance_gatherer, [], None)
        gatherer.configure_balance_gatherer([FORTUNE], self.dashboard.record_balance,
                                           event_sink=self.dashboard.log_event)
        driver = Mock(current_url=FORTUNE["url"])
        browser = Mock(driver=driver)
        # Return the same validated candidate on each stabilization sample.
        def read_native(value):
            def read(script, host, *args):
                if script == gatherer._FORTUNE_WINS_BALANCES:
                    self.assertEqual(host, "fortunewins.com")
                    return {"fc": {"balance": value}, "sc": {}, "usd": {}, "conflicts": []}
                return {}
            driver.execute_script.side_effect = read
            gatherer.capture_browser_balance("fortunecoins", browser)

        read_native(200)
        self.assertEqual(self.request("GET", "/api/balance-movement?period=day")[2]["totals"]["comparisons"], 0)
        read_native(235)
        read_native(210)
        read_native(210)
        state = self.request("GET", "/api/state")[2]
        site = next(row for row in state["sites"] if row["id"] == "fortunecoins")
        self.assertEqual(site["recorded_balance"], 2.10)
        self.assertIsNone(site.get("recorded_redeemable"))
        for period, days in [("day", 1), ("week", 7), ("month", 30)]:
            status, _, data = self.request("GET", "/api/balance-movement?period=" + period)
            self.assertEqual(status, 200)
            self.assertEqual(len(data["points"]), days)
            self.assertEqual(data["totals"], {
                "net_cents": 10, "increase_cents": 35, "decrease_cents": 25, "comparisons": 2,
            })
            for point in data["points"][:-1]:
                self.assertIsNone(point["net_cents"])
        self.assertEqual(self.request("GET", "/api/balance-movement", header=False)[0], 401)
