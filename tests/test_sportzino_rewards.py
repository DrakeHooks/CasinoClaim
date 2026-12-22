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

    def test_only_known_interruption_allows_one_store_reopen_after_stable_lobby(self):
        sb = Mock()
        stages = (["lobby", "loading", "promo", "overlay"] + ["lobby"] * 6 +
                  ["overlay", "rewards"])
        with patch.object(api, "_rewards_stage", side_effect=stages), \
             patch.object(api, "_click_rewards_control", return_value=True) as click:
            self.assertTrue(api._open_rewards(sb))
        self.assertEqual([c.args[1] for c in click.call_args_list], ["store", "dismiss", "store"])
        sb.open.assert_not_called()
        with patch.object(api, "_rewards_stage", return_value="lobby"), \
             patch.object(api, "_click_rewards_control", return_value=True) as click:
            self.assertFalse(api._open_rewards(sb))
        click.assert_called_once_with(sb, "store")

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
             patch.object(api, "_daily_claim_observation", side_effect=[{}, {"dailyRootCount": 1, "enabledCollectCount": 1, "readyCollectCount": 1}]) as scan:
            api._wait_for_daily_surface(sb)
        click.assert_called_once_with(sb, "dismiss")
        self.assertEqual(scan.call_count, 2)
        sb.open.assert_not_called()

    def test_waits_for_daily_collect_to_enable_even_with_other_collect_visible(self):
        sb = Mock()
        disabled = {"dailyRootCount": 1, "enabledCollectCount": 0, "disabledCollectCount": 1}
        enabled = dict(disabled, enabledCollectCount=1, disabledCollectCount=0, readyCollectCount=1)
        with patch.object(api, "_rewards_stage", return_value="rewards"), \
             patch.object(api, "_daily_claim_observation", side_effect=[disabled] * 30 + [enabled]) as scan, \
             patch.object(api, "_click_rewards_control") as click:
            api._wait_for_daily_surface(sb)
        self.assertEqual(scan.call_count, 31)
        click.assert_not_called()

    def test_enabled_button_must_be_reachable_after_scroll_and_late_promo(self):
        sb = Mock()
        offscreen = {"dailyRootCount": 1, "enabledCollectCount": 1, "readyCollectCount": 0}
        ready = dict(offscreen, readyCollectCount=1)
        with patch.object(api, "_rewards_stage", side_effect=["rewards", "promo", "rewards"]), \
             patch.object(api, "_log_rewards_stage"), \
             patch.object(api, "_daily_claim_observation", side_effect=[offscreen, ready]) as observe, \
             patch.object(api, "_safe_js", return_value=True) as scroll, \
             patch.object(api, "_click_rewards_control", return_value=True) as click:
            api._wait_for_daily_surface(sb)
        scroll.assert_called_once_with(sb, REWARDS_DOM, "daily-focus", default=False)
        click.assert_called_once_with(sb, "dismiss")
        self.assertEqual(observe.call_count, 2)

    def test_pending_card_can_be_focused_before_collect_enables(self):
        sb = Mock()
        pending = {"dailyRootCount": 1, "enabledCollectCount": 0, "busy": True}
        ready = {"dailyRootCount": 1, "enabledCollectCount": 1, "readyCollectCount": 1}
        with patch.object(api, "_rewards_stage", return_value="rewards"), \
             patch.object(api, "_log_rewards_stage"), \
             patch.object(api, "_daily_claim_observation", side_effect=[pending, ready]), \
             patch.object(api, "_safe_js", return_value=True) as focus:
            api._wait_for_daily_surface(sb)
        focus.assert_called_once_with(sb, REWARDS_DOM, "daily-focus", default=False)

    def test_reacquires_after_a_repaint_only_before_dispatch(self):
        sb = Mock()
        target = Mock()
        with patch.object(api, "_safe_js", side_effect=[True, None, True, target]), \
             patch.object(api, "_rewards_dialog_open", return_value=True), \
             patch.object(api, "_rewards_stage", return_value="rewards"), \
             patch.object(api, "_visible_checkout_detected", return_value=False):
            self.assertTrue(api._click_daily_collect(sb))
        target.click.assert_called_once_with()
        sb.wait.assert_called_once()

    def test_temporarily_unavailable_is_not_proof_of_success(self):
        before = {"dailyRootCount": 1, "enabledCollectCount": 1, "successSignatures": set()}
        observation = {"dailyRootCount": 1, "dailyText": "Progressive Daily Bonus: Reward unavailable"}
        with patch.object(api, "_current_state", return_value={"status": "unavailable"}), \
             patch.object(api, "_daily_receipts", return_value=set()), \
             patch.object(api, "_daily_claim_observation", return_value=observation):
            self.assertEqual(api._wait_for_claim_result(Mock(), before, timeout=1.5)["status"], "unverified")

    def test_tomorrow_copy_does_not_cut_short_collect_hydration(self):
        sb = Mock()
        pending = {"dailyRootCount": 1, "dailyText": "Daily Bonus. Come back tomorrow!", "enabledCollectCount": 0}
        ready = dict(pending, enabledCollectCount=1, readyCollectCount=1)
        with patch.object(api, "_rewards_stage", return_value="rewards"), \
             patch.object(api, "_log_rewards_stage"), \
             patch.object(api, "_daily_claim_observation", side_effect=[pending] * 4 + [ready]) as observe:
            api._wait_for_daily_surface(sb)
        self.assertEqual(observe.call_count, 5)

    def test_late_gate_stops_the_daily_scan(self):
        sb = Mock()
        with patch.object(api, "_rewards_stage", return_value="protected"), \
             patch.object(api, "_click_rewards_control") as click, \
             patch.object(api, "_daily_claim_observation") as scan:
            api._wait_for_daily_surface(sb)
        click.assert_not_called()
        scan.assert_not_called()

    def test_social_popup_during_confirmation_can_never_report_claimed(self):
        sb = Mock()
        with patch.object(api, "_current_state", return_value={"status": "promo"}), \
             patch.object(api, "_click_rewards_control", return_value=True) as click, \
             patch.object(api, "_daily_receipts") as scan:
            result = api._wait_for_claim_result(sb, {}, timeout=0.5)
        click.assert_called_once_with(sb, "dismiss")
        self.assertEqual(result["status"], "unverified")
        scan.assert_not_called()

    def test_disabled_collect_is_not_enough_without_daily_lock(self):
        observed = {"dailyRootCount": 1, "disabledCollectCount": 1,
                    "dailyText": "Progressive Daily Bonus Collect"}
        self.assertFalse(api._daily_unavailable(observed))
        self.assertFalse(api._daily_unavailable(dict(observed, busy=True, dailyText="Already claimed")))
        self.assertTrue(api._daily_unavailable(dict(observed, dailyText="Next reward in 17:42:55")))
        with patch.object(api, "_current_state", return_value={"status": "rewards"}), \
             patch.object(api, "_daily_receipts", return_value=set()), \
             patch.object(api, "_daily_claim_observation", return_value=observed):
            result = api._wait_for_claim_result(Mock(), {"dailyRootCount": 1, "enabledCollectCount": 1}, timeout=1.5)
        self.assertEqual(result["status"], "unverified")

    def test_explicit_daily_card_transition_confirms_one_shot_claim(self):
        with patch.object(api, "_current_state", return_value={"status": "unavailable"}), \
             patch.object(api, "_daily_receipts", return_value={"pre-existing receipt"}), \
             patch.object(api, "_daily_claim_observation", return_value={
                 "dailyRootCount": 1, "enabledCollectCount": 0,
                 "dailyText": "Progressive Daily Bonus Today's bonus is claimed",
             }):
            outcome = api._wait_for_claim_result(Mock(), {
                "dailyRootCount": 1, "enabledCollectCount": 1, "successSignatures": {"pre-existing receipt"},
            }, timeout=1.5)
        self.assertEqual(outcome["status"], "success")

    def test_claim_attempt_is_native_and_not_retried(self):
        sb = Mock()
        target = Mock()
        target.click.side_effect = RuntimeError("stale")
        with patch.object(api, "_safe_js", side_effect=[True, target]) as scan, \
             patch.object(api, "_rewards_dialog_open", return_value=True), \
             patch.object(api, "_visible_checkout_detected", return_value=False):
            self.assertFalse(api._click_daily_collect(sb))
        self.assertEqual([c.args[2] for c in scan.call_args_list], ["daily-focus", "daily-target"])
        target.click.assert_called_once()
        sb.find_element.assert_not_called()
        sb.js_click.assert_not_called()


