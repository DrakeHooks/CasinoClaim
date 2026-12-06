"""Offline visible-wallet fixtures and per-browser checkpoint isolation."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest
from contextlib import contextmanager
from unittest.mock import Mock, call, patch

import balance_gatherer as gatherer


CHROMIUM = os.getenv("BALANCE_CHROMIUM") or shutil.which("chromium") or shutil.which("google-chrome")


@contextmanager
def existing(browser):
    yield browser


class WalletCheckpointTests(unittest.TestCase):
    def setUp(self):
        self.sink, self.log = Mock(), Mock()
        gatherer.configure_balance_gatherer(
            [{"id": "sportzino", "url": "https://sportzino.com/lobby", "mode": "auto"}],
            self.sink, self.log,
        )
        self.addCleanup(gatherer.configure_balance_gatherer, [], None)
        self.driver = Mock()
        self.browser = Mock(driver=self.driver)
        stable = gatherer._stable_visible
        patcher = patch.object(gatherer, "_stable_visible",
                               side_effect=lambda d, u: stable(d, u, pause=lambda _: None))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_uses_only_fresh_fields_after_claim(self):
        reading = {"balance": 2.0, "redeemable": 0.83}
        scripts = []
        def dom(script, host, *args):
            self.assertEqual(host, "sportzino.com")
            scripts.append(script)
            if script == gatherer._POST_CLAIM_VIEW:
                return {"account": True}
            if script == gatherer._VISIBLE_BALANCES:
                return reading.copy()
            return None
        self.driver.execute_script.side_effect = dom
        with gatherer.balance_browser(existing(self.browser), "sportzino"):
            gatherer.checkpoint_wallet("sportzino", self.browser)
            self.assertEqual(scripts, [gatherer._POST_CLAIM_VIEW])
            self.sink.assert_not_called()
            reading = {"balance": 3.25}
        self.sink.assert_called_once_with("sportzino", balance=3.25)
        self.assertEqual(self.log.call_args_list, [
            call("wallet_check", "sportzino"), call("wallet_account", "sportzino"),
        ])

    def test_refuses_final_capture_on_protected_redirect(self):
        def dom(script, host, *args):
            self.assertEqual(script, gatherer._POST_CLAIM_VIEW)
            return marker
        marker = {"account": True}
        self.driver.execute_script.side_effect = dom
        with gatherer.balance_browser(existing(self.browser), "sportzino"):
            gatherer.checkpoint_wallet("sportzino", self.browser)
            marker = None
        self.sink.assert_not_called()
        self.log.assert_called_with("wallet_protected", "sportzino")


class FortuneNormalizationTests(unittest.TestCase):
    def test_native_fc_established_sc_and_usd_are_only_converted_once(self):
        normalize = gatherer._normalize_fortune_wins
        self.assertEqual(normalize({"fc": {"balance": 200, "redeemable": 125}}),
                         ({"balance": 2.0, "redeemable": 1.25}, False))
        self.assertEqual(normalize({"fc": {"balance": 150, "redeemable": 25},
                                    "sc": {"balance": 1.5}, "usd": {"redeemable": 0.25}}),
                         ({"balance": 1.5, "redeemable": 0.25}, False))
        self.assertEqual(normalize({"usd": {"balance": 2.0}}), ({"balance": 2.0}, False))
        self.assertEqual(normalize({"fc": {"balance": 200, "redeemable": 125},
                                    "usd": {"balance": 200.0}}),
                         ({"redeemable": 1.25}, True))
        self.assertEqual(normalize({"fc": {"balance": 0}, "conflicts": ["balance"]}), ({}, True))


@unittest.skipUnless(CHROMIUM, "Chromium is required for focused wallet DOM fixtures")
class WalletProfilesDOMTests(unittest.TestCase):
    def test_visible_profiles_and_transaction_avoidance(self):
        script = r"""
const compile = js=>new Function('location', 'return function(){'+js+'};');
const socket = document.querySelector('main');
const user = '<button aria-label="Open profile">Profile</button>';
const slot = content=>'<header>'+user+content+'</header>';
const pair = '<div data-testid="currency-toggle"><button aria-label="Switch to Gold Coins" aria-pressed="true">GC</button>'+
    '<button aria-label="Switch to Sweepstakes Coins" aria-pressed="false">SC</button></div>';
