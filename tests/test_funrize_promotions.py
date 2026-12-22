"""Offline regression for the visible Promotions and reward-dialog flow."""
import json
import os
import re
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

import pytest
from selenium.common.exceptions import StaleElementReferenceException

import funrizeAPI as api
from funrize_surfaces import FUNRIZE_SURFACE, pick_funrize_timer, pick_funrize_vanish_timer

CHROMIUM = os.getenv("BALANCE_CHROMIUM") or shutil.which("chromium")


@pytest.mark.skipif(not CHROMIUM, reason="Rendered fixtures require Chromium")
def test_login_reward_candidates_stay_inside_the_correct_promotion(tmp_path: Path):
    fixture = r"""
const scan=new Function('location','return function(){'+SCRIPT+'};')(
    {protocol:'https:',port:'',hostname:'funrize.com',pathname:'/en/promotions/'});
const probe=mode=>{
    const r=scan(mode);
    if(r.element) r.element=r.element.id;
    return r;
};
const root=document.querySelector('#fixture');
const daily='<section id="reward"><div><div class="promo-timer"><span>Vanish in</span>'+
    '<span role="timer"><span>10</span><span>H</span><span>01</span><span>M</span>'+
    '<span>36</span><span>S</span></span></div><h3><span>Login Reward</span><span>Available Daily</span></h3>'+
    '</div><p>Today’s Reward 0.50</p><div><div><button id="claim"><span>CLAIM NOW</span></button></div></div></section>';
const other='<section><h3>Scratch Mania</h3><div class="promo-timer">Vanish in 7H</div>'+
    '<button id="wrong">Claim Now</button></section>';
const offer='<div class="portal"><h3>Coin Bundle</h3><button>Buy $9.99</button>'+
    '<button id="close" aria-label="Close offer"><svg width="10" height="10"></svg></button></div>';
const modal='<div class="portal"><div><p>Daily Rewards</p><div><span>Today</span><span>0.50</span></div>'+
    '<footer-placeholder><div><button id="collect">Collect</button></div></footer-placeholder></div></div>';
root.innerHTML='<main>'+other+daily+'</main>';
const rows={open:probe('open'), expiry:probe('page')};
document.querySelector('#reward').style.marginTop='1600px';
rows.offscreen=probe('open');
document.querySelector('#reward').scrollIntoView({block:'center'});
rows.scrolled=probe('open');
root.innerHTML='<main><div class="daily-login-prize" role="button" id="legacy" style="cursor:pointer"><h3>Login Reward</h3><p>Available Daily</p></div></main>';
rows.legacy=probe('open');
root.innerHTML='<main><div class="daily-login-prize" role="button" id="legacy" style="cursor:pointer"><h3>Login Reward</h3><button disabled>Claim Now</button></div></main>';
rows.legacyLocked=probe('open');
root.innerHTML='<main>'+other+daily.replace('class="promo-timer"','class="promo timer"')
    .replace('<span>10</span>','<span>07</span>').replace('<span>01</span>','<span>00</span>')
    .replace('<span>36</span>','<span>15</span>')+'</main>';
rows.screenshotBadge=probe('page');
root.innerHTML='<main>'+other+daily.replace('Vanish in','Claim within')+'</main>';
rows.genericExpiry=probe('page');
root.innerHTML='<main>'+other+'</main>';
rows.unrelatedBadge=probe('page');
const moved='<article aria-label="Daily check-in"><div><h3>Daily Check-In</h3>'+
    '<span>Today’s reward: 0.50</span><div role="timer">Vanish in 09H</div></div>'+
    '<footer-placeholder><span id="reward-action-label" hidden>Receive today’s reward</span>'+
    '<div role="button" id="renamed" aria-labelledby="reward-action-label"><svg width="18" height="18"></svg>'+
    '</div></footer-placeholder></article>';
const decoy='<article><h3>Deposit match</h3><button aria-label="Claim daily reward">Buy package</button></article>';
root.innerHTML='<main>'+decoy+moved+'</main>';
rows.renamed=probe('open');
root.innerHTML='<main>'+moved.replace('Receive today’s reward','Collect')+'</main>';
rows.genericWithinCard=probe('open');
root.innerHTML='<main><article><h3>Daily Check-In</h3><p>Today’s reward</p></article>'+
    '<article><button id="decoy">Claim Now</button></article></main>';
rows.neighbor=probe('open');
root.innerHTML='<main>'+moved+moved.replace('id="renamed"','id="renamed-two"')+'</main>';
rows.repeated=probe('open');
root.innerHTML='<main>'+moved.replace('<h3>Daily Check-In</h3>','<h3>Daily Check-In</h3><p>With a purchase</p>')+'</main>';
rows.paid=probe('open');
root.innerHTML='<main>'+daily+other+'</main>'+offer;
rows.offer=probe('popup');
rows.covered=probe('open');
rows.checkout=(()=>{root.innerHTML='<main>'+daily+'</main>'+
    offer.replace('<button>Buy $9.99</button>','<input autocomplete="cc-number">');return probe('popup')})();
root.innerHTML='<main>'+daily+other+'</main>'+modal;
rows.collect=probe('claim');
rows.expiryInView=probe('page');
root.innerHTML='<main>'+daily+'</main>'+modal.replace('id="collect">Collect','id="collect">Claim Now');
rows.modalAlternative=probe('claim');
root.innerHTML='<main>'+daily+'</main>'+modal.replace('<button id="collect">Collect</button>',
    '<button>View daily reward</button><button aria-label="Get my daily reward" id="renamed-collect">Receive</button>'+
    '<button aria-label="Collect daily reward">Buy package</button>');
rows.explicitCollect=probe('claim');
root.innerHTML='<main>'+daily+'</main>'+modal.replace('<button id="collect">Collect</button>',
    '<button>Collect</button><button>Collect</button>');
rows.tiedCollect=probe('claim');
root.innerHTML='<main>'+daily+'</main><div role="status">Congratulations! Your daily reward was successfully collected.</div>';
rows.receipt=probe('claim');
root.innerHTML='<main>'+daily+'</main><div role="status">Congratulations! Your purchase reward was successfully collected.</div>';
rows.notReceipt=probe('claim');
root.innerHTML='<main>'+other+daily.replace('Vanish in','Next in')
    .replace('<button id="claim"><span>CLAIM NOW</span></button>','<button disabled>Next in 10:01:36</button>')+'</main>';
rows.locked=probe('open');
rows.unlock=probe('page');
document.querySelector('#result').textContent=JSON.stringify(rows);
"""
    page = tmp_path / "funrize-promo.html"
    page.write_text(
        '<!doctype html><meta charset=utf-8><style>.portal{position:fixed;inset:0;z-index:7;'
        'padding:50px;background:white}span{display:inline-block;margin-right:.35ch}'
        'button{padding:8px}</style><div id=fixture></div><pre id=result></pre><script>const SCRIPT='
        + json.dumps(FUNRIZE_SURFACE) + ';' + fixture + '</script>', encoding="utf-8")
    result = subprocess.run([CHROMIUM, "--headless", "--no-sandbox", "--dump-dom", page.as_uri()],
                            check=True, capture_output=True, text=True, timeout=30)
    rows = json.loads(re.search(r'<pre id="result">(.*?)</pre>', result.stdout, re.S)[1])
    assert rows["open"]["element"] == "claim"
    assert rows["offscreen"]["state"] == "scroll"
    assert rows["scrolled"]["state"] == "open"
    assert rows["legacy"]["element"] == "legacy"
    assert rows["legacyLocked"]["state"] != "open"
    assert rows["renamed"]["element"] == "renamed"
    assert rows["genericWithinCard"]["element"] == "renamed"
    assert not rows["neighbor"].get("element")
    assert rows["repeated"]["state"] == "ambiguous"
    assert not rows["paid"].get("element")
    assert rows["explicitCollect"]["element"] == "renamed-collect"
    assert rows["tiedCollect"]["state"] == "ambiguous"
    assert rows["offer"] == {"state": "promotion", "element": "close"}
    assert rows["covered"]["state"] == "overlay"
    assert rows["checkout"]["state"] == "protected"
    assert rows["collect"]["element"] == "collect"
    assert rows["modalAlternative"]["element"] == "collect"
    assert rows["receipt"]["receipts"] == ["Your daily reward was successfully collected."]
    assert rows["notReceipt"]["receipts"] == []
    assert rows["expiry"]["card"] == "open"
    assert rows["expiryInView"]["card"] == "open"
    assert rows["unlock"]["card"] == "locked"
    for row in (rows["expiry"], rows["expiryInView"]):
        assert pick_funrize_timer(row["timers"]) is None
        assert pick_funrize_timer(row["timers"], kind="expiry") == "10:01:36"
    assert pick_funrize_vanish_timer(rows["screenshotBadge"]["timers"]) == "07:00:15"
    assert pick_funrize_vanish_timer(rows["genericExpiry"]["timers"]) is None
    assert pick_funrize_vanish_timer(rows["unrelatedBadge"]["timers"]) is None
    assert rows["locked"]["state"] == "locked"
    assert pick_funrize_timer(rows["unlock"]["timers"]) == "10:01:36"


