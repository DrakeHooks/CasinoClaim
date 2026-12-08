"""Sportzino lobby, delayed Coin Store, and one-shot claim boundaries."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

import sportzinoAPI as api
from sportzino_rewards import REWARDS_DOM

CHROMIUM = os.environ.get("BALANCE_CHROMIUM") or shutil.which("chromium")


class RewardsFlowTests(unittest.TestCase):
    def test_one_store_click_waits_for_slow_modal_without_reload(self):
        sb = Mock()
        stages = ["lobby", "loading", "overlay", "overlay", "loading", "rewards"]
        with patch.object(api, "_rewards_stage", side_effect=stages), \
             patch.object(api, "_click_rewards_control", return_value=True) as click:
            self.assertTrue(api._open_rewards(sb))
        click.assert_called_once_with(sb, "store")
        sb.open.assert_not_called()

    def test_dismisses_known_promo_then_uses_header_not_inbox(self):
        sb = Mock()
        with patch.object(api, "_rewards_stage", side_effect=["promo", "inbox", "lobby", "rewards"]), \
             patch.object(api, "_click_rewards_control", return_value=True) as click:
            self.assertTrue(api._open_rewards(sb))
        self.assertEqual([c.args[1] for c in click.call_args_list], ["dismiss", "dismiss", "store"])

    def test_protected_state_never_clicks_or_reloads(self):
        sb = Mock()
        with patch.object(api, "_rewards_stage", return_value="protected"), \
             patch.object(api, "_click_rewards_control") as click:
            self.assertFalse(api._open_rewards(sb))
        click.assert_not_called()
        sb.open.assert_not_called()

    def test_late_offer_is_cleared_before_scanning_the_daily_card(self):
        sb = Mock()
        with patch.object(api, "_rewards_stage", side_effect=["promo", "overlay", "rewards", "rewards"]), \
             patch.object(api, "_click_rewards_control", return_value=True) as click, \
             patch.object(api, "_daily_claim_observation", side_effect=[{}, {"enabledCollectCount": 1}]) as scan:
            api._wait_for_daily_surface(sb)
        click.assert_called_once_with(sb, "dismiss")
        self.assertEqual(scan.call_count, 2)
        sb.open.assert_not_called()

    def test_late_gate_stops_the_daily_scan(self):
        sb = Mock()
        with patch.object(api, "_rewards_stage", return_value="protected"), \
             patch.object(api, "_click_rewards_control") as click, \
             patch.object(api, "_daily_claim_observation") as scan:
            api._wait_for_daily_surface(sb)
        click.assert_not_called()
        scan.assert_not_called()

    def test_claim_attempt_is_native_and_not_retried(self):
        sb = Mock()
        candidate = {"id": "safe", "score": 900}
        sb.find_element.return_value.click.side_effect = RuntimeError("stale")
        with patch.object(api, "_select_daily_claim_candidate", return_value=candidate), \
             patch.object(api, "_rewards_dialog_open", return_value=True), \
             patch.object(api, "_visible_checkout_detected", return_value=False):
            self.assertIsNone(api._click_daily_collect(sb))
        sb.find_element.return_value.click.assert_called_once()
        sb.js_click.assert_not_called()


@unittest.skipUnless(CHROMIUM, "Chromium is required for rendered Sportzino fixtures")
class RewardsDOMTests(unittest.TestCase):
    def test_screenshot_layout_store_is_not_mail_and_reward_view_is_not_checkout(self):
        js = r"""
let root=document.querySelector('main');
const header='<header><button id="inbox" aria-label="Inbox">✉</button> '+
    '<div class="header-auth-coin-store-button-hide-on-mobile"><button id="store">Coin Store</button></div> '+
    '<button>Add Friend</button><button aria-label="Menu">☰</button></header>';
const banner='<article>NEW PLAYERS GET 20 FREE SPINS! WELCOME BONUS <button>Join Now!</button></article>';
const offer='<div role="dialog"><h2>Limited time offer</h2><button>Play Now</button>'+
    '<button id="close" aria-label="Close offer">×</button></div>';
const inbox='<div class="inbox-panel" style="height:150px">Inbox<button id="close-mail" aria-label="Close inbox">×</button></div>';
const store='<div class="coin-store" role="dialog"><h2>Coin Store</h2><button>Purchase store packs</button>'+
    '<section data-testid="new-daily-bonus"><h3>Progressive Daily Bonus</h3><button>Collect</button></section></div>';
