"""Focused offline checks for three newly eligible daily-reward adapters."""
import os
import unittest
from unittest.mock import Mock, patch

import americanluckAPI as american
import funrizeAPI as funrize
import teach_claim_fallback as fallback
import zulaAPI as zula


class ExpandedAdapterBoundaries(unittest.TestCase):
    def test_adapter_only_never_runs_extra_browser_read(self):
        browser = Mock()
        for api, first in ((american, "_probe"), (funrize, "_reward_route"), (zula, "_zula_state")):
            with self.subTest(site=api.__name__):
                with (patch.object(fallback, "fallback_available", return_value=False),
                      patch.object(fallback, "fallback_collect") as collect,
                      patch.object(api, first) as read):
                    self.assertIsNone(api._teach_after_no_legacy_dispatch(browser))
                read.assert_not_called()
                collect.assert_not_called()
        browser.execute_script.assert_not_called()

    def test_american_luck_failed_native_dispatch_is_not_a_fallback_boundary(self):
        browser, card, button = Mock(), Mock(), Mock()
        with patch.multiple(american,
                _sign_in=Mock(return_value="authenticated"), checkpoint_wallet=Mock(),
                _open_coin_store=Mock(return_value=True), _scroll_store_to_rewards=Mock(),
                _probe=Mock(side_effect=lambda _, action, *args:
                            True if action == "collect" else {"store": True}),
                _appears_already_claimed=Mock(return_value=False),
                _daily_bonus_card=Mock(return_value=card),
                _collect_button_inside_card=Mock(return_value=button),
                reward_success_signatures=Mock(return_value=set()), _click=Mock(return_value=False),
                _teach_after_no_legacy_dispatch=Mock()):
            self.assertEqual(american._run(browser,"fixture","fixture",Mock())[0],american.UNVERIFIED)
            self.assertTrue(american._click.called)
            american._teach_after_no_legacy_dispatch.assert_not_called()

    def test_funrize_requires_existing_daily_popup_free_of_receipt_or_lock(self):
        browser = Mock()
        for state, receipts, locked, expected in (
            ("pending", [], None, "claimed"),
            ("overlay", [], None, None),
            ("pending", ["pre-existing"], None, None),
            ("pending", [], {"timer":"01:00:00"}, None),
        ):
            with self.subTest(state=state, receipts=receipts, locked=locked):
                def surface(_, action):
                    if action == "popup":
                        return {"state":"daily"}
                    return {"state":state,"candidates":0,"receipts":receipts}
                with (patch.object(fallback, "fallback_available", return_value=True),
                      patch.object(fallback, "fallback_collect", return_value="claimed") as collect,
                      patch.object(funrize, "_reward_route", return_value="promotions"),
                      patch.object(funrize, "_surface", side_effect=surface),
                      patch.object(funrize, "_observe_locked_streak", return_value=locked),
                      patch.object(funrize, "_teach_receipt_probe", return_value=False)):
                    self.assertEqual(funrize._teach_after_no_legacy_dispatch(browser),expected)
                self.assertEqual(collect.call_count,int(expected is not None))

    def test_zula_requires_daily_scope_and_no_existing_receipt(self):
        browser = Mock()
        for state, package, receipt, expected in (
            ("rewards_modal", "Daily Bonus", False, "claimed"),
            ("checkout", "Daily Bonus", False, None),
            ("rewards_modal", "Weekly Bonus", False, None),
            ("rewards_modal", "Daily Bonus", True, None),
            ("rewards_modal", "Daily Bonus", None, None),
        ):
            with self.subTest(state=state, package=package, receipt=receipt):
                with (patch.object(fallback, "fallback_available", return_value=True),
                      patch.object(fallback, "fallback_collect", return_value="claimed") as collect,
                      patch.object(zula, "_zula_state", return_value={"status":state}),
                      patch.object(zula, "_daily_package", return_value={"text":package}),
                      patch.object(zula, "_teach_receipt_probe", return_value=receipt)):
                    self.assertEqual(zula._teach_after_no_legacy_dispatch(browser),expected)
                self.assertEqual(collect.call_count,int(expected is not None))


class ExpandedReceiptDOM(unittest.TestCase):
    def test_explicit_visible_daily_receipt_only(self):
        chromium = os.environ.get("BALANCE_CHROMIUM") or os.environ.get("CHROMIUM")
        if not chromium:
            self.skipTest("Optional offline Chromium fixture")
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("Optional Playwright fixture")
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=chromium,headless=True,args=["--no-sandbox"])
            try:
                page = browser.new_page()
                page.route("**/*",lambda req:req.abort())
                for api,host,route in ((zula,"zulacasino.com","/lobby"),
                                       (american,"americanluck.com","/lobby"),
                                       (funrize,"funrize.com","/promotions")):
                    def scan(body, route_=route, auth=True):
                        header = ("<header><button>My Account</button></header>" if auth
                                  else "<header><button>Sign in</button></header>")
                        page.set_content("<!doctype html>"+header+"<main>"+body+"</main>")
                        return page.evaluate("""([js,host,route])=>new Function(
                            'location','return function(){'+js+'};')({
                                protocol:'https:',port:'',hostname:host,pathname:route
                            })(host)""",[api._TEACH_RECEIPT_DOM,host,route_])

                    def receipt(text,y=40,role="status"):
                        return f'<div role="{role}" style="position:absolute;top:{y}px">{text}</div>'

                    with self.subTest(site=host):
                        explicit = receipt("Your Daily Bonus was successfully claimed.")
                        self.assertEqual(scan(explicit),["daily-receipt"])
                        self.assertEqual(scan("<p>Daily Bonus</p>"),[])
                        for not_received in (
                            "Congratulations! You received free SC and GC.",
                            "Daily Bonus was claimed by playing a spin.",
                            "Daily Bonus was already claimed.",
                            "Daily Bonus was claimed. Pay $4.99.",
                            "SC balance increased.",
                            "Next reward in 08:00:00.",
                        ):
                            self.assertEqual(scan(receipt(not_received)),[])
                        self.assertIsNone(scan(explicit+receipt("Your Daily Bonus was successfully claimed.",80)))
                        self.assertIsNone(scan(explicit,auth=False))
                        self.assertIsNone(scan(explicit,route_="/checkout"))
                        self.assertIsNone(scan(explicit+receipt("Verify your identity.",80,"alertdialog")))
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