@pytest.mark.skipif(not CHROMIUM, reason="Rendered fixtures require Chromium")
def test_flash_sale_closes_before_exact_daily_button_and_collect(tmp_path):
    fixture = r"""
const scan=new Function('location','return function(){'+SCRIPT+'};')(
    {protocol:'https:',port:'',hostname:'funrize.com',pathname:'/promotions'});
const root=document.querySelector('#fixture');
const daily='<main><section><button id="other">Claim Now</button></section>'+
    '<section style="margin-top:1100px"><div><span>Login Reward</span> <span>Available Daily</span>'+
    '<div class="promo timer">Vanish in 05 H 33 M 59 S</div></div>'+
    '<div class="card-footer"><button id="daily" data-tid="promo-daily-login">'+
    '<span>CLAIM NOW</span></button></div></section></main>';
const flash='<div class="shade"><div class="sale"><div>Finish in 23H 59M 41S</div>'+
    '<div class="close-icon" id="close"><svg width="16" height="16"></svg></div>'+
    '<div class="prices"><button>$6.99</button><button>$19.99</button><button>$16.99</button></div></div></div>';
root.innerHTML=daily+flash;
const actions=[];
root.querySelectorAll('.prices button,#other').forEach(b=>b.onclick=()=>actions.push('wrong'));
root.querySelector('#close').onclick=()=>{actions.push('close');root.querySelector('.shade').remove()};
root.querySelector('#daily').onclick=()=>{
    actions.push('daily');
    root.insertAdjacentHTML('beforeend','<div class="shade"><div role="dialog" class="sale">'+
        '<h2>Daily Rewards</h2><div><span>Today</span><span>0.50</span></div>'+
        '<button id="collect">Collect</button></div></div>');
    root.querySelector('#collect').onclick=()=>{
        actions.push('collect');root.querySelector('.shade').remove();
        root.insertAdjacentHTML('afterbegin','<p role="status" style="position:fixed;top:10px">'+
            'Your daily reward was successfully collected.</p>');
    };
};
const before=scan('open').state;
const sale=scan('popup');
if(sale.state==='promotion' && sale.element) sale.element.click();
const button=scan('open');
if(button.state==='scroll') button.element.scrollIntoView({block:'center'});
const after=scan('open');
if(after.state==='open') after.element.click();
const collect=scan('claim');
if(collect.state==='collect') collect.element.click();
const receipt=scan('claim').receipts;
root.innerHTML=daily+flash.replace('Finish in 23H 59M 41S','Confirm your age. Finish in 23H 59M 41S');
const safety=scan('popup').state;
root.innerHTML=daily+flash.replace('Finish in 23H 59M 41S','Random unknown page');
const unknown=scan('popup').element?.id || null;
root.innerHTML=daily.replace('data-tid="promo-daily-login"','data-tid="changed-id"');
root.querySelector('#daily').scrollIntoView({block:'center'});
const fallback=scan('open').element?.id;
root.innerHTML=daily.replace('<button id="daily"','<button disabled id="daily"');
const disabled=scan('open').state;
document.querySelector('#result').textContent=JSON.stringify({before, actions, safety, unknown, fallback, disabled, receipt});
"""
    page = tmp_path / "flash-sale.html"
    page.write_text(
        '<!doctype html><meta charset=utf-8><style>.shade{position:fixed;inset:0;z-index:5;'
        'background:#0009;display:grid;place-items:center}.sale{position:relative;background:white;'
        'padding:40px}.close-icon{position:absolute;right:8px;top:8px;width:24px;height:24px;'
        'cursor:pointer}button{padding:8px}</style><div id="fixture"></div><pre id="result"></pre>'
        '<script>const SCRIPT=' + json.dumps(FUNRIZE_SURFACE) + ';' + fixture + '</script>', encoding="utf-8")
    result = subprocess.run([CHROMIUM, "--headless", "--no-sandbox", "--dump-dom", page.as_uri()],
                            check=True, capture_output=True, text=True, timeout=30)
    rows = json.loads(re.search(r'<pre id="result">(.*?)</pre>', result.stdout, re.S)[1])
    assert rows["before"] == "overlay"
    assert rows["actions"] == ["close", "daily", "collect"]
    assert rows["receipt"] == ["Your daily reward was successfully collected."]
    assert rows["safety"] == "protected"
    assert rows["unknown"] is None
    assert rows["fallback"] == "daily"
    assert rows["disabled"] != "open"


