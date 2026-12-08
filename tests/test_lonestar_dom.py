"""Rendered copies of Lone Star's daily dialog and first-party wallet; no account."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

import balance_gatherer
import lonestarAPI


CHROMIUM = os.environ.get("BALANCE_CHROMIUM") or shutil.which("chromium")
HOST = "lonestarcasino.com"


@unittest.skipUnless(CHROMIUM, "Chromium is required for rendered Lone Star fixtures")
class LoneStarDOMTests(unittest.TestCase):
    def test_daily_prize_authentication_promo_and_wallet_are_distinct(self):
        fixture = r"""
const host={protocol:'https:', hostname:'lonestarcasino.com', port:'', pathname:'/'};
const make = script => new Function('location','return function(){'+script+'};')(host);
const state = make(STATE);
const wallet = make(WALLET);
const target = document.querySelector('#fixture');
const header = '<header aria-hidden="true"><button data-test="top-bar-menu-button">Account</button>'+
    '<button style="display:inline-flex" aria-label="Buy Sweepstakes Coins">'+
    '<span style="display:inline-flex"><img alt="SC"><span>2.35</span></span></button></header>';
const guest = '<header><a href="#!login">Log in</a></header>';
const daily = '<section class="modal" id="daily">'+
    '<img alt="Daily Prize"><p>Come back tomorrow to multiply prizes!</p><p>Resets in: 1d 23:06:08</p>'+
    '<div>Today <span>0.4 SC</span></div><div>Tomorrow <span>0.4 SC</span></div>'+
    '<button id="collect">Collect</button></section>';
const collected = daily.replace('<button id="collect">Collect','<button disabled>Collected');
const custom = daily.replace('class="modal"','style="position:fixed;left:20px;top:100px;background:white"')
    .replace('<img alt="Daily Prize">','');
const promo = '<div id="promo" role="dialog"><h2>Special offer</h2><button id="buy">Buy $49.99</button>'+
    '<button id="close" aria-label="Close offer">×</button></div>';
let clicks = 0;
target.onclick = () => clicks++;
function check(markup, feature) {
    target.innerHTML = markup;
    if (feature==='wallet') return wallet(HOST)?.values ?? null;
    const s = state();
    return {auth:s.loggedIn, guarded:s.manual, claim:s.claim?.id??null,
        popup:s.popup?.element?.id??null, unavailable:s.unavailable};
}
const loading=custom.replace('<button id="collect">','<button id="collect" disabled>');
target.innerHTML=guest+loading;
const gray=state();
target.querySelector('#collect').disabled=false;
const green=state();
const stages=[
    [gray.dailyStage,gray.dailySession,gray.unavailable,gray.claim?.id??null],
    [green.dailyStage,green.dailySession,green.unavailable,green.claim?.id??null],
    ...[
        daily.replace('id="collect"','id="collect" aria-disabled="true"'),
        daily.replace('id="collect"','id="collect" style="pointer-events:none"'),
        daily.replace('id="collect"','id="collect" aria-busy="true"'),
        loading.replace('0.4 SC</span></div><div>Tomorrow','0.4 SC</span></div><div>Tomorrow Already claimed'),
        daily.replace('<button id="collect">Collect</button>','<p>Daily prize unavailable.</p>'),
    ].map(html=>{
        target.innerHTML=header+html;
        const s=state();
        return [s.dailyStage,s.dailySession,s.unavailable,s.claim?.id??null];
    })
];
const states=[
    check(header+daily),
    check(guest+daily),
    check(guest+custom),
    check(header+collected),
    check(header+daily+promo),
    check(header+daily+promo.replace('Special offer','Order summary')),
    check(header+daily+promo.replace('Special offer','Verify your location')),
    check(header+daily+promo.replace('Special offer','System message')),
    check(guest+'<article><h2>Daily Prize Preview</h2><button>Collect</button></article>'),
    check(header+collected, 'wallet'),
    check(header+collected+promo, 'wallet'),
    check(header.replace('alt="SC"','alt="GC"')+collected, 'wallet'),
    check(header.replace('aria-hidden="true"','')+'<div role="dialog">Payment method</div>', 'wallet'),
];
document.querySelector('pre').textContent=JSON.stringify({states,clicks,stages});
"""
        with tempfile.TemporaryDirectory() as folder:
            page = Path(folder) / "lone-star.html"
            page.write_text(
                '<!doctype html><meta charset=utf-8><style>'
                '.modal,[role=dialog]{position:fixed;left:45px;top:80px;width:430px;height:265px;'
                'background:#fff}#promo{left:60px;top:100px;z-index:4} img{display:inline-block;min-width:18px}'
                '</style><div id=fixture></div><pre id=result></pre><script>const STATE='
                + json.dumps(lonestarAPI._STATE_SCRIPT) + '; const WALLET='
                + json.dumps(balance_gatherer._REALPRIZE_BALANCES)
                + '; const HOST=' + json.dumps(HOST) + ';' + fixture + '</script>', encoding="utf-8")
            result = subprocess.run([CHROMIUM, "--headless", "--no-sandbox", "--dump-dom", page.as_uri()],
                                    check=True, capture_output=True, text=True, timeout=30)
        match = re.search(r'<pre id="result">(.*?)</pre>', result.stdout, re.S)
        self.assertTrue(match and match[1], result.stderr)
        data = json.loads(match[1])
        ready = {"auth": True, "guarded": False, "claim": "collect", "popup": None, "unavailable": False}
        none = {"auth": False, "guarded": False, "claim": None, "popup": None, "unavailable": False}
        self.assertEqual(data, {
            "states": [
                ready, ready, ready,
                {**none, "auth": True, "unavailable": True},
                {**none, "auth": True, "popup": "close"},
                {**none, "guarded": True},
                {**none, "guarded": True},
                {**none, "auth": True}, none,
                {"balance": 2.35}, None, {}, None,
            ],
            "clicks": 0,
            "stages": [
                ["pending", True, False, None],
                ["ready", True, False, "collect"],
                ["pending", True, False, None],
                ["pending", True, False, None],
                ["pending", True, False, None],
                ["pending", True, False, None],
                ["unavailable", False, True, None],
            ],
        })