@unittest.skipUnless(CHROMIUM, "Chromium is required for rendered Sportzino fixtures")
class RewardsDOMTests(unittest.TestCase):
    def test_offscreen_pending_daily_card_mounts_without_touching_facebook(self):
        js = r"""
const fixture=document.querySelector('main');
fixture.innerHTML='<section class="coin-store" role="dialog"><h2>Coin Store</h2><div id="scroll" style="height:220px;overflow:auto">'+
    '<div class="coin-store-free-rewards-card"><h3>Social Rewards</h3><button id="facebook">Collect</button>'+
    '<svg><use href="#facebook-reward"></use></svg></div>'+
    '<div style="height:1700px"></div>'+
    '<article id="card" class="daily-bonus" aria-busy="true"><h3>Progressive Daily Bonus</h3>'+
    '<button id="daily" disabled aria-label="Claim your Daily Bonus now">Collect</button></article></div></section>';
const scan=new Function('location','return function(){'+FORM+'};')(
    {hostname:'sportzino.com',protocol:'https:',port:'',pathname:'/'});
const before=scan('daily');
const noPrematureClick=scan('daily-target')===null;
const focused=scan('daily-focus');
const scroll=document.querySelector('#scroll').scrollTop;
if(scroll>0){
    document.querySelector('#daily').disabled=false;
    document.querySelector('#card').removeAttribute('aria-busy');
}
const locked=document.createElement('div');
locked.style='position:fixed;inset:0;z-index:10';
document.body.append(locked);
const noCoveredClick=scan('daily-target')?.id ?? null;
locked.remove();
const trueTarget=scan('daily-target')?.id ?? null;
document.querySelector('pre').textContent=JSON.stringify([
    before.dailyRootCount,before.enabledCollectCount,noPrematureClick,focused,scroll>0,noCoveredClick,trueTarget
]);
"""
        with tempfile.TemporaryDirectory() as temp:
            fixture = Path(temp, "delayed-sportzino.html")
            fixture.write_text("<!doctype html><meta charset=utf-8><main></main><pre></pre><script>"
                               + "const FORM=" + json.dumps(REWARDS_DOM) + ";\n" + js + "</script>", encoding="utf-8")
            proc = subprocess.run([CHROMIUM, "--headless", "--no-sandbox", "--dump-dom", fixture.as_uri()],
                                  check=True, capture_output=True, text=True, timeout=30)
        results = re.search(r"<pre>(.*?)</pre>", proc.stdout, re.S)
        self.assertTrue(results and results[1], proc.stderr)
        self.assertEqual(json.loads(results[1]), [1, 0, True, True, True, None, "daily"])

    def test_frenzy_artwork_portal_then_facebook_then_real_daily(self):
        js = r"""
const root=document.querySelector('main');
root.innerHTML='<header><button id="store">Coin Store</button></header>';
const fixed='position:fixed;inset:0;background:#0008;z-index:10';
const card='position:absolute;left:180px;top:110px;width:270px;height:320px';
const corner='position:absolute;left:435px;top:80px;width:30px;height:30px';
const art='data:image/svg+xml,'+encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="270" height="285"><rect width="270" height="285" fill="navy"/></svg>');
const image='<img style="width:270px;height:285px" alt="" src="'+art+'">';
const button='<button id="play" type="button">Play Now ▶</button>';
const icon='<svg width="18" height="18"><line x1="4" y1="4" x2="14" y2="14"/><line x1="14" y1="4" x2="4" y2="14"/></svg>';
const close='<button id="frenzy-x" type="button" style="'+corner+'">'+icon+'</button>';
const popup=(contents=image+button,x=close,extra='')=>'<div id="frenzy" style="'+fixed+'"><div style="'+card+'">'+contents+'</div>'+x+extra+'</div>';
const store='<div class="coin-store" role="dialog"><h2>Claim Free Rewards</h2>'+
    '<article><h3>Facebook Friendly</h3><button id="false-daily">Collect</button></article>'+
    '<article><h3>Progressive Daily Bonus</h3><button id="daily" disabled>Collect</button></article></div>';
root.insertAdjacentHTML('afterend',popup());
const scan=new Function('location','return function(){'+FORM+'};')(
    {hostname:'sportzino.com',protocol:'https:',port:'',pathname:'/'});
const inspect=()=>[scan('observe').stage,scan('observe').kind??null,scan('dismiss')?.id??null,
    scan('store')?.id??null,scan('daily-target')?.id??null];
const visited=[];
document.querySelector('#play').onclick=()=>visited.push('play');
document.querySelector('#frenzy-x').onclick=()=>{visited.push('frenzy-x');document.querySelector('#frenzy').remove();};
const first=inspect();
scan('dismiss')?.click();
document.querySelector('#store').onclick=()=>{visited.push('store');root.insertAdjacentHTML('beforeend',store);};
const lobby=inspect();
scan('store')?.click();
const facebook='<div id="social" role="dialog" style="'+fixed+'"><section style="'+card+'">'+
    '<h2>Want some extra coins?</h2><button id="connect">Connect Facebook</button></section>'+
    '<button id="social-x" aria-label="Close offer" style="'+corner+'">×</button></div>';
root.insertAdjacentHTML('afterend',facebook);
document.querySelector('#connect').onclick=()=>visited.push('facebook');
document.querySelector('#false-daily').onclick=()=>visited.push('false-daily');
document.querySelector('#daily').onclick=()=>visited.push('daily');
document.querySelector('#social-x').onclick=()=>{visited.push('social-x');document.querySelector('#social').remove();};
const social=inspect();
scan('dismiss')?.click();
const locked=inspect();
document.querySelector('#daily').disabled=false;
const ready=inspect();
scan('daily-target')?.click();
root.insertAdjacentHTML('afterend',popup(image+button,close,'<input type="password">'));
const protectedView=inspect();
document.querySelector('#frenzy').remove();
root.insertAdjacentHTML('afterend',popup(image+button,''));
const noClose=inspect();
document.querySelector('#frenzy').remove();
root.insertAdjacentHTML('afterend',popup(button,close));
const noArtwork=inspect();
document.querySelector('#frenzy').remove();
root.innerHTML='<article>'+image+button+close+'</article>';
const ordinaryTile=inspect();
document.querySelector('pre').textContent=JSON.stringify({first,lobby,social,locked,ready,protectedView,noClose,noArtwork,ordinaryTile,visited});
"""
        with tempfile.TemporaryDirectory() as temp:
            fixture = Path(temp, "sportzino-frenzy-portal.html")
            fixture.write_text("<!doctype html><meta charset=utf-8><main></main><pre></pre><script>const FORM="
                               + json.dumps(REWARDS_DOM) + ";\n" + js + "</script>", encoding="utf-8")
            result = subprocess.run([CHROMIUM, "--headless", "--no-sandbox", "--dump-dom", fixture.as_uri()],
                                    check=True, capture_output=True, text=True, timeout=30)
        payload = json.loads(re.search(r"<pre>(.*?)</pre>", result.stdout, re.S)[1])
        self.assertEqual(payload, {
            "first": ["promo", "artwork-offer", "frenzy-x", None, None],
            "lobby": ["lobby", None, None, "store", None],
            "social": ["promo", "social-connect", "social-x", None, None],
            "locked": ["rewards", None, None, None, None],
            "ready": ["rewards", None, None, None, "daily"],
            "protectedView": ["protected", None, None, None, None],
            "noClose": ["promo", "artwork-offer", None, None, None],
            "noArtwork": ["overlay", "unclassified-or-required", None, None, None],
            "ordinaryTile": ["loading", None, None, None, None],
            "visited": ["frenzy-x", "store", "social-x", "daily"],
        })

    def test_distinguishes_new_campaigns_from_consent_and_unknown_overlays(self):
        js = r"""
const root=document.querySelector('main');
const store='<section class="coin-store" role="dialog"><h2>Claim Free Rewards</h2>'+
    '<article><h3>Progressive Daily Bonus</h3><button id="daily">Collect</button></article></section>';
const backdrop=(body,z=10)=>'<div style="position:fixed;inset:0;z-index:'+z+';background:#0008">'+body+'</div>';
const card=(html)=>'<section style="position:absolute;left:180px;top:100px;width:300px;height:280px">'+html+'</section>';
const x=(id,left=448,top=78)=>'<button id="'+id+'" aria-label="Close" style="position:absolute;left:'+left+'px;top:'+top+'px;width:30px;height:30px">×</button>';
const banner=card('<h2>Weekend Offer</h2><button id="ad">See Offer</button>');
const arbitrary=card('<h2>We need your attention</h2><button>Continue</button>');
const receipt='<div role="status" id="toast" style="position:fixed;top:100px;left:190px">Daily Bonus successfully claimed</div>';
const scan=new Function('location','return function(){'+FORM+'};')(
    {hostname:'sportzino.com',protocol:'https:',port:'',pathname:'/'});
const inspect=(html)=>{
    root.innerHTML=store+html;
    return [scan('observe').stage,scan('dismiss')?.id??null,scan('daily-target')?.id??null,scan('receipts').length??0];
};
const result={
    textCampaign:inspect(backdrop(banner+x('campaign-x'))),
    terms:inspect(backdrop(card('<h2>Weekend Offer</h2><p>Accept the updated terms</p><button>I Agree</button><button>See Offer</button>')+x('terms-x'))),
    noticeBesideArtwork:inspect(backdrop(card('<h2>Weekend Offer</h2><button>See Offer</button><button aria-label="Close" style="position:absolute;right:0;top:0">×</button>')+'<p>Accept the updated terms</p>')),
    required:inspect(backdrop(card('<h2>Verify your age</h2><button>Play Now</button>')+x('gate-x'))),
    unknown:inspect(receipt+backdrop(arbitrary+x('unknown-x'))),
    tied:inspect(backdrop(banner+x('first-x',448,78)+x('second-x',181,78))),
    stacked:inspect(backdrop(banner+x('lower-x'))+backdrop(card('<h2>Flash Sale</h2><button>View Deal</button>')+x('upper-x'),20)),
    daily:inspect(''),
};
document.querySelector('pre').textContent=JSON.stringify(result);
"""
        with tempfile.TemporaryDirectory() as temp:
            fixture = Path(temp, "sportzino-unknown-overlays.html")
            fixture.write_text("<!doctype html><meta charset=utf-8><main></main><pre></pre><script>const FORM="
                               + json.dumps(REWARDS_DOM) + ";\n" + js + "</script>", encoding="utf-8")
            result = subprocess.run([CHROMIUM, "--headless", "--no-sandbox", "--dump-dom", fixture.as_uri()],
                                    check=True, capture_output=True, text=True, timeout=30)
        payload = json.loads(re.search(r"<pre>(.*?)</pre>", result.stdout, re.S)[1])
        self.assertEqual(payload, {
            "textCampaign": ["promo", "campaign-x", None, 0],
            "terms": ["overlay", None, None, 0],
            "noticeBesideArtwork": ["overlay", None, None, 0],
            "required": ["protected", None, None, 0],
            "unknown": ["overlay", None, None, 0],
            "tied": ["promo", None, None, 0],
            "stacked": ["promo", "upper-x", None, 0],
            "daily": ["rewards", None, "daily", 0],
        })

    def test_classifies_renamed_semantic_campaigns_and_preserves_sensitive_or_daily_surfaces(self):
        js = r"""
const root=document.querySelector('main');
const openStore='<header><button id="open">Coin Store</button></header>';
const store='<section class="coin-store" role="dialog"><h2>Claim Free Rewards</h2>'+
    '<article><h3>Progressive Daily Bonus</h3><button id="daily">Collect</button></article></section>';
const glass=(text)=>'<div style="position:fixed;inset:0;z-index:40;background:#171722b0">'+text+'</div>';
const card=(body,typ='')=>'<section '+typ+' style="position:absolute;left:155px;top:70px;width:320px;height:235px;background:white">'+body+'</section>';
const x=(id)=>'<button type="button" id="'+id+'" aria-label="Close" style="position:absolute;left:82%;top:0;width:36px;height:34px">×</button>';
const dismiss='<button type="button" id="later">Maybe later</button>';
const games='<h2>Game Spotlight</h2><p>Our next featured games are in the lobby today.</p><button id="promo">Explore</button>';
const sale='<h2>Anniversary Special</h2><p>This weekend only: get 25% extra.</p><button id="promo">View packages</button>';
const scan=new Function('location','return function(){'+FORM+'};')({hostname:'sportzino.com',protocol:'https:',port:'',pathname:'/lobby'});
const inspect=(html, base=openStore)=>{
  root.innerHTML=base+html;
  const result=scan('observe');
  return [result.stage,result.dismissal??null,scan('dismiss')?.id??null,scan('store')?.id??null,scan('daily-target')?.id??null];
};
const result={
  games:inspect(glass(card(games+dismiss))),
  sale:inspect(glass(card(sale+x('sale-x')))),
  form:inspect(glass(card(games+x('not-a-close')+'<form><input aria-label="Email"></form>'))),
  gating:inspect(glass(card(games+x('bad-close')+'<p>Consent required</p>'))),
  daily:inspect(glass(card(games+x('do-not-dismiss')+'<p>Your reward streak: Day 4 of 7</p><button>Collect</button>'))),
  mixed:inspect(glass(card(sale+x('also-bad'))+'<p>Verification required</p>')),
  mixedDialog:inspect(glass(card(sale+x('also-bad'), 'role="dialog"')+'<p>Verification required</p>')),
  tied:inspect(glass(card(sale+x('x-one')+x('x-two').replace('left:82%', 'left:0')))),
  unclassified:inspect(glass(card('<h2>Welcome back</h2><p>We need your attention.</p>'+x('unknown-x')))),
  clear:inspect(''),
  nested:inspect('',store.replace('</article></section>','</article>'+glass(card(sale+x('inner'), 'role="dialog"'))+'</section>')),
};
root.innerHTML=openStore+glass(card(games+dismiss));
const visited=[];
for (const id of ['later','open','daily']){
    const item=root.querySelector('#'+id);
    if(item) item.onclick=()=>visited.push(id);
}
root.querySelector('#later').onclick=()=>{visited.push('later');root.querySelector('#later').parentElement.parentElement.remove();};
root.querySelector('#open').onclick=()=>{visited.push('open');root.insertAdjacentHTML('beforeend',store);root.querySelector('#daily').onclick=()=>visited.push('daily');};
scan('dismiss')?.click();
scan('store')?.click();
scan('daily-target')?.click();
result.visited=visited;
document.querySelector('pre').textContent=JSON.stringify(result);
"""
        with tempfile.TemporaryDirectory() as temp:
            fixture=Path(temp, "sportzino-semantic-campaign.html")
            fixture.write_text("<!doctype html><meta charset=utf-8><main></main><pre></pre><script>const FORM="
                               + json.dumps(REWARDS_DOM) + ";\n" + js + "</script>", encoding="utf-8")
            output=subprocess.run([CHROMIUM, "--headless", "--no-sandbox", "--dump-dom", fixture.as_uri()],
                                  check=True, capture_output=True, text=True, timeout=30)
        data=json.loads(re.search(r"<pre>(.*?)</pre>", output.stdout, re.S)[1])
        self.assertEqual(data, {
            "games": ["promo", "unique-close", "later", None, None],
            "sale": ["promo", "unique-close", "sale-x", None, None],
            "form": ["overlay", None, None, None, None],
            "gating": ["overlay", None, None, None, None],
            "daily": ["overlay", None, None, None, None],
            "mixed": ["overlay", None, None, None, None],
            "mixedDialog": ["overlay", None, None, None, None],
            "tied": ["promo", "ambiguous-close", None, None, None],
            "unclassified": ["overlay", None, None, None, None],
            "clear": ["lobby", None, None, "open", None],
            "nested": ["promo", "unique-close", "inner", None, None],
            "visited": ["later", "open", "daily"],
        })

    def test_reachability_keeps_facebook_out_of_the_click_path(self):
        js = r"""
const main=document.querySelector('main');
main.innerHTML='<section role="dialog" class="coin-store"><h2>Claim Free Rewards</h2>'+
    '<article><h3>Facebook Friendly</h3><button id="social">COLLECT</button></article>'+
    '<div style="height:950px"></div><article id="card"><h3>Progressive Daily Bonus</h3>'+
    '<button id="daily">Collect Progressive Daily Bonus</button></article><div style="height:350px"></div></section>';
const scan=new Function('location','return function(){'+FORM+'};')(
    {hostname:'sportzino.com',protocol:'https:',port:'',pathname:'/'});
const probe=()=>[scan('daily').readyCollectCount ?? null,scan('daily-target')?.id ?? null];
const first=probe();
scan('daily-focus');
const scrolled=probe();
const card=document.querySelector('#card');
card.insertAdjacentHTML('beforeend','<span aria-busy="true">Loading</span>');
const busy=probe();
card.lastElementChild.remove();
const r=document.querySelector('#daily').getBoundingClientRect();
main.insertAdjacentHTML('beforeend','<div id="cover" style="position:fixed;z-index:5;left:'+r.left+'px;top:'+r.top+
    'px;width:'+r.width+'px;height:'+r.height+'px"></div>');
const blocked=probe();
document.querySelector('#cover').remove();
const clear=probe();
main.insertAdjacentHTML('beforeend','<div id="fb" role="dialog" style="position:fixed;z-index:5;inset:30px;width:350px;height:200px">'+
    '<button id="close" aria-label="Close offer" style="position:absolute;right:0;top:0">×</button>'+
    '<h2>Facebook Friendly</h2><button id="connect">Connect Facebook</button></div>');
const promo=[scan('observe').kind,scan('dismiss')?.id ?? null,scan('daily-target')?.id ?? null];
document.querySelector('pre').textContent=JSON.stringify([first,scrolled,busy,blocked,clear,promo]);
"""
        with tempfile.TemporaryDirectory() as temp:
            fixture = Path(temp, "sportzino-daily-pointer.html")
            fixture.write_text("<!doctype html><main></main><pre></pre><script>const FORM="
                               + json.dumps(REWARDS_DOM) + ";\n" + js + "</script>", encoding="utf-8")
            result = subprocess.run([CHROMIUM, "--headless", "--no-sandbox", "--dump-dom", fixture.as_uri()],
                                    check=True, capture_output=True, text=True, timeout=30)
        payload = json.loads(re.search(r"<pre>(.*?)</pre>", result.stdout, re.S)[1])
        self.assertEqual(payload, [[0, None], [1, "daily"], [0, None], [0, None], [1, "daily"],
                                   ["social-connect", "close", None]])

    def test_identical_collect_text_cannot_select_facebook_friendly(self):
        js = r"""
const f=document.querySelector('main');
const make=(id,title,asset='',attrs='')=>'<section class="coin-store-free-rewards-row-item" '+attrs+'>'+
  '<h3>'+title+'</h3>'+asset+'<p>20,000 GC + FREE 1.00 SC</p><button id="'+id+'">Collect</button></section>';
const daily=make('daily','Progressive Daily Bonus');
const facebook=make('facebook','Facebook Friendly','<img src="facebook-friendly.png" alt="">');
const deceptive=make('deceptive','Progressive Daily Bonus','', 'data-sentry-component="FacebookFriendly"');
const scan=new Function('location','return function(){'+FORM+'};')(
    {hostname:'sportzino.com',protocol:'https:',port:'',pathname:'/'});
const probe=(cards,overlay='')=>{
    f.innerHTML='<section class="coin-store" role="dialog"><h2>Claim Free Rewards</h2><div>'+cards+'</div></section>'+overlay;
    return [scan('daily').enabledCollectCount ?? null,scan('daily-target')?.id ?? null];
};
document.querySelector('pre').textContent=JSON.stringify([
    probe(daily.replace('id="daily"','id="daily" class="is-disabled"')+facebook),
    probe(daily+facebook),probe(facebook+daily),probe(facebook),probe(deceptive),
    probe(daily+deceptive),probe(daily+make('other','Progressive Daily Bonus')),
    probe(daily.replace('id="daily"','id="daily" disabled')+facebook),
    probe(daily+facebook,'<div role="dialog" style="position:fixed;inset:0">Verify that you are human</div>'),
    probe(daily+facebook,'<div style="position:fixed;inset:0;background:#001"></div>'),
]);
"""
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp, "sportzino-facebook.html")
            path.write_text("<!doctype html><main></main><pre></pre><script>const FORM="
                            + json.dumps(REWARDS_DOM) + ";\n" + js + "</script>")
            output = subprocess.run([CHROMIUM, "--headless", "--no-sandbox", "--dump-dom", path.as_uri()],
                                    check=True, capture_output=True, text=True, timeout=30)
        payload = json.loads(re.search(r"<pre>(.*?)</pre>", output.stdout, re.S)[1])
        self.assertEqual(payload, [[0,None], [1,"daily"], [1,"daily"], [0,None], [0,None], [1,"daily"],
                                   [2,None], [0,None], [None,None], [None,None]])

    def test_store_top_reaches_lazy_rewards_without_clicking_paid_controls(self):
        js = r"""
const root=document.querySelector('main');
root.innerHTML='<header><button>Coin Store</button></header><section class="coin-store" role="dialog">'+
    '<div role="tablist"><button role="tab" id="packs" aria-selected="true">Store Packages</button>'+
    '<button role="tab" id="free">Free Rewards</button></div>'+
    '<div id="pane" style="height:280px;width:540px;overflow-y:auto">'+
    '<h2>Special Offers</h2><h2>Store Packages</h2><button id="buy">BUY $14.99</button>'+
    '<div style="height:340px"></div></div></section>';
const scan=new Function('location','return function(){'+FORM+'};')(
    {hostname:'sportzino.com',protocol:'https:',port:'',pathname:'/'});
const stage=scan('observe').stage;
const tab=scan('daily-tab')?.id;
const area=document.querySelector('#pane');
const moved=scan('daily-scroll');
const scrolled=area.scrollTop>0;
if(scrolled){
    area.insertAdjacentHTML('beforeend','<section class="daily-bonus"><h3>Progressive Daily Bonus</h3><button>Collect</button></section>');
}
const mounted=scan('daily').enabledCollectCount;
root.innerHTML='<dialog open>Payment method <div role="tablist"><button role="tab">Free Rewards</button></div></dialog>';
const protectedState=scan('daily-scroll').stage;
document.querySelector('pre').textContent=JSON.stringify([stage,tab,moved,scrolled,mounted,protectedState]);
"""
        with tempfile.TemporaryDirectory() as temp:
            fixture = Path(temp, "sportzino-store-fold.html")
            fixture.write_text("<!doctype html><meta charset=utf-8><main></main><pre></pre><script>"
                               + "const FORM=" + json.dumps(REWARDS_DOM) + ";\n" + js + "</script>", encoding="utf-8")
            proc = subprocess.run([CHROMIUM, "--headless", "--no-sandbox", "--dump-dom", fixture.as_uri()],
                                  check=True, capture_output=True, text=True, timeout=30)
        results = re.search(r"<pre>(.*?)</pre>", proc.stdout, re.S)
        self.assertTrue(results and results[1], proc.stderr)
        self.assertEqual(json.loads(results[1]), ["rewards", "free", True, True, 1, "protected"])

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
    if(act==='daily') return value?.dailyText || null;
    if(act==='receipts') return Array.isArray(value) ? value : [];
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
const openDealFixture=e=>{
    if(e.target.id==='deal-x') e.target.parentElement.remove();
    if(e.target.id==='store') root.innerHTML=header+store;
};
document.addEventListener('click',openDealFixture);
const evalActive=act=>new Function('location','return function(){'+FORM+'};')(
    {hostname:'sportzino.com',protocol:'https:',port:'',pathname:'/'}).call({},act);