@pytest.mark.skipif(not CHROMIUM, reason="Rendered fixtures require Chromium")
def test_mystery_box_popup_only_dismisses_its_own_close(tmp_path):
    fixture = r"""
const scan=new Function('location','return function(){'+SCRIPT+'};')(
    {protocol:'https:',port:'',hostname:'funrize.com',pathname:'/promotions'});
const root=document.querySelector('#fixture');
const daily='<main><section><h3>Login Reward</h3><p>Available Daily</p>'+
    '<div class="promo timer">Vanish in 12 H 30 M 28 S</div>'+
    '<button id="daily" data-tid="promo-daily-login">Claim Now</button></section></main>';
const box='<div class="overlay" id="BigBuxPromo"><div class="popup">'+
    '<button type="button" class="close" name="close" id="close"><svg width="14" height="14"></svg></button>'+
    '<div class="card"><div>BIGBUX MYSTERY BOXES</div><p>UNBOX REAL PRIZES</p>'+
    '<p>A PRIZE IN EVERY BOX</p><button id="purchase" type="button" name="openInternalModal" '+
    'aria-action-name="bigbux_promo_btn" aria-action-value="LazyOModalBigBuxInfo">'+
    'UNBOX FROM <img alt="entries"> 15.00</button></div></div></div>';
const actions=[];
root.innerHTML=daily+box;
root.querySelector('#purchase').onclick=()=>actions.push('purchase');
root.querySelector('#close').onclick=()=>{actions.push('close');root.querySelector('.overlay').remove()};
root.querySelector('#daily').onclick=()=>{
    actions.push('daily');
    root.insertAdjacentHTML('beforeend','<div class="overlay"><div class="popup">'+
        '<h2>Daily Rewards</h2><p>Today</p><button id="collect">Collect</button></div></div>');
    root.querySelector('#collect').onclick=()=>{
        actions.push('collect');
        root.querySelector('.overlay').remove();
        root.insertAdjacentHTML('afterbegin','<p role="status">Your daily reward was successfully collected.</p>');
    };
};
const blocked=scan('open').state;
const offer=scan('popup');
if(offer.state==='promotion' && offer.element) offer.element.click();
const next=scan('open');
if(next.state==='open') next.element.click();
const collect=scan('claim');
if(collect.state==='collect') collect.element.click();
const receipt=scan('claim').receipts;
const outcome=html=>{
    root.innerHTML=daily+html;
    const result=scan('popup');
    return [result.state,result.element?.id??null,scan('open').state];
};
const moved=box.replace(' id="BigBuxPromo"','').replace('class="popup"','class="redesigned"')
    .replace('BIGBUX MYSTERY BOXES','Mystery Boxes')
    .replace(' aria-action-name="bigbux_promo_btn" aria-action-value="LazyOModalBigBuxInfo"','')
    .replace('UNBOX FROM <img alt="entries"> 15.00','Unbox from 15.00');
const outcomes={
    moved:outcome(moved),
    missingClose:outcome(box.replace(/<button[^>]*id="close".*?<\/button>/,'').replace('id="purchase"','id="purchase" aria-label="Close"')),
    tiedClose:outcome(box.replace('</svg></button>','</svg></button><button type="button" name="close" id="close-2"><svg width="14" height="14"></svg></button>')),
    unknown:outcome(moved.replace('Mystery Boxes','Incoming Messages').replace('UNBOX REAL PRIZES','Messages')
        .replace('A PRIZE IN EVERY BOX','News').replace('Unbox from 15.00','Open panel').replace('class="redesigned"','class="popup"')),
    restricted:outcome(box.replace('A PRIZE IN EVERY BOX','Confirm your purchase')),
};
document.querySelector('#result').textContent=JSON.stringify({blocked,actions,receipt,outcomes});
"""
    page = tmp_path / "mystery-box.html"
    page.write_text(
        '<!doctype html><meta charset=utf-8><style>.overlay{position:fixed;inset:0;z-index:5;'
        'background:#0009;display:grid;place-items:center}.popup,.redesigned{position:relative;'
        'background:white;padding:35px}button{padding:6px}button[name="close"]{height:32px}</style>'
        '<div id="fixture"></div><pre id="result"></pre><script>const SCRIPT='
        + json.dumps(FUNRIZE_SURFACE) + ';' + fixture + '</script>', encoding="utf-8")
    result = subprocess.run([CHROMIUM, "--headless", "--no-sandbox", "--dump-dom", page.as_uri()],
                            check=True, capture_output=True, text=True, timeout=30)
    rows = json.loads(re.search(r'<pre id="result">(.*?)</pre>', result.stdout, re.S)[1])
    assert rows["blocked"] == "overlay"
    assert rows["actions"] == ["close", "daily", "collect"]
    assert rows["receipt"] == ["Your daily reward was successfully collected."]
    assert rows["outcomes"] == {
        "moved": ["promotion", "close", "overlay"],
        "missingClose": ["promotion", None, "overlay"],
        "tiedClose": ["promotion", None, "overlay"],
        "unknown": ["overlay", None, "overlay"],
        "restricted": ["protected", None, "protected"],
    }


