"""Offline tests of the shared Cashoomo adapter's no-dispatch Teach exit."""
from contextlib import contextmanager
import json
import shutil
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

import cashoomoAPI as cash


PENDING = {"state": "pending", "dailyPanel": True, "receipts": []}
RECEIPT = "You have claimed your daily reward!"


@contextmanager
def _approved(callback, *, profile=True):
    store = Mock()
    store.claim_fallback_profile.return_value = ("approved", {}) if profile else None
    with (
        patch("teach_hooks.current_adapter_run", return_value="bound legacy run"),
        patch("teach_capture._capture_store", return_value=store),
        patch.dict(sys.modules, {"teach_claim_fallback": SimpleNamespace(fallback_collect=callback)}),
    ):
        yield


class CashoomoTeachReceiptTests(unittest.TestCase):
    def test_explicit_receipt_is_tristate_and_timer_or_wallet_is_not_proof(self):
        driver = Mock()
        driver.execute_script.return_value = True
        for view, state in (
            (PENDING, False),
            ({"state": "unavailable", "claimConfirmed": True, "receipts": []}, False),
            ({"state": "unavailable", "receipts": [RECEIPT]}, True),
            ({"state": "unavailable", "receipts": ["Daily bonus was collected"]}, True),
            ({"state": "unavailable", "receipts": ["Wallet credited"]}, None),
            ({"state": "unavailable", "receipts": ["Already claimed today"]}, None),
            ({"state": "unavailable", "receipts": [RECEIPT, "Daily Bonus claimed"]}, None),
            ({"state": "blocked", "receipts": [RECEIPT]}, None),
            ({"state": "login", "receipts": [RECEIPT]}, None),
            ({"state": "ambiguous", "receipts": [RECEIPT]}, None),
            ({"state": "unknown", "receipts": []}, None),
            ({"state": "pending"}, None),
        ):
            with self.subTest(view=view), patch.object(cash, "_daily_view", return_value=view):
                self.assertIs(cash._teach_receipt_probe(driver), state)
        driver.execute_script.return_value = False
        with patch.object(cash, "_daily_view", return_value={"state": "unavailable", "receipts": [RECEIPT]}) as read:
            self.assertIsNone(cash._teach_receipt_probe(driver))
        read.assert_not_called()

    @unittest.skipUnless(shutil.which("node"), "Node is optional for the sign-in script check")
    def test_signed_in_evidence_needs_both_visible_controls_on_exact_host_and_lobby(self):
        js = """const source = JSON.parse(process.argv[1]);
const test = new Function('location','document','getComputedStyle',source);
const visible = {getClientRects:()=>[{}],closest:()=>null,checkVisibility:()=>true};
const hidden = {...visible,checkVisibility:()=>false};
const run = (url,wallet,deposit,auth=false) => {
    const nodes = {
        '.coins__toggler': wallet ? [wallet] : [],
        'button.btn-deposit': deposit ? [deposit] : [],
        'input[type=password],input[autocomplete="one-time-code"],[data-event_name="Submit Login"]':
            auth ? [visible] : [],
    };
    return test(new URL(url), {querySelectorAll:s=>nodes[s] || []}, ()=>({visibility:'visible'}));
};
process.stdout.write(JSON.stringify([
    run('https://cashoomo.com/',visible,visible),
    run('https://www.cashoomo.com/es/main/',visible,visible),
    run('https://cashoomo.com/main',hidden,visible),
    run('https://cashoomo.com/main',visible,null),
    run('https://cashoomo.com/main',visible,visible,true),
    run('https://cashoomo.com/checkout',visible,visible),
    run('https://cashoomo.com.example.test/main',visible,visible),
    run('http://cashoomo.com/main',visible,visible),
]));"""
        result = subprocess.run(["node", "-e", js, json.dumps(cash._TEACH_SIGNED_IN)],
                                capture_output=True, text=True, check=True, timeout=10)
        self.assertEqual(json.loads(result.stdout), [True, True] + [False] * 6)

    def test_nonapproved_or_nonexisting_legacy_run_never_reads_browser(self):
        driver, callback = Mock(), Mock(return_value="claimed")
        with _approved(callback, profile=False), patch.object(cash, "_daily_view") as read:
            self.assertIsNone(cash._teach_after_no_dispatch(driver))
        with patch("teach_hooks.current_adapter_run", return_value=None), patch.object(cash, "_daily_view") as inactive:
            self.assertIsNone(cash._teach_after_no_dispatch(driver))
        driver.execute_script.assert_not_called()
        callback.assert_not_called()
        read.assert_not_called()
        inactive.assert_not_called()

    def test_fresh_exact_missing_state_no_prior_receipt_only(self):
        driver = Mock()
        for view in (
            {"state": "claim", "dailyPanel": True, "receipts": []},
            {"state": "unavailable", "dailyPanel": True, "receipts": []},
            {"state": "pending", "receipts": []},
            {**PENDING, "receipts": [RECEIPT]},
            {**PENDING, "countdown": "11:35:22"},
            {**PENDING, "claimConfirmed": True},
            {**PENDING, "element": object()},
        ):
            callback = Mock(return_value="claimed")
            with self.subTest(view=view), _approved(callback), patch.object(cash, "_daily_view", return_value=view):
                self.assertIsNone(cash._teach_after_no_dispatch(driver))
            callback.assert_not_called()

    def test_uses_explicit_receipt_callback_and_handles_exception_as_uncertain(self):
        driver = Mock(execute_script=Mock(return_value=True))
        callback = Mock(return_value="claimed")
        with (
            _approved(callback),
            patch.object(cash, "_daily_view", side_effect=[PENDING, PENDING,
                {"state": "unavailable", "receipts": [RECEIPT]}]),
        ):
            self.assertEqual(cash._teach_after_no_dispatch(driver), "claimed")
            self.assertTrue(callback.call_args.kwargs["verify_receipt"]())
        self.assertEqual(callback.call_args.args, (driver, "cashoomo"))
        callback.assert_called_once()
        callback = Mock(side_effect=TimeoutError("unknown dispatch"))
        with _approved(callback), patch.object(cash, "_daily_view", return_value=PENDING):
            self.assertEqual(cash._teach_after_no_dispatch(driver), "unverified")
        callback.assert_called_once()


