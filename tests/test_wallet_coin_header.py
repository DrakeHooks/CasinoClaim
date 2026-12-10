"""Reproduce the Zula DevTools coin switch and guard similar site layouts."""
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
from wallet_coin_header import COIN_HEADER_HOSTS


SITES = {
    "zula": "zulacasino.com", "yaycasino": "yaycasino.com", "sportzino": "sportzino.com",
    "americanluck": "americanluck.com", "luckparty": "luckparty.com", "winbonanza": "winbonanza.com",
    "fortunewheelz": "fortunewheelz.com",
}
CHROMIUM = os.environ.get("BALANCE_CHROMIUM") or shutil.which("chromium")


class CoinHeaderRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.sink, self.events = Mock(), Mock()
        wallet.configure_balance_gatherer(
            [{"id": site, "url": "https://" + host + "/lobby", "mode": "auto"} for site, host in SITES.items()],
            self.sink, self.events,
        )
        self.addCleanup(wallet.configure_balance_gatherer, [], None)

    def test_each_host_switches_validates_latest_amount_and_restores_gc(self):
        self.assertEqual(set(SITES.values()), COIN_HEADER_HOSTS)
        read_coin = wallet._read_coin_header
        with patch.object(wallet, "_read_coin_header",
                          side_effect=lambda *a, **k: read_coin(*a, **k, pause=lambda _: None)), \
             patch.object(wallet, "_read_yay_wallet", return_value={}):
            for site, host in SITES.items():
                with self.subTest(site=site):
                    self.sink.reset_mock()
                    mode, reads = "gc", 0
                    gc, sc = Mock(), Mock()
                    def select(value):
                        nonlocal mode
                        mode = value
                    gc.click.side_effect = lambda: select("gc")
                    sc.click.side_effect = lambda: select("sc")
                    def execute(script, hostname, *args):
                        self.assertEqual(hostname, host)
                        if script != wallet._COIN_HEADER_SNAPSHOT:
                            return None
                        nonlocal reads
                        if mode == "sc":
                            reads += 1
                        return {"selected": mode, "gc": gc, "sc": sc,
                                "balance": (0 if reads <= 2 else 2.35) if mode == "sc" else None}
                    driver = Mock()
                    driver.execute_script.side_effect = execute
                    wallet.capture_balance(site, driver)
                    self.sink.assert_called_once_with(site, balance=2.35)
                    sc.click.assert_called_once()
                    gc.click.assert_called_once()
                    self.assertEqual(mode, "gc")

    def test_yay_keeps_separate_redeemable_only_if_it_matches_header_total(self):
        lobby = "https://yaycasino.com/lobby"
        driver = Mock()
        driver.execute_script.return_value = {"selected": "sc", "balance": 2.35}
        with patch.object(wallet, "_read_yay_wallet", return_value={"balance": 2.35, "redeemable": 0.5}):
            self.assertEqual(wallet._read_coin_header("yaycasino", driver, lobby, pause=lambda _: None),
                             ({"balance": 2.35, "redeemable": 0.5}, False))
        with patch.object(wallet, "_read_yay_wallet", return_value={"balance": 8, "redeemable": 1}):
            self.assertEqual(wallet._read_coin_header("yaycasino", driver, lobby, pause=lambda _: None),
                             ({"balance": 2.35}, False))

    def test_mode_not_selected_never_records_even_if_sc_number_is_in_markup(self):
        driver, sc = Mock(), Mock()
        driver.execute_script.return_value = {"selected": "gc", "balance": 2.35, "sc": sc}
        self.assertEqual(wallet._read_coin_header("zula", driver, "https://zulacasino.com/lobby", pause=lambda _: None),
                         ({}, False))
        sc.click.assert_called_once()