evalActive('dismiss')?.click();
const afterDismiss=evalActive('observe').stage;
evalActive('store')?.click();
const afterStore=evalActive('observe').stage;
document.removeEventListener('click',openDealFixture);
// Social promo art: exact screenshot CTA, both currencies, and corner X.
const social='<div style="position:fixed;inset:0;background:#0008;z-index:2">'+
    '<section style="position:absolute;top:145px;left:185px;width:430px;height:330px;background:#226;color:white">'+
    '<img alt="Facebook"><h2>Want some extra coins?</h2>'+
    '<p>Connect with account to get GC 20000 + SC 1.00 right away!</p>'+
    '<button id="link-fb">Connect Account Now</button></section>'+
    '<button id="social-x" style="position:absolute;top:126px;left:606px">×</button></div>';
const decoratedSocial=social
    .replace('<button id="link-fb">Connect Account Now</button>',
      '<div><img alt="Facebook"><div><button id="link-fb">Connect Account Now</button></div></div>')
    .replace('>×</button></div>',
      '><svg width="24" height="24"><path d="M 18 6 L 6 18 M 6 6 L 18 18" stroke="white"></path></svg></button></div>');
const receipt='<section role="dialog" style="position:fixed;top:160px;left:180px;z-index:4">'+
    "Congratulations! You have received free GC and SC! <button>Start Playing</button></section>";
