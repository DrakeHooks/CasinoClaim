"""Offline checks of the only legacy exits allowed to hand off a taught Collect."""
from contextlib import asynccontextmanager, contextmanager
import os
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

import reelzappyAPI as reel
import sportzinoAPI as sport


@contextmanager
def callback(result=None, *, error=None):
    method = Mock(return_value=result, side_effect=error)
    with patch.dict(sys.modules, {"teach_claim_fallback": SimpleNamespace(fallback_collect=method)}):
        yield method


class ReelZappyTeachBoundaryTest(unittest.TestCase):
    def test_expired_legacy_search_can_hand_off_named_free_surface_once(self):
        browser, evidence = Mock(), Mock()

        def probe(_browser, name):
            return {
                "daily": {"store": True, "cards": 0},
                "teach-free-surface": True, "receipts": [], "teach-explicit-receipts": [],
                "store": Mock(),
            }.get(name)

        with (patch.object(reel, "_probe", side_effect=probe), patch.object(reel, "_login"),
              patch.object(reel, "_wait_signed_in"),
              patch.object(reel, "capture_reelzappy_header"),
              patch.object(reel, "observe_teach") as observe,
              patch.object(reel, "monotonic", side_effect=(0, 0, 21)),
              callback("claimed") as teach):
            reel._login.return_value = None
            reel._wait_signed_in.return_value = None
            result = reel._run(browser, "offline", "offline", evidence)
        self.assertEqual(teach.call_count, 1)
        self.assertEqual(teach.call_args.args, (browser, "reelzappy"))
        self.assertTrue(callable(teach.call_args.kwargs["verify_receipt"]))
        self.assertEqual(result[0], reel.CLAIMED)
        self.assertIsNone(result[2])
        self.assertEqual(observe.call_args.args[1:4], ("reelzappy", "after", "claimed"))

    def test_locked_stale_receipt_or_unproven_surface_cannot_dispatch(self):
        browser = Mock()
        for fresh, surface, receipts in (
            ({"blocked": "access challenge"}, True, []),
            ({"store": False}, True, []),
            ({"store": True, "locked": True}, True, []),
            ({"store": True, "cards": 2}, True, []),
            ({"store": True, "candidates": 2}, True, []),
            ({"store": True, "candidates": 1, "enabled": False}, True, []),
            ({"store": True}, False, []),
            ({"store": True}, True, ["pre-existing"]),
            ({"store": True}, True, None),
        ):
            with self.subTest(fresh=fresh, surface=surface, receipts=receipts):
                with (patch.object(reel, "_probe", side_effect=(fresh, surface, receipts)),
                      callback("claimed") as teach):
                    self.assertIsNone(reel._teach_after_no_legacy_dispatch(browser))
                teach.assert_not_called()

    def test_uncertain_native_legacy_click_never_enables_a_fallback(self):
        browser, evidence, target = Mock(), Mock(), Mock()
        target.click.side_effect = reel.StaleElementReferenceException()

        def probe(_browser, name):
            return {
                "daily": {"daily": True, "store": True, "enabled": True},
                "receipts": [], "collect": target,
            }.get(name)

        with (patch.object(reel, "_probe", side_effect=probe), patch.object(reel, "_login",return_value=None),
              patch.object(reel, "_wait_signed_in",return_value=None),
              patch.object(reel, "capture_reelzappy_header"),
              patch.object(reel, "observe_teach"),
              patch.object(reel, "monotonic", return_value=0),
              callback("claimed") as teach):
            result = reel._run(browser, "offline", "offline", evidence)
        self.assertEqual(result[0], reel.UNVERIFIED)
        target.click.assert_called_once_with()
        teach.assert_not_called()


class ExplicitTeachReceiptTest(unittest.TestCase):
    def test_strict_receipt_probe_is_tri_state_for_both_adapters(self):
        browser = Mock()
        for api, name in ((reel, "_probe"), (sport, "_safe_js")):
            for result, expected in (([], False), (["daily-receipt"], True),
                                     (None, None), ({"blocked":"protected"}, None),
                                     (["daily-receipt", "daily-receipt"], None),
                                     (["generic wallet credit"], None)):
                with self.subTest(site=api.__name__, result=result):
                    with patch.object(api, name, return_value=result) as probe:
                        self.assertIs(api._teach_receipt_probe(browser), expected)
                    self.assertEqual(probe.call_args.args[-1], "teach-explicit-receipts")