@unittest.skipUnless(CHROMIUM, "Chromium is required to render the actual switch markup")
class CoinHeaderDOMTests(unittest.TestCase):
    maxDiff = None

    def test_devtools_snapshot_confirmation_and_read_only_boundaries(self):
        fixture = r"""
const compile = js=>new Function('location','return function(){'+js+'};');
const view = document.querySelector('main');
const brand = '<button>INBOX</button><button>STORE</button>';
const amount = v=>'<div class="textDecimals"><div data-sentry-component="FitBalance" class="balance-fit">'+
    '<span class="balance-fit__inner" style="transform:scale(1)"><span>'+v+'</span></span></div></div>';
const img = code=>'<img alt="'+code+'" width="39" height="38">';
const arrow = code=>'<svg width="20" height="20" aria-hidden="true" class="switcher-arrow switcher-arrow--'+code+'"></svg>';
const choice = (code,v,mode) => '<div class="FCButtonItem '+(code==='GC'?'GCoins':'FCoins')+'">'+
    '<button id="'+code+'" type="button" class="FCButtonText btn btn-secondary">'+img(code)+
    '<span>'+code+'</span><div'+(mode===code?'':' hidden')+'>'+amount(v)+'</div></button></div>';
const row = (mode, sc='2.35')=>'<div class="FCButtonSection" style="display:flex">'+
    choice('GC','16,021,500',mode)+arrow(mode.toLowerCase())+choice('SC',sc,mode)+'</div>';
const wrap = snippet=>'<div class="headerAuth"><div class="navbar">'+snippet+brand+'</div></div>';
const execute = (source, host, current='/lobby', actual=host, script=SCAN)=>{
    view.innerHTML=source;
    return compile(script)({protocol:'https:', hostname:actual, port:'', pathname:current}).call({},host);
};
const simple = r=>r ? [r.selected,r.balance,r.gc?.id || null,r.sc?.id || null,!!r.conflicting] : null;
const hosts = ['zulacasino.com','yaycasino.com','sportzino.com','americanluck.com','luckparty.com','winbonanza.com'];
const cases = [
    ...hosts.map(host=>simple(execute(wrap(row('GC')),host))),
    ...hosts.map(host=>simple(execute(wrap(row('SC')),host))),
    simple(execute(wrap(row('SC','0.00')),'yaycasino.com')),
    simple(execute(wrap(row('SC','2 .35')),'luckparty.com')),
    simple(execute(wrap(row('SC').replaceAll('FCButtonItem','currency-chip').replaceAll('FCButtonSection','coin-mode')),'winbonanza.com')),
    simple(execute(wrap(row('GC').replace('alt="SC"','alt="GC"')),'zulacasino.com')),
    simple(execute(wrap(row('GC').replace(arrow('gc'),arrow('sc')+arrow('gc'))),'zulacasino.com')),
    simple(execute(wrap(row('SC')+row('SC','99.99')),'zulacasino.com')),
    simple(execute(wrap(row('SC'))+'<div role="dialog">Verify your identity</div>','zulacasino.com')),
    simple(execute(wrap(row('SC'))+'<div role="dialog">Payment method</div>','zulacasino.com')),
    simple(execute(wrap(row('SC')+'<button>Log in</button>'),'zulacasino.com')),
    simple(execute(wrap(row('SC')),'zulacasino.com','/lobby','fake.zulacasino.com')),
    simple(execute(wrap(row('SC')),'zulacasino.com','/play/card')),
    simple(execute(wrap('<div data-currency="FC">'+img('FC')+'<span>200.14</span></div><div>25,000 GC</div>'),'fortunewheelz.com')),
    simple(execute(wrap('<div>'+img('Fortune Coins')+'<span>200.14</span></div><div>25,000 GC</div>'),'fortunewheelz.com')),
    simple(execute(wrap('<div aria-label="Fortune Coins Balance"><span>200.14</span></div>'),'fortunewheelz.com')),
    simple(execute(wrap('<div data-testid="offer-card"><span>999 FC</span></div><div>25,000 GC</div>'),'fortunewheelz.com')),
    simple(execute(wrap('<div>200.14 FC</div>'),'zulacasino.com')),
    simple(execute(wrap('<div><button id="goldmode" aria-pressed="true">Tournament Mode</button>'+
        '<button id="fcmode" aria-pressed="false">Promotional Mode</button></div>'),'fortunewheelz.com')),
    simple(execute(wrap('<div class="wallet"><button type="button"><img alt="SC" width="39" height="38"><span>2.35</span></button></div>'),'yaycasino.com')),
    execute(wrap(row('GC'))+'<div role="dialog">Coin Store<div class="daily-bonus-box-wrap">Daily Bonus</div><button id="dismiss">Close</button></div>',
        'zulacasino.com','/lobby','zulacasino.com',CLOSE)?.id || null,
    execute(wrap(row('GC'))+'<div role="dialog">Coin Store<div class="daily-bonus-box-wrap">Daily Bonus</div>'+
        '<p>Verify your identity</p><button id="dismiss">Close</button></div>',
        'zulacasino.com','/lobby','zulacasino.com',CLOSE)?.id || null
];
document.getElementById('out').textContent=JSON.stringify(cases);
"""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "zula-devtools-wallet.html"
            declarations = ("const SCAN=" + json.dumps(wallet._COIN_HEADER_SNAPSHOT) + ";\n"
                            "const CLOSE=" + json.dumps(wallet._CLOSE_FAMILY_REWARDS) + ";\n")
            path.write_text('<!doctype html><meta charset=utf-8><main></main><pre id="out"></pre><script>'
                            + declarations + fixture + "</script>", encoding="utf-8")
            result = subprocess.run([CHROMIUM, "--headless", "--no-sandbox", "--disable-dev-shm-usage",
                                     "--dump-dom", path.as_uri()], check=True, capture_output=True, text=True, timeout=30)
        match = re.search(r'<pre id="out">(.*?)</pre>', result.stdout, re.S)
        self.assertTrue(match and match[1], result.stderr)
        self.assertEqual(json.loads(match[1]), [["gc", None, "GC", "SC", False]] * 6 +
                         [["sc", 2.35, "GC", "SC", False]] * 6 + [
                             ["sc", 0, "GC", "SC", False],
                             ["sc", 2.35, "GC", "SC", False],
                             ["sc", 2.35, "GC", "SC", False],
                             None, None, None, None, None, None, None, None,
                             ["sc", 200.14, None, None, False],
                             ["sc", 200.14, None, None, False],
                             ["sc", 200.14, None, None, False],
                             None, None,
                             ["gc", None, "goldmode", "fcmode", False],
                             ["sc", 2.35, None, None, False],
                             "dismiss", None,
                         ])
