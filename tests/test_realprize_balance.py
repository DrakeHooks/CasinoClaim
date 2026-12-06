"""Offline coverage for RealPrize's display-only SC wallet scan and event outcomes."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, call, patch

import balance_gatherer as gatherer


LOBBY = "https://realprize.com/"
CATALOG = [
    {"id": "realprize", "url": LOBBY, "mode": "auto"},
    {"id": "jumbo", "url": "https://jumbo88.com/", "mode": "auto"},
]
CHROMIUM = os.getenv("BALANCE_CHROMIUM") or shutil.which("chromium") or shutil.which("google-chrome")


class RealPrizeCaptureTests(unittest.TestCase):
    def setUp(self):
        self.sink, self.log = Mock(), Mock()
        gatherer.configure_balance_gatherer(CATALOG, self.sink, event_sink=self.log)
        self.addCleanup(gatherer.configure_balance_gatherer, [], None)
        self.reader = gatherer._read_realprize_wallet
        patcher = patch.object(gatherer, "_read_realprize_wallet",
                               side_effect=lambda driver, lobby: self.reader(driver, lobby, pause=lambda _: None))
        patcher.start()
        self.addCleanup(patcher.stop)

    def _capture(self, samples):
        driver = Mock()
        sequence = iter(samples)
        def observe(script, host, *args):
            self.assertEqual(host, "realprize.com")
            if script == gatherer._REALPRIZE_BALANCES:
                read = next(sequence)
                if isinstance(read, Exception):
                    raise read
                return read
            self.assertEqual(script, gatherer._RECOVERY_SNAPSHOT)
            self.assertEqual(args[:2], ("/", "read"))
            return None  # No authenticated generic view established.
        driver.execute_script.side_effect = observe
        gatherer.capture_shared_balance("realprize", driver)
        self.assertTrue(driver.mock_calls)
        self.assertEqual(driver.mock_calls[0], call.execute_script(gatherer._REALPRIZE_BALANCES, "realprize.com"))

    @staticmethod
    def _sample(values=None, *, saw=True, conflict=False):
        return {"values": values or {}, "conflicting": conflict, "sawWallet": saw}

    def test_detects_fresh_balance_after_transient_value_without_click(self):
        self._capture([
            self._sample({"balance": 0.13, "redeemable": 0.1}),
            self._sample({"balance": 0.83, "redeemable": 0.1}),
            self._sample({"balance": 0.83, "redeemable": 0.1}),
        ])
        self.sink.assert_called_once_with("realprize", balance=0.83, redeemable=0.1)
        self.assertEqual(self.log.call_args_list, [
            call("wallet_check", "realprize"), call("wallet_both", "realprize"),
        ])

    def test_unstable_or_conflicting_evidence_never_replaces_account(self):
        self._capture([self._sample({"balance": value}) for value in [1, 2, 3, 4]])
        self.sink.assert_not_called()
        self.assertEqual(self.log.call_args_list, [
            call("wallet_check", "realprize"), call("wallet_conflicting", "realprize"),
        ])

    def test_confirmed_redeemable_does_not_turn_conflicting_account_into_total(self):
        self._capture([self._sample({"redeemable": 0.21}, conflict=True)] * 4)
        self.sink.assert_called_once_with("realprize", redeemable=0.21)
        self.log.assert_called_with("wallet_redeemable", "realprize")

    def test_navigation_disqualifies_a_previously_visible_value(self):
        self._capture([self._sample({"balance": 0.83}), None])
        self.sink.assert_not_called()
        self.log.assert_called_with("wallet_no_read", "realprize")

    def test_blank_page_does_not_wait_or_report_success(self):
        self._capture([self._sample(saw=False)])
        self.sink.assert_not_called()
        self.log.assert_called_with("wallet_no_read", "realprize")

    def test_sink_rejection_and_erroneous_reads_remain_nonfatal(self):
        self.sink.return_value = False
        self._capture([self._sample({"balance": 0})] * 2)
        self.log.assert_called_with("wallet_not_tracked", "realprize")
        self._capture([RuntimeError("Never log exception-text")])
        self.assertEqual(self.log.call_args_list[-2:], [
            call("wallet_check", "realprize"), call("wallet_read_error", "realprize"),
        ])
        self.assertEqual(self.sink.call_count, 1)
        driver = Mock()
        driver.execute_script.side_effect = OSError("Never log exception-text")
        gatherer.capture_shared_balance("jumbo", driver)
        self.log.assert_called_with("wallet_read_error", "jumbo")


@unittest.skipUnless(CHROMIUM, "Chromium is required for RealPrize wallet DOM fixtures")
class RealPrizeBalanceDOMTests(unittest.TestCase):
    def test_realprize_header_amount_and_safety_boundaries(self):
        fixture = r"""