class ReelZappyTeachSurfaceDOMTest(unittest.TestCase):
    def test_named_safe_card_can_be_found_without_a_legacy_label(self):
        chromium = os.environ.get("BALANCE_CHROMIUM")
        if not chromium:
            self.skipTest("Optional offline Chromium fixture")
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("Optional offline Playwright fixture")

        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=chromium, headless=True, args=["--no-sandbox"])
            try:
                page = browser.new_page()
                page.route("**/*", lambda request: request.abort())

                def scan(body):
                    page.set_content("<!doctype html><main>" + body + "</main>")
                    return page.evaluate("""(script)=>{
                        const read=new Function('location','return function(){'+script+'};')(
                            {origin:'https://reelzappy.com',pathname:'/lobby'});
                        return {legacy:read('collect'),fallbackReady:read('teach-free-surface')};
                    }""", reel.REELZAPPY_DOM)

                def card(extra="", attrs=""):
                    return ('<article class="daily-bonus-card" '+attrs+'>'
                            '<h3>Progressive Daily Bonus</h3>'
                            '<button type="button">Claim my free daily reward</button>'
                            +extra+'</article>')

                def store(cards):
                    return '<div role="dialog"><h2>Coin Store</h2>'+cards+'</div>'

                self.assertEqual(scan(store(card())), {"legacy": None, "fallbackReady": True})
                for fixture in (
                    store(card() + card()),
                    store(card("<p>Next reward in 12:30:00</p>")),
                    store(card(attrs='aria-busy="true"')),
                    store(card("<a href='/checkout'>Buy Now</a>")),
                    '<dialog open><h2>Weekly Reward</h2><button>Collect</button></dialog>',
                ):
                    self.assertIsNot(scan(fixture)["fallbackReady"], True)
            finally:
                browser.close()


class ExplicitTeachReceiptDOMTest(unittest.TestCase):
    def test_native_strict_receipts_reject_generic_paid_and_ambiguous_evidence(self):
        chromium = os.environ.get("BALANCE_CHROMIUM")
        if not chromium:
            self.skipTest("Optional offline Chromium fixture")
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.skipTest("Optional offline Playwright fixture")
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=chromium, headless=True, args=["--no-sandbox"])
            try:
                page = browser.new_page()
                page.route("**/*", lambda request: request.abort())
                for api, script, host, route in (
                    (reel, reel.REELZAPPY_DOM, "reelzappy.com", "/lobby"),
                    (sport, sport.REWARDS_DOM, "sportzino.com", "/"),
                ):
                    def scan(body):
                        page.set_content("<!doctype html><main>"+body+"</main>")
                        return page.evaluate("""([script,host,path]) => new Function(
                            'location','return function(){'+script+'};')({
                                origin:'https://'+host,hostname:host,protocol:'https:',port:'',pathname:path
                            })('teach-explicit-receipts')""", [script, host, route])

                    def receipt(content, y=20):
                        return f'<div role="status" style="position:absolute;top:{y}px">{content}</div>'
                    with self.subTest(site=api.__name__):
                        explicit = receipt("Your Daily Bonus was successfully claimed.")
                        self.assertEqual(scan(explicit), ["daily-receipt"])
                        self.assertEqual(scan("<p>Daily Reward</p>"), [])
                        self.assertEqual(scan(receipt("Congratulations! You received free GC and SC.")), [])
                        self.assertEqual(scan(receipt("Daily Bonus was claimed with a paid spin.")), [])
                        self.assertEqual(scan(receipt("Daily Bonus was claimed. Checkout $4.99.")), [])
                        self.assertEqual(scan(receipt("Daily Bonus was already claimed.")), [])
                        self.assertIsNone(scan(explicit+receipt("Your Daily Bonus was successfully claimed.", 80)))
            finally:
                browser.close()


