"""Protected Funrize behavior and both legacy flows' post-result wallet handoff."""
import unittest
from unittest.mock import AsyncMock, Mock, patch

import balance_gatherer as wallets
import cashoomoAPI as cash
import funrizeAPI as fun
from dashboard.catalog import CATALOG


class LegacyRewardWalletTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.sink = Mock()
        wallets.configure_balance_gatherer(CATALOG, self.sink)
        self.addCleanup(wallets.configure_balance_gatherer, [], None)
        self.driver = Mock()
        self.channel = Mock(send=AsyncMock())
        self.actions = []

        async def report(*args, **kwargs):
            self.sink.assert_not_called()
            self.actions.append("report")

        self.channel.send.side_effect = report

        def observe(script, *args):
            if script == wallets._POST_CLAIM_VIEW:
                self.actions.append("marker" if not self.actions or "report" not in self.actions else "final")
                return {"account": True, "ready": True, "lobby": True}
            if script == fun.FUNRIZE_SURFACE:
                if args == ("funrize.com", "wallet"):
                    self.assertIn("report", self.actions)
                    self.actions.append("read")
                    return {"state": "ready", "saw": True, "value": 4.25}
                return {"state": "clear"}
            self.assertEqual(script, wallets._PASSIVE_SNAPSHOT)
            self.assertIn("report", self.actions)
            self.actions.append("read")
            return {"state": "ready", "route": "lobby", "values": {"balance": 4.25}}

        self.driver.execute_script.side_effect = observe

    async def test_cashoomo_reports_then_scans_the_existing_browser(self):
        widget, collect = Mock(), Mock()
        widget.click.side_effect = lambda: self.actions.append("open")
        collect.click.side_effect = lambda: self.actions.append("collect")
        with (patch.object(cash, "_daily_view", side_effect=[
                {"state":"pending"}, {"state":"widget","element":widget},
                {"state":"claim","element":collect,"receipts":[]},
              ] + [{"state":"unavailable", "claimConfirmed":True}] * 7),
              patch.object(cash,"observe_site_access",return_value=None),
              patch.object(cash.asyncio, "sleep", new_callable=AsyncMock)):
            self.driver.get_screenshot_as_png.return_value = None
            with wallets.shared_balance_run("cashoomo", self.driver):
                await cash.claim_cashoomo_bonus(None, self.driver, self.channel)
                self.assertEqual(self.actions, ["marker", "open", "collect", "report"])
            self.sink.assert_called_once_with("cashoomo", balance=4.25)

    async def test_funrize_keeps_modal_before_countdown_and_then_scans(self):
        card = Mock()
        card.click.side_effect = lambda: self.actions.append("modal")
        claim_seen = False
        observe = self.driver.execute_script.side_effect

        def observe_claim(script, *args):
            nonlocal claim_seen
            if script == fun.FUNRIZE_SURFACE and args == ("open",):
                return {"state":"open", "element":card}
            if script == fun.FUNRIZE_SURFACE and args == ("claim",):
                if not self.actions:
                    return {"state":"idle"}
                if not claim_seen:
                    self.actions.append("claim")
                    claim_seen = True
                return {"state":"pending"}
            return observe(script, *args)

        self.driver.current_url = fun.STORE_URL
        self.driver.execute_script.side_effect = observe_claim
        with (patch.object(fun, "_report_access_stop", new_callable=AsyncMock, return_value=False),
              patch.object(fun.asyncio, "sleep", new_callable=AsyncMock),
              patch.object(fun, "_send_unverified", new_callable=AsyncMock),
              patch.object(fun, "_remember_screenshot"),
              patch.object(fun, "read_funrize_modal_countdown", return_value="03:12:10")):
            with wallets.shared_balance_run("funrize", self.driver):
                await fun.funrize_flow(None, self.driver, self.channel)
                self.assertEqual(self.actions, ["modal", "marker", "claim", "marker", "report"])
            self.sink.assert_called_once_with("funrize", balance=4.25)