const stage=(html,act='observe',host='sportzino.com',path='/')=>{
    root.innerHTML=html;
    const fn=new Function('location','return function(){'+FORM+'};');
    const value=fn({hostname:host,protocol:'https:',port:'',pathname:path}).call({},act);
    return value?.id || value?.stage || null;
};
// Screenshot recreation: artwork contains the offer heading; the X is a
// sibling of a custom (non-ARIA) centered card, and the header remains visible.
const deal='<div style="position:fixed;inset:0;background:#0008;z-index:2">'+
    '<div style="position:absolute;top:125px;left:170px;width:350px;height:300px;background:#101040;color:white">'+
    '<img alt="We’ve got a great deal for you"><p>Hall of Fame</p>'+
    '<p>2,000,000 + FREE <img alt="SC"> 55</p><button id="buy">BUY $49.99</button></div>'+
    '<button id="deal-x" style="position:absolute;top:95px;left:490px">×</button></div>';
const noWords=deal.replace('<p>Hall of Fame</p>','');
const icon=deal.replace(/<button id="deal-x"(.*?)>×<\/button>/,
    '<div id="deal-x" class="offer-close-icon"$1><svg width="20" height="20"><path d="M 2 2 L 18 18 M 2 18 L 18 2" stroke="black"/></svg></div>');
const ambiguous=deal.replace('</button></div>', '</button>'+
    '<button aria-label="Close" style="position:absolute;top:95px;left:170px">×</button></div>');
const blocking=deal+'<div role="dialog" style="position:fixed;inset:0;z-index:4">Please verify that you are human</div>';
root.innerHTML=header+deal;
document.addEventListener('click', e=>{
    if(e.target.id==='deal-x') e.target.parentElement.remove();
    if(e.target.id==='store') root.innerHTML=header+store;
});
const evalActive=act=>new Function('location','return function(){'+FORM+'};')(
    {hostname:'sportzino.com',protocol:'https:',port:'',pathname:'/'}).call({},act);
evalActive('dismiss')?.click();
const afterDismiss=evalActive('observe').stage;
evalActive('store')?.click();
const afterStore=evalActive('observe').stage;
const cases=[
    afterDismiss,afterStore,
    stage(header+deal),stage(header+deal,'dismiss'),stage(header+deal,'store'),
    stage(header+store+deal),stage(header+store+deal,'dismiss'),
    stage(header+noWords,'dismiss'),stage(header+icon,'dismiss'),
    stage(header+ambiguous,'dismiss'),stage(header+blocking,'dismiss'),
    stage(header+deal.replace('Hall of Fame','Order summary'),'dismiss'),
    stage(header+'<article>Hall of Fame <button>BUY $49.99</button><button>Close</button></article>','dismiss'),
    stage(header+banner),stage(header+banner,'store'),
    stage(header+offer,'observe'),stage(header+offer,'dismiss'),stage(header+offer,'store'),
    stage(header+inbox,'dismiss'),stage(header+inbox,'store'),
    stage(header+store),stage(header+store,'store'),
    stage(header+'<div role="dialog">Order summary <input autocomplete="cc-number"></div>','store'),
    stage(header+'<div role="dialog">Please verify that you are human</div>','dismiss'),
    stage(header+'<div role="dialog">Just an unrecognized dialog <button>Close</button></div>','dismiss'),
    stage(header,'store','offsite.example'),stage(header,'store','sportzino.com','/checkout'),
    stage(header.replace('>Coin Store<','>Purchase Coins<'),'store'),
];
document.querySelector('pre').textContent=JSON.stringify(cases);
"""
        with tempfile.TemporaryDirectory() as temp:
            fixture = Path(temp) / "sportzino-rewards.html"
            fixture.write_text("<!doctype html><meta charset=utf-8><main></main><pre></pre><script>"
                               + "const FORM=" + json.dumps(REWARDS_DOM) + ";\n" + js + "</script>", encoding="utf-8")
            proc = subprocess.run([CHROMIUM, "--headless", "--no-sandbox", "--dump-dom", fixture.as_uri()],
                                  check=True, capture_output=True, text=True, timeout=30)
        results = re.search(r"<pre>(.*?)</pre>", proc.stdout, re.S)
        self.assertTrue(results and results[1], proc.stderr)
        self.assertEqual(json.loads(results[1]), [
            "lobby", "rewards",
            "promo", "deal-x", None, "promo", "deal-x", "deal-x", "deal-x",
            None, "protected", None, None,
            "lobby", "store", "promo", "close", None, "close-mail", None,
            "rewards", None, "protected", "protected", None, "protected", "protected", None,
        ])