class SportzinoTeachBoundaryTest(unittest.TestCase):
    def test_only_exhaustion_invokes_callback_never_a_native_attempt(self):
        browser = Mock()
        target = Mock()
        for legacy_target, raises, checkout, stage, expected in (
            (None, False, False, "rewards", True),
            (target, True, False, "rewards", False),
            (target, False, False, "rewards", False),
            (None, False, True, "rewards", False),
            (None, False, False, "protected", False),
        ):
            with self.subTest(raises=raises, checkout=checkout, stage=stage, expected=expected):
                target.reset_mock()
                target.click.side_effect = RuntimeError("mock stale") if raises else None
                no_dispatch = Mock()

                def probe(_browser, _script, action, **_):
                    return legacy_target if action == "daily-target" else False

                with (patch.object(sport, "_safe_js", side_effect=probe),
                      patch.object(sport, "_rewards_dialog_open", return_value=stage != "protected"),
                      patch.object(sport, "_rewards_stage", return_value=stage),
                      patch.object(sport, "_visible_checkout_detected", return_value=checkout),
                      patch.object(sport, "emit_casino_event")):
                    sport._click_daily_collect(browser, on_no_dispatch=no_dispatch)
                self.assertEqual(no_dispatch.call_count, int(expected))
                self.assertEqual(target.click.call_count, int(legacy_target is not None and not checkout))

    def test_named_daily_card_and_empty_receipt_are_both_required(self):
        browser = Mock()
        plain = {"dailyRootCount": 1, "dailyText": "Progressive Daily Bonus", "enabledCollectCount": 0}
        for status, card, receipts, expected in (
            ("rewards", plain, [], True),
            ("protected", plain, [], False),
            ("rewards", {**plain, "busy": True}, [], False),
            ("rewards", {**plain, "dailyRootCount": 2}, [], False),
            ("rewards", {**plain, "enabledCollectCount": 2}, [], False),
            ("rewards", {**plain, "disabledCollectCount": 1}, [], False),
            ("rewards", {**plain, "dailyText":"Next reward in: 12:34:56"}, [], False),
            ("rewards", plain, ["existing"], False),
            ("rewards", plain, None, False),
        ):
            with self.subTest(status=status, card=card, receipts=receipts):
                with (patch.object(sport, "_current_state", return_value={"status": status}),
                      patch.object(sport, "_daily_claim_observation", return_value=card),
                      patch.object(sport, "_safe_js", return_value=receipts), callback("claimed") as teach):
                    self.assertEqual(sport._teach_after_no_legacy_dispatch(browser),
                                     "claimed" if expected else None)
                self.assertEqual(teach.call_count, int(expected))
                if expected:
                    self.assertEqual(teach.call_args.args, (browser, "sportzino"))
                    self.assertTrue(callable(teach.call_args.kwargs["verify_receipt"]))

    def test_callback_error_is_terminal_unverified(self):
        browser = Mock()
        with (patch.object(sport, "_current_state", return_value={"status": "rewards"}),
              patch.object(sport, "_daily_claim_observation", return_value={"dailyRootCount": 1}),
              patch.object(sport, "_safe_js", return_value=[]),
              callback(error=RuntimeError("result unknown")) as teach):
            self.assertEqual(sport._teach_after_no_legacy_dispatch(browser), "unverified")
        self.assertEqual(teach.call_count, 1)
        self.assertEqual(teach.call_args.args, (browser, "sportzino"))
        self.assertTrue(callable(teach.call_args.kwargs["verify_receipt"]))


class SportzinoFallbackReportingTest(unittest.IsolatedAsyncioTestCase):
    async def test_terminal_fallback_states_use_normal_status_without_retry(self):
        browser, channel = Mock(), Mock()
        for outcome, text in (("claimed", "Sportzino Daily Bonus Claimed!"),
                              ("unverified", "Sportzino Daily Bonus Unverified.")):
            evidence = Mock()
            evidence.send = AsyncMock()

            @asynccontextmanager
            async def session(_channel):
                yield browser, evidence

            def never_dispatched(_browser, *, on_no_dispatch):
                on_no_dispatch()
                return False

            with self.subTest(outcome=outcome):
                with patch.multiple(sport,
                    _report_browser_errors=session,
                    read_login=Mock(return_value="offline:offline"),
                    _login=Mock(return_value={"status":"authenticated","reason":"fixture"}),
                    _page_snapshot=Mock(return_value={"url":"https://sportzino.com/"}),
                    _handle_cookie_consent=Mock(), _close_popups_before_rewards=Mock(),
                    _is_login_page=Mock(return_value=False), checkpoint_wallet=Mock(),
                    capture_sportzino_header=Mock(), _open_rewards=Mock(return_value=True),
                    _wait_for_daily_surface=Mock(), _current_state=Mock(return_value={"status":"rewards"}),
                    _daily_claim_observation=Mock(return_value={"dailyRootCount":1}),
                    _daily_receipts=Mock(return_value=set()), _rewards_dialog_open=Mock(return_value=True),
                    observe_teach=Mock(), _click_daily_collect=Mock(side_effect=never_dispatched),
                    _teach_after_no_legacy_dispatch=Mock(return_value=outcome),
                    _wait_for_claim_result=Mock()):
                    await sport.Sportzino(None, None, channel)
                    self.assertEqual(sport._click_daily_collect.call_count, 1)
                    sport._teach_after_no_legacy_dispatch.assert_called_once_with(browser)
                    sport._wait_for_claim_result.assert_not_called()
                    self.assertEqual(sport.observe_teach.call_args.args[1:4], ("sportzino", "after", outcome))
                evidence.send.assert_awaited_once()
                self.assertEqual(evidence.send.call_args.kwargs["discord_message"], text)
                self.assertFalse(evidence.send.call_args.kwargs["capture_current"])


if __name__ == "__main__":
    unittest.main()