class CashoomoTeachHandoffTests(unittest.IsolatedAsyncioTestCase):
    async def _flow(self, views, result):
        driver, channel = Mock(current_url=cash.MAIN_URL), Mock()
        with (
            patch.object(cash, "_daily_view", side_effect=views),
            patch.object(cash, "checkpoint_wallet"),
            patch.object(cash, "emit_casino_event"),
            patch.object(cash.asyncio, "sleep", new_callable=AsyncMock),
            patch.object(cash, "_report_daily_outcome", new_callable=AsyncMock) as report,
            patch.object(cash, "_teach_after_no_dispatch", return_value=result) as teach,
        ):
            await cash.claim_cashoomo_bonus(None, driver, channel)
        return driver, channel, report, teach

    async def test_loop_exhaustion_only_one_handoff_with_existing_daily_panel(self):
        for result, status in (("claimed", "claimed"), ("unverified", "unverified"), (None, "unverified")):
            with self.subTest(result=result):
                driver, channel, report, teach = await self._flow([PENDING] * 25, result)
                teach.assert_called_once_with(driver)
                report.assert_awaited_once_with(channel, driver, status, PENDING)
                driver.get.assert_not_called()

    async def test_widget_click_excludes_handoff_even_after_daily_panel_appears(self):
        widget = Mock()
        views = [PENDING, {"state": "widget", "element": widget}] + [PENDING] * 23
        _, _, report, teach = await self._flow(views, "claimed")
        widget.click.assert_called_once_with()
        teach.assert_not_called()
        self.assertEqual(report.call_args.args[2], "unverified")

    async def test_legacy_click_exception_never_invokes_teach(self):
        target = Mock()
        target.click.side_effect = cash.WebDriverException("outcome unknown")
        ready = {"state": "claim", "element": target, "receipts": []}
        _, _, report, teach = await self._flow([ready, ready] + [PENDING] * 24, "claimed")
        target.click.assert_called_once_with()
        teach.assert_not_called()
        self.assertEqual(report.call_args.args[2], "unverified")


if __name__ == "__main__":
    unittest.main()
