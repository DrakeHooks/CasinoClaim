"""Offline coverage for LoneStar's Daily Rewards calendar and Starter Sale."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

import lonestarAPI as api
from test_lonestar_api import Driver, Element


class DailyCalendarFlowTests(unittest.IsolatedAsyncioTestCase):
    async def test_popup_then_delayed_primary_and_distinct_free_day_seven_claim(self):
        daily = object()
        followup_root = object()
        driver = Driver()
        calls = []
        followup = Element(lambda: (calls.append("day7"), setattr(driver, "state", {
            "daySevenReceipts": ["day 7 reward successfully collected"],
        })))
        primary = Element(lambda: (calls.append("today"), setattr(driver, "state", {
            "receipts": ["daily reward successfully collected"],
        })))
        dismiss = Element(lambda: (calls.append("close"), setattr(driver, "state", {"dailyStage": "pending"})))
        driver.state = {"popup": {"kind": "promotion", "element": dismiss}}
        pauses = 0

        async def render():
            nonlocal pauses
            pauses += 1
            if pauses == 4:
                driver.state = {"dailyStage": "ready", "claim": primary, "claimPhase": "dialog",
                                "claimRoot": daily, "modernClaim": True}
            elif pauses == 8:
                driver.state = {"followup": followup, "followupRoot": followup_root}

        with patch.object(api, "_pause", side_effect=render):
            self.assertEqual(await api._claim(driver), api.CLAIMED)
        self.assertEqual(calls, ["close", "today", "day7"])
        self.assertEqual(primary.clicks, 1)
        self.assertEqual(followup.clicks, 1)

    async def test_day_seven_cannot_be_clicked_before_primary_confirmation(self):
        driver = Driver()
        second = Element()
        primary = Element(lambda: setattr(driver, "state", {
            "followup": second, "followupRoot": object(),
        }))
        driver.state = {"claim": primary, "claimPhase": "dialog", "modernClaim": True}
        with patch.object(api, "_pause", new_callable=AsyncMock):
            self.assertEqual(await api._claim(driver), api.UNVERIFIED)
        self.assertEqual(second.clicks, 0)

    async def test_preexisting_same_button_or_scope_cannot_be_reclicked(self):
        for reused in ("button", "root", "preexisting"):
            with self.subTest(reused=reused):
                driver = Driver()
                today = object()
                second = Element()

                def after_click():
                    driver.state = {"receipts": ["daily reward successfully collected"],
                                    "followup": primary if reused == "button" else second,
                                    "followupRoot": today if reused == "root" else object()}

                primary = Element(after_click)
                driver.state = {"claim": primary, "claimPhase": "dialog", "claimRoot": today, "modernClaim": True,
                                "followup": second if reused == "preexisting" else None}
                with patch.object(api, "_pause", new_callable=AsyncMock):
                    self.assertEqual(await api._claim(driver), api.CLAIMED)
                self.assertEqual(primary.clicks, 1)
                self.assertEqual(second.clicks, 0)


CHROMIUM = os.environ.get("BALANCE_CHROMIUM") or shutil.which("chromium") or shutil.which("google-chrome")


@unittest.skipUnless(CHROMIUM, "Chromium is required for rendered fixtures")
class DailyCalendarDOMTests(unittest.TestCase):
    def test_today_tile_starter_sale_and_distinct_secondary_dom(self):
        fixture = r'''
const locationStub={protocol:'https:',hostname:'lonestarcasino.com',port:'',pathname:'/'};
const inspect = new Function('location','return function(){'+STATE+'};')(locationStub);
const target = document.querySelector('#fixture');
const calendar = '<div class="frame" role="dialog"><h2>Daily Rewards</h2>'+
    '<button id="today" type="button" aria-label="Collect today’s reward">TODAY</button>'+
    '<button id="two" disabled>DAY 2</button><button id="three" disabled>DAY 3</button>'+
    '<button id="wheel">SCRATCH WHEEL</button></div>';
const sale = '<div class="salePortal"><div class="sale" role="dialog" aria-label="FTD D30+ Starter Sale">'+
    '<h2>FTD D30+ Starter Sale</h2><button id="buy">$2.99</button></div>'+
    '<button id="close" type="button" aria-label="Close">×</button></div>';
const rolelessExactSale = '<div class="salePortal overlay"><div class="artwork">'+
    '<button type="button" aria-label="FTD D30+ Starter Sale Login Trigger 10/12/2026"><img alt="" draggable="false"></button>'+
    '<button id="close" type="button" aria-label="Close"></button></div></div>';
const followup = '<div class="frame" role="dialog" aria-label="Day 7 Reward"><h2>Day 7 Reward</h2>'+
    '<p>Your free reward is ready.</p><button id="second" type="button">Collect free reward</button></div>';
const record = html => {
    target.innerHTML=html;
    const state=inspect();
    return [state.dailyStage,state.claim?.id??null,state.dailySession,
        state.popup?.element?.id??null,state.followup?.id??null,state.daySevenReceipts.length];
};
const result=[
    record(calendar+sale),
    record(calendar+rolelessExactSale),
    record(calendar),
    record(calendar.replace('id="today"','id="today" disabled')),
    record(calendar.replace('Collect today’s reward','Today’s reward collected')),
    record(calendar.replace('>TODAY<','>SCRATCH WHEEL<')),
    record(calendar.replace('aria-label="Collect today’s reward"','aria-label="Collect grand prize"')),
    record(followup),
    record(followup.replace('Your free reward is ready.', 'Spin the wheel to play.')),
    record(followup.replace('Your free reward is ready.', 'Tap to scratch.')),
    record(followup.replace('Your free reward is ready.', 'Order summary.')),
    record(followup.replace('Your free reward is ready.', 'Pay $2.99.')),
    record(followup.replace('Your free reward is ready.', 'Your reward is ready.').replace('Collect free reward','Collect Day 7 Reward')),
    record(followup.replace('<h2>Day 7 Reward','<h2>Other reward').replace('aria-label="Day 7 Reward"','')),
    record('<div class="frame" role="alert">Day 7 reward successfully collected!</div>'),
    record('<div class="frame" role="alert">Day 7 wheel reward successfully collected!</div>'),
];
document.querySelector('#results').textContent=JSON.stringify(result);
'''
        with tempfile.TemporaryDirectory() as folder:
            page = Path(folder) / "calendar.html"
            page.write_text(
                '<!doctype html><meta charset=utf-8><style>'
                '.frame,.sale{position:fixed;left:90px;top:80px;width:450px;height:230px;background:#fff}'
                '.sale,.overlay{z-index:5}.overlay{position:fixed;left:90px;top:80px;width:450px;height:230px}'
                '.artwork{position:relative;width:100%;height:100%;background:#fff}'
                '#close{position:fixed;left:530px;top:70px;z-index:6}'
                '</style><div id=fixture></div><pre id=results></pre><script>const STATE='
                + json.dumps(api._STATE_SCRIPT) + ';' + fixture + '</script>', encoding="utf-8")
            result = subprocess.run(
                [CHROMIUM, "--headless", "--no-sandbox", "--disable-background-networking",
                 "--dump-dom", page.as_uri()],
                check=True, capture_output=True, text=True, timeout=45)
        match = re.search(r'<pre id="results">(.*?)</pre>', result.stdout, re.S)
        self.assertTrue(match and match[1], result.stderr)
        rows = json.loads(match[1])
        self.assertEqual(rows[:5], [
            ["none", None, False, "close", None, 0],
            ["none", None, False, "close", None, 0],
            ["ready", "today", True, None, None, 0],
            ["pending", None, True, None, None, 0],
            ["unavailable", None, True, None, None, 0],
        ])
        self.assertEqual([row[1] for row in rows[5:7]], [None, None])
        self.assertEqual([row[4] for row in rows[7:14]], ["second"] + [None] * 6)
        self.assertEqual([row[5] for row in rows[14:]], [1, 0])