class TestPromotionsRun(unittest.IsolatedAsyncioTestCase):
    async def test_offer_dismiss_then_open_collect_and_publish_unlock(self):
        driver = Mock(current_url=api.STORE_URL)
        channel = Mock(send=AsyncMock())
        actions = []
        offer, card, collect = (Mock() for _ in range(3))
        for button, label in zip((offer, card, collect), ("dismiss", "open", "collect")):
            button.click.side_effect = lambda label=label: actions.append(label)

        def surface(_, mode):
            if mode == "popup":
                if not actions:
                    return {"state": "promotion", "element": offer}
                return {"state": "daily" if "open" in actions and "collect" not in actions else "clear"}
            if mode == "open":
                return {"state": "open", "element": card}
            if mode == "claim":
                if "collect" in actions:
                    return {"state": "idle", "receipts": ["Daily reward claimed successfully!"]}
                if "open" in actions:
                    return {"state": "collect", "element": collect, "candidates": 1, "receipts": []}
                return {"state": "idle"}
            if mode == "page":
                kind, value = ("unlock", "Next in 23H") if "collect" in actions else ("expiry", "Vanish in 10H")
                return {"timers": [{"kind": kind, "text": value, "rank": 9}]}
            return {}

        with (patch.object(api, "_surface", side_effect=surface),
              patch.object(api, "_report_access_stop", new_callable=AsyncMock, return_value=False),
              patch.object(api, "send_screenshot", new_callable=AsyncMock),
              patch.object(api, "checkpoint_wallet"),
              patch.object(api.asyncio, "sleep", new_callable=AsyncMock),
              patch.object(api, "record_claim_countdown") as record):
            await api.funrize_flow(None, driver, channel)
        self.assertEqual(actions, ["dismiss", "open", "collect"])
        self.assertEqual([call.args[0] for call in channel.send.await_args_list],
                         ["Funrize Daily Bonus Claimed!", "Next Funrize Bonus Available in: 23:00:00"])
        record.assert_called_once_with("funrize", "23:00:00")
        driver.get.assert_not_called()

    async def test_delayed_return_to_lobby_verifies_once_without_reclaiming(self):
        driver = Mock(current_url=api.SITE_URL)
        driver.get.side_effect = lambda url: setattr(driver, "current_url", url)
        channel = Mock(send=AsyncMock())

        def surface(_, mode):
            if mode == "claim":
                return {"state": "idle"}
            if mode == "popup":
                return {"state": "clear"}
            if mode == "page":
                self.assertEqual(driver.current_url, api.STORE_URL)
                return {"card":"locked", "timers":[{"text":"Next in 23h","kind":"unlock","rank":9}]}
            return {}

        with (patch.object(api, "_surface", side_effect=surface),
              patch.object(api, "_report_access_stop", new_callable=AsyncMock, return_value=False),
              patch.object(api, "_confirmed_collect", new_callable=AsyncMock) as confirmed,
              patch.object(api.asyncio, "sleep", new_callable=AsyncMock)):
            await api._observe_collect_result(driver, channel, set(), pre_open_deadline=api.time.monotonic()+7200)
        driver.get.assert_called_once_with(api.STORE_URL)
        confirmed.assert_awaited_once()

    async def test_a_timer_without_new_card_lock_or_after_expiry_is_not_a_claim(self):
        for card, remaining in (("open",7200), ("locked",30)):
            with self.subTest(card=card, seconds_left=remaining):
                driver = Mock(current_url=api.STORE_URL)
                channel = Mock(send=AsyncMock())
                def surface(_, mode):
                    if mode == "claim":
                        return {"state":"idle","receipts":["  Daily reward claimed! "]}
                    if mode == "popup":
                        return {"state":"clear"}
                    return {"card":card, "timers":[{"text":"Next in 23h","kind":"unlock","rank":9}]}
                with (patch.object(api, "_surface", side_effect=surface),
                      patch.object(api, "_report_access_stop", new_callable=AsyncMock, return_value=False),
                      patch.object(api, "_confirmed_collect", new_callable=AsyncMock) as confirmed,
                      patch.object(api, "_report_countdown", new_callable=AsyncMock),
                      patch.object(api, "_send_unverified", new_callable=AsyncMock) as unverified,
                      patch.object(api.asyncio, "sleep", new_callable=AsyncMock)):
                    await api._observe_collect_result(driver, channel, {"daily reward claimed"},
                                                      pre_open_deadline=api.time.monotonic()+remaining)
                confirmed.assert_not_awaited()
                if card == "locked":
                    unverified.assert_not_awaited()
                    self.assertEqual([c.args[0] for c in channel.send.await_args_list],
                                     ["Funrize Daily Bonus Unavailable.", "Next Funrize Bonus Available in: 23:00:00"])
                else:
                    unverified.assert_awaited_once()
                driver.get.assert_not_called()

    async def test_stale_collect_is_reselected_but_a_dispatched_click_is_not_retried(self):
        driver = Mock(current_url=api.STORE_URL)
        channel = Mock(send=AsyncMock())
        stale = Mock()
        stale.click.side_effect = StaleElementReferenceException()
        current = Mock()

        def surface(_, mode):
            if mode == "popup":
                return {"state":"daily"}
            if mode == "claim":
                if current.click.called:
                    return {"state":"idle","receipts":["Daily reward collected!"]}
                return {"state":"collect","element":current if stale.click.called else stale}
            return {}
        with (patch.object(api, "_surface", side_effect=surface),
              patch.object(api, "_report_access_stop", new_callable=AsyncMock, return_value=False),
              patch.object(api, "_confirmed_collect", new_callable=AsyncMock) as confirmed,
              patch.object(api, "_remember_screenshot"),
              patch.object(api, "checkpoint_wallet"),
              patch.object(api.asyncio, "sleep", new_callable=AsyncMock)):
            await api.funrize_flow(None, driver, channel)
        stale.click.assert_called_once()
        current.click.assert_called_once()
        confirmed.assert_awaited_once()

    async def test_daily_vanish_timer_records_standard_countdown(self):
        channel = Mock(send=AsyncMock())
        def surface(_, mode):
            return {"timers": [{"kind": "expiry", "text": "Vanish in 10H 1M 36S", "rank": 5}]} if mode == "page" else {}
        with (patch.object(api, "_surface", side_effect=surface),
              patch.object(api, "record_claim_countdown") as record):
            self.assertTrue(await api._report_countdown(Mock(), channel))
        channel.send.assert_awaited_once_with("Next Funrize Bonus Available in: 10:01:36")
        record.assert_called_once_with("funrize", "10:01:36")


    async def test_preclaim_timer_survives_receipt_without_new_timer(self):
        channel = Mock(send=AsyncMock())
        with (patch.object(api, "_surface", return_value={"state": "clear"}),
              patch.object(api, "record_claim_countdown") as record,
              patch.object(api, "send_screenshot", new_callable=AsyncMock),
              patch.object(api, "checkpoint_wallet"),
              patch.object(api.time, "monotonic", return_value=106),
              patch.object(api.asyncio, "sleep", new_callable=AsyncMock)):
            await api._confirmed_collect(Mock(), channel, vanish=("07:00:15", 100))
        record.assert_called_once_with("funrize", "07:00:09")
        self.assertEqual([call.args[0] for call in channel.send.await_args_list],
                         ["Funrize Daily Bonus Claimed!", "Next Funrize Bonus Available in: 07:00:09"])

    async def test_card_can_complete_claim_without_the_modal(self):
        driver = Mock(current_url=api.STORE_URL)
        channel = Mock(send=AsyncMock())
        button = Mock()
        def surface(_, mode):
            if mode == "popup":
                return {"state": "clear"}
            if mode == "claim":
                return {"state": "idle"}
            if mode == "open":
                return {"state": "open", "element": button}
            if mode == "page":
                done = button.click.called
                return {"card": "locked" if done else "open", "timers": [
                    {"kind": "unlock" if done else "expiry", "rank": 9,
                     "text": "Next in 23h" if done else "Vanish in 07 H 00 M 15 S"}
                ]}
            return {}
        with (patch.object(api, "_surface", side_effect=surface),
              patch.object(api, "_report_access_stop", new_callable=AsyncMock, return_value=False),
              patch.object(api, "send_screenshot", new_callable=AsyncMock),
              patch.object(api, "checkpoint_wallet"),
              patch.object(api, "record_claim_countdown") as record,
              patch.object(api.asyncio, "sleep", new_callable=AsyncMock)):
            await api.funrize_flow(None, driver, channel)
        button.click.assert_called_once()
        record.assert_called_once_with("funrize", "23:00:00")
        self.assertEqual([call.args[0] for call in channel.send.await_args_list],
                         ["Funrize Daily Bonus Claimed!", "Next Funrize Bonus Available in: 23:00:00"])