const socialReceipt='<section role="status">Facebook connected: Daily Bonus successfully claimed</section>';
let storeClicks=0, socialClicks=0, dismissals=0;
root.innerHTML=header+social;
root.addEventListener('click',e=>{
    if(e.target.id==='link-fb') socialClicks++;
    if(e.target.id==='social-x') {
        dismissals++;
        e.target.parentElement.remove();
    }
    if(e.target.id==='store') {
        storeClicks++;
        root.innerHTML=header+store+social;
    }
});
evalActive('dismiss')?.click();
evalActive('store')?.click();
const reappeared=evalActive('observe').stage;
evalActive('dismiss')?.click();
const afterSocial=evalActive('observe').stage;
const cases=[
    stage(header+decoratedSocial,'dismiss'),stage(header+decoratedSocial,'store'),
    afterDismiss,afterStore,
    reappeared,afterSocial,[storeClicks,socialClicks,dismissals],
    stage(header+social),stage(header+social,'dismiss'),stage(header+social,'store'),stage(header+social,'receipts'),
    stage(header+store.replace('</section></div>', '</section>'+social+'</div>'),'dismiss'),
    stage(header+store+receipt,'receipts'),stage(header+store+socialReceipt,'receipts'),
    stage(header+store,'daily'),stage(header+'<div role="dialog"><h2>Daily Bonus</h2><button>Collect</button></div>','daily'),
    stage(header+social+'<div role="alert">Please verify that you are human</div>','dismiss'),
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
            "social-x", None, "lobby", "rewards",
            "promo", "rewards", [1, 0, 2],
            "promo", "social-x", None, [],
            "social-x",
            ["Congratulations! You have received free GC and SC! Start Playing"], [],
            "Progressive Daily Bonus Collect", None, "protected",
            "promo", "deal-x", None, "promo", "deal-x", "deal-x", "deal-x",
            None, "protected", None, None,
            "lobby", "store", "promo", "close", None, "close-mail", None,
            "rewards", None, "protected", "protected", None, "protected", "protected", None,
        ])

    def test_serial_daily_row_requires_its_own_collect_not_facebook_or_noise(self):
        self.assertEqual(self._render_cases(r"""
const main=document.querySelector('main');
const scan=new Function('location','return function(){'+FORM+'};')(
    {hostname:'sportzino.com',protocol:'https:',port:'',pathname:'/'});
const collect=(id,attrs='')=>'<button id="'+id+'" class="coin-store-collect-button" '+
    'data-sentry-component="CoinStoreCollectButton" data-sentry-source-file="CoinStoreCollectButton.tsx" '+attrs+'>COLLECT</button>';
const daily=(action, extra='', label='Progressive Daily Bonus')=>
    '<div class="coin-store-free-rewards-row-item"><div class="coin-store-free-rewards-card">'+
    '<div class="coin-store-free-rewards-three-row-layout-flex-grow-section"><span>'+label+'</span>50,000 GC</div>'+
    '<div class="coin-store-free-rewards-three-row-layout-bottom-section">'+
    '<div class="coin-store-serial-daily-bonus-button-row"><div class="coin-store-serial-daily-bonus-button-row-item">'+
    action+'</div><div class="coin-store-serial-daily-bonus-button-row-item"><button>SEE MORE</button></div></div>'+
    extra+'</div></div></div>';
// Shared Collect component; no Facebook text/asset in this transient state.
const social='<div class="coin-store-free-rewards-row-item"><div class="coin-store-free-rewards-card">'+
    '<span></span>'+collect('social')+'</div></div>';
function probe(cards) {
    main.innerHTML='<div role="dialog" class="coin-store" style="height:200px;overflow:auto">'+
        '<h2>Coin Store</h2><div style="height:1300px">Store Packages</div>'+
        '<div>CLAIM FREE REWARDS</div><div style="display:flex">'+cards+'</div></div>';
    const before=scan('daily-target')?.id ?? null;
    const focused=scan('daily-focus') === true;
    const observation=scan('daily');
    return [before,focused,scan('daily-target')?.id ?? null,observation.enabledCollectCount,observation.selection];
}
document.querySelector('pre').textContent=JSON.stringify([
    probe(daily(collect('daily'),collect('outside-row'))+social),
    probe(social+daily(collect('daily','disabled'))),
    probe(social+daily('',collect('outside-row'))),
    probe(social+daily(collect('daily')+collect('other','disabled'))),
    probe(social+daily(collect('daily'),'','')),
    probe(social+daily(collect('daily','aria-disabled="true"')))
]);
"""), [
            [None, True, "daily", 1, "serial-daily-row"],
            [None, True, None, 0, "serial-daily-row"],
            [None, True, None, 0, "serial-daily-row"],
            [None, True, None, 1, "serial-daily-row"],
            [None, False, None, 0, "serial-daily-row"],
            [None, True, None, 0, "serial-daily-row"],
        ])

    def test_art_only_account_connect_popup_can_close_without_using_the_cta(self):
        self.assertEqual(self._render_cases(r"""
const main=document.querySelector('main');
const scan=new Function('location','return function(){'+FORM+'};')(
    {hostname:'sportzino.com',protocol:'https:',port:'',pathname:'/'});
const launch='<header><button id="store">Coin Store</button></header>';
const offer='<div id="portal" style="position:fixed;inset:0;z-index:3;background:#0008">'+
    '<div style="position:absolute;top:90px;left:180px;width:400px;height:300px">'+
    '<img alt="" width="400" height="300" src="data:image/svg+xml,%3Csvg%20xmlns=%27http://www.w3.org/2000/svg%27/%3E">'+
    '<button id="connect" style="position:absolute;bottom:40px;left:100px">Connect Account Now</button></div>'+
    '<button id="close" aria-label="Close" style="position:absolute;left:565px;top:82px">×</button></div>';
main.innerHTML=launch+offer;
const first=[scan('observe').kind,scan('store')?.id ?? null,scan('daily-target')?.id ?? null,scan('dismiss')?.id ?? null];
let connect=0;
document.querySelector('#connect').onclick=()=>connect++;
document.querySelector('#close').onclick=()=>document.querySelector('#portal').remove();
scan('dismiss')?.click();
const after=[scan('observe').stage,scan('store')?.id ?? null,connect];
main.innerHTML=launch+offer.replace('Connect Account Now','Verify your identity');
const required=scan('dismiss')?.id ?? null;
main.innerHTML=launch+offer.replace(/<img[^>]+>/,'');
document.querySelector('pre').textContent=JSON.stringify([first,after,required,scan('dismiss')?.id ?? null]);
"""), [["social-connect", None, None, "close"], ["lobby", "store", 0], None, None])

    def test_daily_row_accepts_wrapper_and_button_class_drift_without_choosing_a_neighbor(self):
        self.assertEqual(self._render_cases(r"""
const main=document.querySelector('main');
const scan=new Function('location','return function(){'+FORM+'};')(
    {hostname:'sportzino.com',protocol:'https:',port:'',pathname:'/'});
const social='<article><h3>Facebook Friendly</h3><button id="facebook">Collect</button></article>';
const daily=(rows)=>'<article><h3>Progressive Daily Bonus</h3>'+rows+'</article>';
const action='<button id="daily" class="renamed" aria-label="Collect your Daily Bonus"><svg></svg></button>';
const known='<div class="coin-store-serial-daily-bonus-button-row"><div><span>'+action+'</span></div></div>';
const generic='<section role="group" aria-label="Progressive Daily Bonus Actions"><div>'+action+'</div></section>';
function probe(cards) {
    main.innerHTML='<div class="coin-store" role="dialog"><h2>Claim Free Rewards</h2>'+cards+'</div>';
    return scan('daily-target')?.id ?? null;
}
document.querySelector('pre').textContent=JSON.stringify([
    probe(daily(known)+social),
    probe(social+daily(generic)),
    probe(daily(generic.replace('aria-label="Collect your Daily Bonus"', 'aria-label="Collect your Daily Bonus" disabled'))+social),
    probe(daily(generic.replace('</section>','<button disabled>Collect</button></section>'))+social),
    probe(daily(known.replace(action,''))+social),
    probe(daily(generic.replace('id="daily"','id="daily" data-tid="facebook-reward"'))+social)
]);
"""), ["daily", "daily", None, None, None, None])

    def test_unnamed_confirmation_portal_is_not_the_store_or_a_social_offer(self):
        self.assertEqual(self._render_cases(r"""
const main=document.querySelector('main');
const scan=new Function('location','return function(){'+FORM+'};')(
    {hostname:'sportzino.com',protocol:'https:',port:'',pathname:'/'});
const copy='<div><h3>Congratulations!</h3><p>You have received free GC and SC to your account.</p></div>'+
    '<p>50,000 GC + FREE 2.00 SC</p><div><button>Start Playing</button></div>';
const markup=copy=>'<div style="position:fixed;inset:0;background:#1128">'+
    '<div style="position:fixed;inset:90px 120px 90px;width:340px;background:#ddd">'+copy+'</div></div>';
function probe(html) { main.innerHTML=html; return scan('receipts').length ?? 0; }
document.querySelector('pre').textContent=JSON.stringify([
    probe(markup(copy)),probe(copy),probe(markup(copy.replace('Start Playing','Connect Account Now'))),
    probe(markup(copy.replace('50,000 GC','Facebook Friendly'))),
    probe(markup(copy)+'<div role="alertdialog">Verify your identity</div>'),
]);
"""), [1, 0, 0, 0, 0])

    def _render_cases(self, script):
        with tempfile.TemporaryDirectory() as temp:
            fixture = Path(temp, "sportzino-regression.html")
            fixture.write_text("<!doctype html><meta charset=utf-8><main></main><pre></pre><script>"
                               + "const FORM=" + json.dumps(REWARDS_DOM) + ";\n" + script + "</script>", encoding="utf-8")
            proc = subprocess.run([CHROMIUM, "--headless", "--no-sandbox", "--dump-dom", fixture.as_uri()],
                                  check=True, capture_output=True, text=True, timeout=30)
        results = re.search(r"<pre>(.*?)</pre>", proc.stdout, re.S)
        self.assertTrue(results and results[1], proc.stderr)
        return json.loads(results[1])

    def test_rewards_below_paid_packs_in_plain_div_store(self):
        # Screenshot layout: graphic banner, repeated packs, then two Collect
        # buttons. No site-specific classes or HTML heading tags in the lane.
        js = r"""
const main=document.querySelector('main');
const scan=new Function('location','return function(){'+FORM+'};')(
    {hostname:'sportzino.com',protocol:'https:',port:'',pathname:'/'});
const paid='<div class="coin-store-content"><h2>Special Offers</h2><h2>Store Packages</h2>'+
    '<p>'+('2.1M GC FREE 205.00 SC $199.99 '.repeat(100))+'</p>'+
    '<button id="buy">$199.99</button></div>';
const daily=(attrs='')=>'<div class="tile"><div><span>Progressive Daily Bonus</span></div>'+
    '<div>25,000 GC + FREE 1.25 SC</div><div>DAY 5</div>'+
    '<button id="daily" '+attrs+'><span>COLLECT</span></button><button>SEE MORE</button></div>';
const fb='<div class="tile"><img alt="Facebook Friendly"><div>20,000 GC + FREE 1.00 SC</div>'+
    '<button id="social"><span>COLLECT</span></button></div>';
function probe(cards,{shell='',banner='<div>CLAIM FREE REWARDS</div>',extra='',wrap=true}={}){
    const body='<div><div style="height:380px;overflow:hidden">'+paid+'</div>'+
        '<div>'+banner+'<div style="display:flex">'+cards+'</div></div></div>';
    main.innerHTML=(wrap ? '<div role="dialog" '+shell+' style="height:320px;overflow:auto">'+body+'</div>' : body)+extra;
    const state=scan('observe').stage;
    const focus=scan('daily-focus') === true;
    return [state,focus,scan('daily-target')?.id ?? null];
}
document.querySelector('pre').textContent=JSON.stringify([
    probe(daily()+fb),probe(fb+daily()),probe(daily()+fb,{shell:'class="coin-store"'}),
    probe(daily('disabled')+fb),probe(daily()+daily()+fb),probe(fb),
    probe(daily()+fb,{wrap:false}),probe(daily()+fb,{banner:'<div>Weekend Rewards</div>'}),
    probe(daily()+fb,{extra:'<div role="dialog" style="position:fixed;inset:0">Verify that you are human</div>'}),
    probe(daily()+fb,{extra:'<div style="position:fixed;inset:0"></div>'})
]);
"""
        with tempfile.TemporaryDirectory() as temp:
            fixture = Path(temp, "sportzino-progressive-lane.html")
            fixture.write_text("<!doctype html><meta charset=utf-8><main></main><pre></pre><script>"
                               + "const FORM=" + json.dumps(REWARDS_DOM) + ";\n" + js + "</script>")
            proc = subprocess.run([CHROMIUM, "--headless", "--no-sandbox", "--dump-dom", fixture.as_uri()],
                                  check=True, capture_output=True, text=True, timeout=30)
        results = re.search(r"<pre>(.*?)</pre>", proc.stdout, re.S)
        self.assertTrue(results and results[1], proc.stderr)
        rows = json.loads(results[1])
        self.assertEqual(rows[:5], [
            ["rewards", True, "daily"], ["rewards", True, "daily"], ["rewards", True, "daily"],
            ["rewards", True, None], ["rewards", False, None],
        ])
        self.assertEqual([row[2] for row in rows[5:]], [None]*5)
        self.assertEqual(rows[8][0], "protected")
