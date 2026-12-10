"""LoneStar's authenticated display-only wallet, exercised without a live account."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

import balance_gatherer as wallets
import lonestarAPI as api


CHROMIUM = os.environ.get("BALANCE_CHROMIUM") or shutil.which("chromium")


class LoneStarWalletReadTests(unittest.TestCase):
    def read(self, rows, *, access=None, url=api.SITE_URL):
        driver = Mock(current_url=url)
        with patch.object(api, "_observe", side_effect=rows), patch.object(api, "_site_stop_status", return_value=access):
            return api.read_wallet(driver, pause=lambda _: None)

    def test_switch_once_then_wait_for_stable_sc(self):
        button = Mock()
        close = Mock()
        result = self.read([
            {"state": "receipt", "element": close},
            {"state": "receipt", "element": close},
            {"state": "switch", "element": button},
            {"state": "switch", "element": button},
            {"state": "ready", "balance": 0},
            {"state": "ready", "balance": .82},
            {"state": "ready", "balance": .82},
        ])
        self.assertEqual(result, ({"balance": .82}, "ready"))
        button.click.assert_called_once()
        close.click.assert_called_once()

    def test_protection_disallows_reads_and_discards_partial_values(self):
        self.assertEqual(self.read([], access=api.BLOCKED), ({}, "protected"))
        self.assertEqual(self.read([], url="https://other.example/"), ({}, "protected"))
        self.assertEqual(self.read([{"state": "ready", "balance": .82}, {"state": "protected"}]),
                         ({}, "protected"))
        self.assertEqual(self.read([{"state": "overlay"}]), ({}, "overlay"))


class LoneStarWalletFinishTests(unittest.IsolatedAsyncioTestCase):
    async def test_claim_report_precedes_wallet_even_if_generic_preflight_would_fail(self):
        driver = Mock(current_url=api.SITE_URL)

        def execute(script, *args):
            if script == api._STATE_SCRIPT and args == ("wallet",):
                return {"state": "ready", "balance": .82}
            return None

        driver.execute_script.side_effect = execute
        actions = []
        channel = Mock()
        channel.send = AsyncMock(side_effect=lambda status, **kwargs: actions.append(status))

        def record(site, **amounts):
            actions.append((site, amounts))

        with patch.object(wallets, "_sink", record), patch.object(wallets, "_sources", {"lonestar": api.SITE_URL}), \
                patch.object(wallets, "_prepare_post_claim_wallet", return_value=False) as generic, \
                patch.object(api, "_claim", new=AsyncMock(return_value=api.CLAIMED)):
            with wallets.shared_balance_run("lonestar", driver):
                await api.claim_lonestar_bonus(None, driver, channel)
        self.assertEqual(actions, [api.CLAIMED, ("lonestar", {"balance": .82})])
        generic.assert_not_called()


@unittest.skipUnless(CHROMIUM, "Chromium is required for the LoneStar wallet DOM fixture")
class LoneStarWalletDOMTests(unittest.TestCase):
    def test_wallet_header_sc_after_delayed_daily_claim(self):
        fixture = r"""
const siteLocation = {protocol:'https:',hostname:'lonestarcasino.com',port:'',pathname:'/',hash:''};
const inspect = new Function('location','return function(){'+STATE+'};')(siteLocation);
const fixture = document.querySelector('#fixture');
function header({mode='sc', inert=false, amount='0.82', second=false}={}) {
    const sc = mode==='sc';
    return '<header '+(inert?'aria-hidden="true"':'')+'><div class="currency-cluster">'+
        '<button class="readout" aria-label="Buy Sweepstakes Coins"><span class="slots">'+
        '<span class="row" aria-hidden="'+sc+'"><span>gc</span><span>10,271,454.00</span></span>'+
        '<span class="row" aria-hidden="'+!sc+'"><span class="w-[var(--balance-reading-code)]">sc</span><span>'+amount+'</span></span>'+
        (second ? '<span class="row" aria-hidden="false"><span class="w-[var(--balance-reading-code)]">sc</span><span>1.00</span></span>' : '')+
        '</span><span aria-hidden="true">+</span></button>'+
        '<button id="toggle" type="button" role="switch" aria-checked="'+!sc+'" aria-label="Switch to '+(sc?'Gold Coins':'Sweepstakes Coins')+'">$</button>'+
        '</div></header>';
}
const reward='<div class="modal"><img alt="Daily Prize"><p>Today 0.40 SC; Tomorrow 0.40 SC</p>'+
    '<p>Come back tomorrow to multiply prizes</p><button id="collect" disabled>Collect</button></div>';
