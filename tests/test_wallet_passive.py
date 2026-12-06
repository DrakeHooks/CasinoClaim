"""Passive wallet extraction: local evidence, no controls or browsing."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

import balance_gatherer as wallet

CHROMIUM = os.environ.get("BALANCE_CHROMIUM") or shutil.which("chromium")
LOBBY = "https://zulacasino.com/lobby"


def snapshot(balance=None, *, path="/lobby", provenance="dom", extra=None):
    values = {} if balance is None else {"balance": balance}
    values.update(extra or {})
    return {"state": "ready", "route": path, "values": values,
            "conflicts": [], "provenance": {"balance": provenance}}


class PassiveWalletRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.sink, self.log = Mock(), Mock()
        wallet.configure_balance_gatherer(
            [{"id": "zula", "url": LOBBY, "mode": "auto"}], self.sink, self.log)
        self.addCleanup(wallet.configure_balance_gatherer, [], None)
        self.driver = Mock()
        passive = wallet._read_passive_wallet
        patcher = patch.object(wallet, "_read_passive_wallet",
                               side_effect=lambda *a, **k: passive(*a, **k, pause=lambda _: None))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_verified_preloaded_amount_never_uses_a_control_or_lobby(self):
        self.driver.execute_script.return_value = snapshot(2.35, provenance="preloaded")
        wallet.capture_balance("zula", self.driver, allow_display_switch=True)
        self.sink.assert_called_once_with("zula", balance=2.35)
        self.log.assert_called_with("wallet_passive_preloaded", "zula")
        self.assertEqual(self.driver.execute_script.call_count, 3)
        for call in self.driver.mock_calls:
            self.assertEqual(call.args, (wallet._PASSIVE_SNAPSHOT, "zulacasino.com"))

    def test_verified_total_without_redeemable_does_not_open_wallet(self):
        self.driver.execute_script.return_value = snapshot(0)
        wallet.capture_balance("zula", self.driver, allow_display_switch=True)
        self.sink.assert_called_once_with("zula", balance=0)
        self.log.assert_called_with("wallet_passive", "zula")
        self.driver.get.assert_not_called()
        self.assertTrue(all(c.args[0] == wallet._PASSIVE_SNAPSHOT for c in self.driver.mock_calls))

    def test_protected_destination_does_not_reuse_prior_data_or_go_interactive(self):
        self.driver.execute_script.side_effect = [snapshot(8), {"state": "protected"}]
        checkpoint = wallet._RunCheckpoint("zula", self.driver, {"balance": 2}, wallet.time.monotonic())
        wallet.capture_balance("zula", self.driver, allow_display_switch=True, checkpoint=checkpoint)
        self.sink.assert_not_called()
        self.log.assert_called_with("wallet_protected", "zula")
        self.assertEqual(self.driver.execute_script.call_count, 2)

    def test_different_paths_do_not_confirm_the_same_value(self):
        self.driver.execute_script.side_effect = [snapshot(8, path="/lobby" if i%2 else "/account")
                                                  for i in range(8)]
        self.assertEqual(wallet._read_passive_wallet(self.driver, LOBBY), ({}, {"balance"}, "unavailable"))

    def test_waits_for_delayed_wallet_render_before_interacting(self):
        self.driver.execute_script.side_effect = [
            {"state":"no-session"}, snapshot(), snapshot(), snapshot(15), snapshot(15),
        ]
        wallet.capture_balance("zula", self.driver, allow_display_switch=True)
        self.sink.assert_called_once_with("zula", balance=15)
        self.assertTrue(all(c.args[0] == wallet._PASSIVE_SNAPSHOT for c in self.driver.mock_calls))

    def test_no_stable_passive_total_uses_the_existing_guarded_fallback(self):
        seen = []
        def receive(script, host, *args):
            seen.append(script)
            if script == wallet._PASSIVE_SNAPSHOT:
                return snapshot()
            if script == wallet._COIN_HEADER_SNAPSHOT:
                return {"selected": "sc", "balance": 4}
            return None
        self.driver.execute_script.side_effect = receive
        initial = wallet._read_coin_header
        with patch.object(wallet, "_read_coin_header",
                          side_effect=lambda *a, **k: initial(*a, **k, pause=lambda _: None)):
            wallet.capture_balance("zula", self.driver, allow_display_switch=True)
        self.sink.assert_called_once_with("zula", balance=4)
        self.assertEqual(seen[0], wallet._PASSIVE_SNAPSHOT)


@unittest.skipUnless(CHROMIUM, "Chromium is required for passive DOM fixtures")
class PassiveWalletDOMTests(unittest.TestCase):
    maxDiff = None

    def test_accounts_markup_and_collapsed_header_values_without_actions(self):
        js = r"""
