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

import funrizeAPI as api
from funrize_surfaces import FUNRIZE_SURFACE, pick_funrize_timer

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
    '<span>36</span><span>S</span></span></div><span>Login Reward</span><span>Available Daily</span>'+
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
root.innerHTML='<main>'+daily+other+'</main>'+offer;
rows.offer=probe('popup');
rows.covered=probe('open');
rows.checkout=(()=>{root.innerHTML='<main>'+daily+'</main>'+
    offer.replace('<button>Buy $9.99</button>','<input autocomplete="cc-number">');return probe('popup')})();
root.innerHTML='<main>'+daily+other+'</main>'+modal;
rows.collect=probe('claim');
rows.expiryInView=probe('page');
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
    assert rows["offer"] == {"state": "promotion", "element": "close"}
    assert rows["covered"]["state"] == "overlay"
    assert rows["checkout"]["state"] == "protected"
    assert rows["collect"]["element"] == "collect"
    for row in (rows["expiry"], rows["expiryInView"]):
        assert pick_funrize_timer(row["timers"]) is None
        assert pick_funrize_timer(row["timers"], kind="expiry") == "10:01:36"
    assert rows["locked"]["state"] == "locked"
    assert pick_funrize_timer(rows["unlock"]["timers"]) == "10:01:36"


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
        self.assertEqual(record.call_args_list[0].kwargs, {"kind": "expiry"})
        self.assertEqual(record.call_args_list[1].args, ("funrize", "23:00:00"))
        driver.get.assert_not_called()

    async def test_standalone_expiry_does_not_record_an_unlock(self):
        channel = Mock(send=AsyncMock())
        def surface(_, mode):
            return {"timers": [{"kind": "expiry", "text": "Vanish in 10H 1M 36S", "rank": 5}]} if mode == "page" else {}
        with (patch.object(api, "_surface", side_effect=surface),
              patch.object(api, "record_claim_countdown") as record):
            self.assertTrue(await api._report_countdown(Mock(), channel))
        channel.send.assert_awaited_once_with("Funrize Daily Bonus Expires in: 10:01:36")
        record.assert_called_once_with("funrize", "10:01:36", kind="expiry")


def test_expiry_uses_separate_dashboard_field(tmp_path, monkeypatch):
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
        record_claim_countdown("funrize", "23:00:00")
        record_claim_countdown("funrize", None, kind="expiry")
        site = dashboard.snapshot()["sites"][0]
        assert site["reward_expires_at"] is None
        assert site["available_at"] is not None
    finally:
        configure_claim_countdown_sink(None)