const decode = new Function('location', 'return function(){' + SCRIPT + '}');
const target = document.querySelector('main');
let clicks = 0;
target.addEventListener('click', () => { clicks++ });
const wallet = (v='0.83', code='sc', marker='', label='Buy Sweepstakes Coins', extra='') =>
    '<button type="button" aria-label="'+label+'" '+extra+'><span class="flex payment-control"><span class="flex" '+marker+'><span>'+code+'</span><span>'+v+'</span></span></span><span aria-hidden="true">+</span></button>';
const header = v => '<header>' + v + '</header>';
const hidden = wallet('19.90','sc','','Buy Sweepstakes Coins','hidden');
const redeemable = '<div data-testid="wallet"><p>Redeemable Sweeps Coins Balance</p><strong>SC 0.33</strong></div>';
const block = '<dialog open style="position:fixed;inset:0;margin:0;width:100vw;height:100vh;z-index:9999"><h2>New offer</h2></dialog>';
const receipt = block.replace('New offer','Daily prize successfully claimed');
function scan(html, opts={}) {
    target.innerHTML = html;
    return decode({protocol:'https:',hostname:'realprize.com',port:'',pathname:'/',...opts}).call({},'realprize.com');
}
const results=[
    scan(header(wallet())),
    scan(header(wallet('0'))),
    scan(header(wallet('1,004.05','SC','style="width:calc(3ch + var(--balance-reading-code))"','More coins'))),
    scan(header(wallet()+hidden)),
    scan(header(wallet()+wallet('0.87'))),
    scan(header(wallet()+redeemable)),
    scan(header(wallet()) + '<article>' + wallet('50.00') + '</article>'),
    scan(header(wallet('0.83','GC'))),
    scan(header(wallet('$8.30'))),
    scan(header(wallet('1 20'))),
    scan(header(wallet())+'<div role="dialog">Order summary</div>'),
    scan(header(wallet())+'<div data-testid="checkout-panel">Continue</div>'),
    scan(header(wallet())+'<input type="password">'),
    scan(header(wallet()+'<button>Log in</button>')),
    scan(header(wallet()),{pathname:'/checkout'}),
    scan(header(wallet()),{hostname:'realprize.com.example.invalid'}),
    scan(header(wallet()),{protocol:'http:'}),
    scan(header(wallet())+block),
    scan(header(wallet())+receipt),
    scan('<article>'+header(wallet())+'</article>'),
    scan(header(wallet('0.83','SC','','Buy Sweepstakes Coins','aria-hidden="true"'))),
    scan(header(wallet())+'<div role="alertdialog">Verify that you are human</div>'),
];
document.querySelector('pre').textContent=JSON.stringify({results,clicks});
"""
        with tempfile.TemporaryDirectory() as folder:
            page = Path(folder) / "wallet.html"
            page.write_text('<!DOCTYPE html><meta charset="utf-8"><style>.flex{display:flex}</style>'
                            '<main></main><pre id="result"></pre><script>const SCRIPT='
                            + json.dumps(gatherer._REALPRIZE_BALANCES) + ';' + fixture + '</script>',
                            encoding="utf-8")
            response = subprocess.run([CHROMIUM, "--headless", "--no-sandbox", "--disable-dev-shm-usage",
                                       "--disable-background-networking", f"--user-data-dir={folder}/profile",
                                       "--dump-dom", page.as_uri()], capture_output=True, text=True,
                                      check=True, timeout=30)
        actual = json.loads(re.search(r'<pre id="result">(.*?)</pre>', response.stdout, re.S).group(1))
        self.assertEqual(actual["clicks"], 0)
        sample = RealPrizeCaptureTests._sample
        self.assertEqual(actual["results"], [
            sample({"balance": 0.83}), sample({"balance": 0}), sample({"balance": 1004.05}),
            sample({"balance": 0.83}), sample(conflict=True),
            sample({"balance": 0.83, "redeemable": 0.33}), sample({"balance": 0.83}),
            sample(), sample(), sample(), None, None, None, None, None, None, None,
            sample(), sample({"balance":0.83}), sample(saw=False), sample(saw=False), None,
        ])