function see(html, host, js, pathname='/lobby') {
    socket.innerHTML=html;
    return compile(js)({hostname:host, protocol:'https:', port:'', pathname}).call({}, host);
}
const n = 'fortunewins.com', a = 'americanluck.com', z = 'zulacasino.com', s = 'sportzino.com';
const check = (html,host,js,path)=>see(slot(html),host,js,path);
const example = '<div data-testid="wallet"><span>FC Balance: 200 FC</span><span>Redeemable: 125 FC</span></div>';
const got = [
    check(example, n, FORTUNE),
    check('<div class="wallet"><span>Account Balance: $2.25</span><span>Redeemable Balance: USD 1.20</span></div>', n, FORTUNE),
    check('<div class="wallet"><span>SC Balance: 2.25</span><span>Redeemable SC: 1.20</span></div>', n, FORTUNE),
    check('<div class="wallet"><span>Gold Coins Balance: 200 GC</span><div class="package-card"><span>FC Balance: 200 FC</span></div> $49.99</div>', n, FORTUNE),
    check(example,n,FORTUNE,'/checkout'),
    see(slot(example)+'<h1>Human verification required</h1>', n, FORTUNE),
    check(example,'lookalike.fortunewins.com',FORTUNE),
    check('<div data-cy="wallet"><span data-qa="sc-balance">4.00</span><div><p>Available to redeem</p><span>1.25 SC</span></div></div>',a,SCAN),
    check('<div data-testid="wallet"><span>Sweeps Cash Balance: 7.50</span><span>Redeemable SC: 3.10</span></div>',s,SCAN),
    check('<div class="balance"><span aria-label="SC balance">16.23</span><strong>Redeemable SC: 5.25</strong></div>','rollingriches.com',SCAN),
    check(pair,z,SWITCH)?.selected, check(pair,a,SWITCH)?.selected, check(pair,s,SWITCH)?.selected,
    check(pair,'rollingriches.com',SWITCH),
    check(pair.replace('Switch to Sweepstakes Coins','Buy Sweepstakes Coins'),s,SWITCH),
    see(slot(pair)+'<div role="dialog">Payment method</div>',a,SWITCH),
];
document.getElementById('out').textContent=JSON.stringify(got);
"""
        settings = {"SCAN": gatherer._VISIBLE_BALANCES, "FORTUNE": gatherer._FORTUNE_WINS_BALANCES,
                    "SWITCH": gatherer._ZULA_TOGGLE}
        declarations = "\n".join(f"const {name} = {json.dumps(value)};" for name, value in settings.items())
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "wallet-profiles.html"
            path.write_text('<!doctype html><meta charset=utf-8><main></main><pre id="out"></pre><script>'
                            + declarations + "\n" + script + "</script>", encoding="utf-8")
            output = subprocess.run([CHROMIUM, "--headless", "--no-sandbox", "--disable-dev-shm-usage",
                                     "--disable-background-networking", f"--user-data-dir={folder}/profile",
                                     "--dump-dom", path.as_uri()], text=True, capture_output=True,
                                    check=True, timeout=30).stdout
        actual = json.loads(re.search(r'<pre id="out">(.*?)</pre>', output, re.S).group(1))
        self.assertEqual(actual, [
            {"sc": {}, "fc": {"balance": 200, "redeemable": 125}, "usd": {}, "conflicts": []},
            {"sc": {}, "fc": {}, "usd": {"balance": 2.25, "redeemable": 1.2}, "conflicts": []},
            {"sc": {"balance": 2.25, "redeemable": 1.2}, "fc": {}, "usd": {}, "conflicts": []},
            {"sc": {}, "fc": {}, "usd": {}, "conflicts": []}, None, None, None,
            {"balance": 4, "redeemable": 1.25}, {"balance": 7.5, "redeemable": 3.1},
            {"balance": 16.23, "redeemable": 5.25}, "gc", "gc", "gc", None, None, None,
        ])
