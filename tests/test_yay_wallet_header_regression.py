"""Offline reproduction of Yay's nested SC header and canonical root path."""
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


CHROMIUM = os.getenv("BALANCE_CHROMIUM") or shutil.which("chromium")
LOBBY = "https://www.yaycasino.com/lobby"


@unittest.skipUnless(CHROMIUM, "Chromium is required for Yay's rendered wallet fixture")
class YayWalletHeaderTests(unittest.TestCase):
    def test_authenticated_header_works_without_profile_control_or_fixed_xpath(self):
        script = r"""
const view=document.getElementById('view');
const icon = code=>'<img width="18" height="18" alt="'+code+'" src="data:image/svg+xml,%3Csvg%20xmlns=%22http://www.w3.org/2000/svg%22/%3E">';
const markup = (mode='SC', variant=false, amount='1.19')=>{
    const label=code=>variant?' aria-pressed="'+(code===mode)+'"':'';
    const item=code=>variant?'moved-wrapper':('FCButtonItem '+(code==='SC'?'FCoins':'GCoins')+' '+(code===mode?'active':'inactive'));
    return '<main><div class="header-auth"><nav><div><div '+(variant?'role="tablist"':'class="FCButtonSection"')+' style="display:inline-flex">'+
        ['GC','SC'].map(code=>'<div class="'+item(code)+'"><button type="button" id="'+code+'"'+label(code)+'>'+icon(code)+
            '<div '+(variant?'':'class="textDecimals"')+(code!==mode?' hidden':'')+'><span>'+ (code==='SC'?amount:'17,499')+
            '</span></div></button></div>').join('')+'</div></div></nav><div><button>Coin Store</button></div></div>'+
        '<article>'+icon('SC')+'240.00</article><section>Jackpot SC 37,916.34</section></main>';
};
const call=(js, path, ...args)=>new Function('location','return function(){'+js+'};')
    ({hostname:'www.yaycasino.com',protocol:'https:',port:'',pathname:path}).call({},'yaycasino.com',...args);
const results=[];
view.innerHTML=markup();
results.push(call(PASSIVE,'/'));
results.push(call(PREFLIGHT,'/','/lobby','read',false));
view.innerHTML=markup('SC',true,'2.31');
results.push(call(PASSIVE,'/lobby'));
view.innerHTML=markup('GC',true);
const toggle=call(COIN,'/');
results.push({mode:toggle?.selected, id:toggle?.sc?.id, balance:toggle?.balance});
view.innerHTML=markup('SC',true);
view.innerHTML += '<div role="dialog"><h2>Identity verification required</h2></div>';
results.push(call(PASSIVE,'/'));
results.push(call(COIN,'/'));
view.innerHTML=markup('SC',true)+'<input type="password">';
results.push(call(PASSIVE,'/'));
// On some widths the inactive branch is removed from layout entirely.
view.innerHTML=markup();
view.querySelector('.GCoins').hidden=true;
view.querySelector('.GCoins').innerHTML='<span>8,212,475</span>';
results.push(call(PASSIVE,'/'));
results.push(call(PREFLIGHT,'/','/lobby','read',false));
// The rewards portal can remain mounted after its Daily Bonus card disappears.
view.innerHTML='<div role="dialog" data-sentry-component="CoinStoreDialog"><h2>Coin Store</h2><button>Buy coins</button></div>';
results.push(call(PREFLIGHT,'/','/lobby','read',true));
results.push(call(PREFLIGHT,'/','/lobby','read',false));
view.querySelector('[role="dialog"]').innerHTML += '<p>Checkout</p>';
results.push(call(PREFLIGHT,'/','/lobby','read',true));
view.innerHTML += '<input autocomplete="cc-number">';
results.push(call(PREFLIGHT,'/','/lobby','read',true));
document.getElementById('result').textContent=JSON.stringify(results);
"""
        loader = {
            "PASSIVE": wallet._PASSIVE_SNAPSHOT,
            "PREFLIGHT": wallet._POST_CLAIM_VIEW,
            "COIN": wallet._YAY_COIN_HEADER_SNAPSHOT,
        }
        with tempfile.TemporaryDirectory() as folder:
            page = Path(folder, "yay-wallet.html")
            page.write_text(
                '<!doctype html><meta charset="utf-8"><div id="view"></div><pre id="result"></pre><script>'
                + "\n".join(f"const {name}={json.dumps(data)};" for name,data in loader.items())
                + script + "</script>", encoding="utf-8")
            result = subprocess.run(
                [CHROMIUM, "--headless", "--no-sandbox", "--disable-background-networking",
                 f"--user-data-dir={folder}/profile", "--dump-dom", page.as_uri()],
                capture_output=True, text=True, check=True, timeout=45)
        raw = re.search(r'<pre id="result">(.*?)</pre>', result.stdout, re.S)
        self.assertTrue(raw and raw.group(1), result.stderr)
        (passive, preflight, relocated, toggle, guarded, refused, signed_out, compact,
         compact_preflight, store, signed_out_store, checkout_warning, payment) = json.loads(raw.group(1))
        self.assertEqual(passive["values"], {"balance": 1.19})
        self.assertEqual(passive["provenance"], {"balance": "yay-header"})
        self.assertTrue(preflight["account"])
        self.assertTrue(preflight["lobby"])
        self.assertFalse(preflight["move"])
        self.assertEqual(relocated["values"], {"balance": 2.31})
        self.assertEqual(toggle, {"mode": "gc", "id": "SC", "balance": None})
        self.assertEqual(guarded, {"state": "protected"})
        self.assertIsNone(refused)
        self.assertEqual(signed_out, {"state": "protected"})
        self.assertEqual(compact["values"], {"balance": 1.19})
        self.assertEqual(compact["provenance"], {"balance": "yay-header"})
        self.assertTrue(compact_preflight["account"])
        self.assertTrue(store["move"])
        self.assertFalse(signed_out_store["move"])
        self.assertIsNone(checkout_warning)
        self.assertIsNone(payment)


