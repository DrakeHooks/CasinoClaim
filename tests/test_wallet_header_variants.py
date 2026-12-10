"""Read real-looking wallet layouts offline, without interacting with a site."""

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


class HeaderCheckpointTests(unittest.TestCase):
    def test_checkpoint_waits_for_tao_header_hydration(self):
        driver = Mock()
        driver.execute_script.side_effect = [
            {"state": "no-session"},
            {"state": "ready", "route": "a", "values": {"balance": 2.07},
             "provenance": {"balance": "tao-header"}},
            {"state": "ready", "route": "a", "values": {"balance": 2.07},
             "provenance": {"balance": "tao-header"}},
        ]
        self.assertEqual(wallet._read_passive_wallet(
            driver, "https://taofortune.com/lobby", checkpoint=True, pause=lambda _: None),
            ({"balance": 2.07}, set(), "tao-header"))

    def test_guarded_lobby_recovery_repeats_passive_read_and_does_not_click(self):
        driver = Mock()
        calls = []
        pages = iter([
            {"trusted": True, "ready": True, "path": "/rewards", "lobby": False, "values": {}},
            {"trusted": True, "ready": True, "path": "/rewards", "lobby": False, "values": {}},
            {"trusted": True, "ready": True, "path": "/rewards", "lobby": False, "values": {}},
            {"trusted": True, "ready": True, "path": "/lobby", "lobby": True, "layers": 1, "values": {}},
        ])

        def execute(script, host, *args):
            if script == wallet._PASSIVE_SNAPSHOT:
                return {"state": "ready", "route": "lobby", "values": {"balance": 17.25},
                        "provenance": {"balance": "yay-header"}}
            self.assertEqual(script, wallet._RECOVERY_SNAPSHOT)
            action = args[1]
            calls.append(action)
            return True if action == "visit" else next(pages)

        driver.execute_script.side_effect = execute
        with patch.object(wallet, "_emit_wallet_event") as event:
            self.assertEqual(wallet._recover_lobby_wallet("yaycasino", driver, "https://yaycasino.com/lobby", {},
                                                           pause=lambda _: None),
                             ({"balance": 17.25}, False))
        self.assertEqual(calls, ["read", "read", "read", "visit", "read"])
        event.assert_called_with("wallet_lobby_header", "yaycasino")


@unittest.skipUnless(CHROMIUM, "Chromium is needed for wallet browser fixtures")
class HeaderDOMTests(unittest.TestCase):
    def test_sibling_and_tao_headers_ignore_promotions_gc_and_foreign_pages(self):
        js = r"""
const root = document.querySelector('main');
let clicked = 0;
root.onclick = () => clicked++;
const coin = unit=>'<img style="display:inline-block;width:18px;height:18px" alt="'+unit+'">';
const reward = '<div role="dialog"><p>Daily bonus</p><button>Collect</button><p>Choose your wheel: 150 SC</p></div>';
const security = '<div role="dialog">Please verify your identity</div>';
const taoRow = (value,attrs='id="entries-container" class="prize entries"')=>'<div '+attrs+'>'+
    '<span><svg width="20" height="20"></svg></span><div class="shuffled" data-tid="show-balance-entries">'+
    '<section><span>'+value+'</span></section></div><span data-tid="open-balances-list">▼</span></div>';
const tao = inner=>'<div class="balance-switcher generated is-header">'+inner+'</div>';
const yay = '<header><button>Coin Store</button><div style="display:flex;gap:12px">'+
    '<span>'+coin('GC')+'</span><div role="button" style="cursor:pointer">'+coin('SC')+
    '<span>2 <span>.35</span></span></div></div></header>';
const pair = '<div data-sentry-component="HeaderAuth">'+
    '<div role="radiogroup" data-active-currency="GC"><div class="moved"><button aria-label="GC">'+
    '<span data-sentry-component="FitBalance">16,021,500</span></button></div>'+
    '<div class="obfuscated"><button aria-label="SC"><span hidden data-sentry-component="FitBalance" '+
    'data-sentry-source-file="HeaderAuth.tsx">2.35</span></button></div></div></div>';
const run = (host, markup, path='/lobby', expected=host) => {
    root.innerHTML = markup;
    const fn = new Function('location','return function(){'+JS+'};');
    const output=fn({hostname:host,protocol:'https:',port:'',pathname:path}).call({},expected);
    return [output.state,output.values || {},output.conflicts || [],output.provenance || {}];
};
const sisters = ['yaycasino.com','zulacasino.com','sportzino.com','americanluck.com','luckparty.com','winbonanza.com'];
const items = [
    ...sisters.map(host=>run(host,pair+reward)),
    run('yaycasino.com',yay+reward),
    run('yaycasino.com',yay+security),
    run('yaycasino.com',pair.replace('>2.35<','>0<')),
    run('taofortune.com',tao(taoRow('2.07'))+reward+'<aside>J*** won 276.36 SC</aside>'),
    run('taofortune.com',tao(taoRow('2.07','data-currency="SC"'))),
    run('taofortune.com',tao(taoRow('2500','id="gold-container" class="gold coins"'))),
    run('taofortune.com',tao(taoRow('2.07').replace('data-tid="open-balances-list"',''))),
    run('taofortune.com',tao(taoRow('2.07'))+security),
    run('taofortune.com',tao(taoRow('2.07')),'/checkout'),
    run('unrelated.example',tao(taoRow('2.07')),'/lobby','taofortune.com'),
    run('taofortune.com',tao(taoRow('2.07')+taoRow('3.07','data-currency="SC"'))),
    run('taofortune.com',tao(taoRow('2.07'))+'<header><button>Log in</button></header>'),
];
document.querySelector('pre').textContent=JSON.stringify({items, clicked});
"""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "variants.html"
            path.write_text("<!doctype html><meta charset=utf-8><main></main><pre></pre><script>"
                            + "const JS=" + json.dumps(wallet._PASSIVE_SNAPSHOT) + ";\n"
                            + js + "</script>", encoding="utf-8")
            result = subprocess.run([CHROMIUM, "--headless", "--no-sandbox", "--dump-dom", path.as_uri()],
                                    check=True, capture_output=True, text=True, timeout=35)
        match = re.search(r"<pre>(.*?)</pre>", result.stdout, re.S)
        self.assertTrue(match and match[1], result.stderr)
        actual = json.loads(match[1])
        self.assertEqual(actual["clicked"], 0)
        miss = ["no-session", {}, [], {}]
        protected = ["protected", {}, [], {}]
        tao = ["ready", {"balance": 2.07}, [], {"balance": "tao-header"}]
        self.assertEqual(actual["items"], [
            *([["ready", {"balance": 2.35}, [], {"balance": "preloaded"}]] * 6),
            ["ready", {"balance": 2.35}, [], {"balance": "yay-header"}],
            protected, ["ready", {}, [], {}], tao, tao, miss, miss, protected, protected, protected,
            ["ready", {}, ["balance"], {}], protected,
        ])