def test_legacy_expiry_migrates_and_next_observation_replaces_it(tmp_path, monkeypatch):
    from dashboard import Dashboard
    from balance_gatherer import configure_claim_countdown_sink, record_claim_countdown

    monkeypatch.setenv("DASHBOARD_PASSWORD", "test-only-value")
    monkeypatch.setenv("DASHBOARD_STATE_PATH", str(tmp_path / "dashboard.json"))
    dashboard = Dashboard(lambda: {}, lambda _: None, lambda _: None, catalog=[
        {"id": "funrize", "name": "Funrize", "url": "https://funrize.com/promotions", "mode": "auto"},
    ])
    configure_claim_countdown_sink(dashboard.record_countdown)
    try:
        record_claim_countdown("funrize", "10:01:36", kind="expiry")
        site = dashboard.snapshot()["sites"][0]
        assert site["reward_expires_at"] is not None
        assert site["available_at"] is None
        legacy_deadline = site["reward_expires_at"]
        fresh = Dashboard(lambda: {}, lambda _: None, lambda _: None, catalog=[
            {"id": "funrize", "name": "Funrize", "url": "https://funrize.com/promotions", "mode": "auto"},
        ])
        site = fresh.snapshot()["sites"][0]
        assert site["reward_expires_at"] is None
        assert site["available_at"] == legacy_deadline
        record_claim_countdown("funrize", "23:00:00")
        site = dashboard.snapshot()["sites"][0]
        assert site["reward_expires_at"] is None
        assert site["available_at"] > legacy_deadline
    finally:
        configure_claim_countdown_sink(None)