const receipt='<div class="modal"><p>Daily Prize successfully collected!</p></div>';
const closableReceipt=receipt.replace('</div>','<button id="close" aria-label="Close">×</button></div>');
const decoys='<main><p>SC 900.00</p><p>Jackpot 1,234 SC</p><article>100 SC</article></main>';
const output=[];
let claims=0, toggles=0;
function wallet() {
    const result=inspect('wallet');
    return [result?.state,result?.balance??null,result?.element?.id??null];
}
fixture.innerHTML=header({inert:true})+decoys+reward;
const pending=inspect().dailyStage;
const collect=fixture.querySelector('#collect');
collect.disabled=false;
collect.onclick=()=>{ ++claims; fixture.innerHTML=header({inert:true})+decoys+receipt; };
const ready=inspect();
ready.claim.click();
output.push([pending,ready.dailyStage,claims,inspect().receipts.length,wallet()]);
fixture.innerHTML=header({mode:'gc'})+decoys;
fixture.querySelector('#toggle').onclick=()=>{ ++toggles; fixture.innerHTML=header()+decoys; };
const switchRow=wallet();
inspect('wallet').element.click();
output.push([switchRow,toggles,wallet()]);
fixture.innerHTML=header({mode:'gc',inert:true})+closableReceipt;
output.push(wallet());
fixture.innerHTML=header({mode:'gc',inert:true})+reward;
output.push(wallet());
fixture.innerHTML=header({second:true})+decoys;
output.push(wallet());
fixture.innerHTML=header({amount:'0.00'})+decoys;
output.push(wallet());
fixture.innerHTML=header()+decoys+'<div role="dialog">Confirm your purchase</div>';
output.push(wallet());
fixture.innerHTML=header()+decoys+'<div role="dialog">Unrecognized area</div>';
output.push(wallet());
fixture.innerHTML=header()+decoys+'<input autocomplete="one-time-code">';
output.push(wallet());
fixture.innerHTML=header()+decoys+'<button>Log in</button>';
output.push(wallet());
fixture.innerHTML=header()+decoys;
siteLocation.hash='#!checkout';
output.push(wallet());
fixture.innerHTML=decoys;
siteLocation.hash='';
output.push(wallet());
document.querySelector('#result').textContent=JSON.stringify(output);
"""
        with tempfile.TemporaryDirectory() as folder:
            page = Path(folder) / "wallet.html"
            page.write_text(
                '<!doctype html><meta charset=utf-8><style>'
                'header{display:flex;align-items:center;height:60px}.currency-cluster{display:inline-flex;align-items:center}'
                '.readout,.row{display:inline-flex;gap:6px}.slots{display:grid}.row{grid-area:1 / 1}'
                '.row[aria-hidden=true]{opacity:0}.modal,[role=dialog]{position:fixed;left:40px;top:90px;'
                'width:400px;height:200px;background:white}img{min-width:18px}</style>'
                '<div id=fixture></div><pre id=result></pre><script>const STATE='
                + json.dumps(api._STATE_SCRIPT) + ';' + fixture + '</script>', encoding="utf-8")
            result = subprocess.run([CHROMIUM, "--headless", "--no-sandbox", "--dump-dom", page.as_uri()],
                                    check=True, capture_output=True, text=True, timeout=30)
        match = re.search(r'<pre id="result">(.*?)</pre>', result.stdout, re.S)
        self.assertTrue(match and match[1], result.stderr)
        self.assertEqual(json.loads(match[1]), [
            ["pending", "ready", 1, 1, ["ready", .82, None]],
            [["switch", None, "toggle"], 1, ["ready", .82, None]],
            ["receipt", None, "close"],
            ["fallback", None, None],
            ["conflict", None, None],
            ["ready", 0, None],
            ["protected", None, None],
            ["overlay", None, None],
            ["protected", None, None],
            ["protected", None, None],
            ["protected", None, None],
            ["fallback", None, None],
        ])