class YayPostClaimRuntimeTests(unittest.TestCase):
    def test_dashboard_persists_stable_lobby_after_claim_navigation(self):
        sink, events, driver = Mock(), Mock(), Mock()
        wallet.configure_balance_gatherer([{"id": "yaycasino", "url": LOBBY, "mode": "auto"}], sink, events)
        self.addCleanup(wallet.configure_balance_gatherer, [], None)
        checkpoint = wallet._RunCheckpoint("yaycasino", driver, shared=True, post_claim=True)
        moved = False

        def execute(script, expected, *args):
            self.assertEqual(expected, "yaycasino.com")
            nonlocal moved
            if script == wallet._POST_CLAIM_VIEW:
                if args[1] == "return":
                    moved = True
                    return True
                if not moved:
                    return {"move": True, "lobby": True, "ready": True, "rewards": True, "documentEpoch": 1}
                return {"move": False, "lobby": True, "ready": True, "rewards": False, "documentEpoch": 2}
            if script == wallet._PASSIVE_SNAPSHOT and moved:
                return {"state": "ready", "route": "root", "values": {"balance": 1.19},
                        "provenance": {"balance": "yay-header"}}

        driver.execute_script.side_effect = execute
        original_prep, original_read = wallet._prepare_post_claim_wallet, wallet._read_passive_wallet
        with patch.object(wallet, "_prepare_post_claim_wallet", side_effect=lambda *a: original_prep(*a, pause=lambda _: None)), \
             patch.object(wallet, "_read_passive_wallet", side_effect=lambda *a: original_read(*a, pause=lambda _: None)):
            wallet.capture_balance("yaycasino", driver, checkpoint=checkpoint)
        self.assertTrue(moved)
        events.assert_any_call("wallet_post_claim_lobby", "yaycasino")
        events.assert_any_call("wallet_yay_header", "yaycasino")
        sink.assert_called_once_with("yaycasino", balance=1.19)