const fn = new Function('location','return function(){'+SCAN+'};');
const box=document.querySelector('main');
const intro='<header><button>My account</button></header>';
const wallet='<div class="abc123"><p id="label">Sweepstakes Coins Balance</p>'+
    '<div><div><output aria-labelledby="label">12.35</output></div></div></div>'+
    '<div><output data-wallet-field="redeemable-balance" data-currency="SC">5.00</output></div>';
const tree='<section role="region"><div><div><strong>SC Balance</strong></div></div><div><output>12.35</output></div></section>';
const offer='<aside class="promo"><p>SC Balance: 500.00</p><p>Daily Bonus: 20 SC</p></aside>';
const wrapped = el => '<header><div class="FCButtonSection">'+el+
    '</div><button>Inbox</button></header>';
const gc='<div class="FCButtonItem GCoins"><button type="button"><img alt="GC" width="20" height="18"><span>GC</span>'+
    '<span data-sentry-component="FitBalance">16,021,500</span></button></div>'+
    '<svg aria-hidden="true" width="12" height="12" class="switcher-arrow--gc"></svg>';
const sc = (value, mark='FitBalance', disabled='')=>'<div class="FCButtonItem FCoins"><button type="button" '+disabled+'>'+
    '<img alt="SC" width="20" height="18"><span>SC</span><div hidden><span data-sentry-component="'+mark+'">'+
    value+'</span></div></button></div>';
let actions=0;
box.addEventListener('click',()=>actions++);
function collect(markup, opts={}){
    box.innerHTML=markup;
    if(opts.shadow) box.querySelector('wallet-view').attachShadow({mode:'open'}).innerHTML=wallet;
    const host=opts.host || 'zulacasino.com';
    const result=fn({hostname:opts.actual || host, protocol:'https:',port:'',pathname:opts.path || '/lobby'}).call({},host);
    return [result.state,result.values || null,result.conflicts || [],result.provenance || {}];
}
const cases=[
    collect(intro+wallet),
    collect(intro+tree),
    collect(intro+offer+wallet),
    collect(intro+'<div>New member deal</div><p>SC Balance: 500.00</p>'),
    collect(intro+wallet+'<div aria-label="SC Balance">14.35</div>'),
    collect(intro+'<div aria-label="Gold Coins Balance">12.34</div><p>Daily bonus: 2 SC</p>'),
    collect(intro+'<div aria-label="SC Balance"><input value="33.33"></div>'),
    collect(intro+'<wallet-view></wallet-view>',{shadow:true}),
    collect(wrapped(gc+sc(2.35))),
    collect(wrapped(gc+sc(0))),
    collect(wrapped(gc+sc(2.35,'NotAWallet'))),
    collect(wrapped(gc+sc(2.35,'FitBalance','disabled'))),
    collect(wrapped(gc+sc(2.35))+'<h1>Sorry, you have been blocked</h1>'),
    collect(wrapped(gc+sc(2.35)),{actual:'not-zula.example'}),
    collect(wrapped(gc+sc(2.35))+'<div role="dialog"><p>Verify your identity</p></div>'),
    collect('<header><button>Log in</button></header>'+wallet),
    collect(wallet),
    collect(intro+'<div aria-label="Fortune Coins Balance">3.25</div>',{host:'fortunewheelz.com'}),
    collect(intro+'<div aria-label="Fortune Coins Balance">3.25</div>',{host:'fortunewins.com'}),
];
document.querySelector('pre').textContent=JSON.stringify({cases,actions});
"""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "passive-wallet.html"
            path.write_text('<!doctype html><meta charset=utf-8><main></main><pre></pre><script>'
                            + "const SCAN=" + json.dumps(wallet._PASSIVE_SNAPSHOT) + ";\n"
                            + js + "</script>", encoding="utf-8")
            run = subprocess.run([CHROMIUM, "--headless", "--no-sandbox", "--dump-dom", path.as_uri()],
                                 check=True, capture_output=True, text=True, timeout=35)
        match = re.search(r'<pre>(.*?)</pre>', run.stdout, re.S)
        self.assertTrue(match and match[1], run.stderr)
        report = json.loads(match[1])
        self.assertEqual(report["actions"], 0)
        blank = ["ready", {}, [], {}]
        protected = ["protected", None, [], {}]
        read = ["ready", {"balance": 12.35, "redeemable": 5}, [], {"balance": "dom", "redeemable": "dom"}]
        self.assertEqual(report["cases"], [
            read,
            ["ready", {"balance": 12.35}, [], {"balance": "dom"}],
            read,
            blank,
            ["ready", {"redeemable": 5}, ["balance"], {"redeemable": "dom"}],
            blank, blank,
            read,
            ["ready", {"balance": 2.35}, [], {"balance": "preloaded"}],
            blank, blank, blank,
            protected, protected, protected, protected,
            ["no-session", None, [], {}],
            ["ready", {"balance": 3.25}, [], {"balance": "dom"}],
            blank,
        ])
