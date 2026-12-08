"""Dara free daily reward, protected boundaries, and dashboard integration."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import balance_gatherer as wallet
import daraAPI as api
from dara_surfaces import DARA_DOM, pick_dara_countdown
from dashboard.bot_bridge import countdown_event
from dashboard.catalog import CATALOG


class DaraIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_running_entry_reports_claim_timer_then_scans_its_own_window(self):
        driver = Mock(current_url=api.SITE_URL, get_screenshot_as_png=Mock(return_value=b"\x89PNG\r\n\x1a\nfixture"))
        channel = SimpleNamespace(send=AsyncMock())
        trace = []
        wallet_sink = Mock(side_effect=lambda *a, **k: trace.append("balance"))
        wallet.configure_balance_gatherer(CATALOG, wallet_sink)
        self.addCleanup(wallet.configure_balance_gatherer, [], None)
        channel.send.side_effect = lambda message, **_: trace.append(message)
        collect = Mock()
        collect.click.side_effect = lambda: trace.append("collect")

        def scripts(script, *args):
            if script == wallet._POST_CLAIM_VIEW:
                return {"ready": True, "account": True, "move": False}
            self.assertEqual(script, DARA_DOM)
            if args[-1] == "wallet":
                self.assertIn("Next Dara Bonus Available in: 23:59:57", trace)
                return {"stage": "ready", "values": {"balance": 3.85, "redeemable": 1.2}}
            if "collect" not in trace:
                return {"stage": "ready", "signed": True, "collect": collect,
                        "timers": [{"text": "3h", "rank": 3}]}
            return {"stage": "ready", "signed": True, "receipts": ["daily reward claimed"],
                    "timers": [{"text": "23:59:57", "rank": 4}]}

        driver.execute_script.side_effect = scripts
        with (patch.dict(os.environ, {"DARA": "person@example.test:a:b"}),
              patch.object(api, "SB", return_value=nullcontext(SimpleNamespace(driver=driver))),
              patch.object(api, "observe_site_access", return_value=None),
              patch.object(api.asyncio, "sleep", new_callable=AsyncMock)):
            await api.dara_uc(None, channel)

        self.assertEqual(trace, ["Launching **Dara**…", "collect", api.CLAIMED,
                                 "Next Dara Bonus Available in: 23:59:57", "balance"])
        wallet_sink.assert_called_once_with("dara", balance=3.85, redeemable=1.2)
        self.assertEqual(countdown_event(trace[-2], 100), ("dara", 86497))

    async def test_one_native_claim_without_receipt_stays_unverified(self):
        collect = Mock()
        with (patch.object(api, "_observe", return_value={"stage":"ready", "collect":collect}),
              patch.object(api.asyncio, "sleep", new_callable=AsyncMock)):
            self.assertEqual(await api._claim(Mock()), (api.UNVERIFIED, None))
        collect.click.assert_called_once()

    async def test_access_check_after_claim_stops_without_retries(self):
        collect = Mock()
        with (patch.object(api, "_observe", side_effect=[
                {"stage":"ready", "collect":collect}, {"stage":"protected", "status":api.BLOCKED}]),
              patch.object(api.asyncio, "sleep", new_callable=AsyncMock)):
            self.assertEqual(await api._claim(Mock()), (api.BLOCKED, None))
        collect.click.assert_called_once()

    def test_wallet_closes_only_receipt_then_uses_one_known_currency_switch(self):
        driver, close, toggle = Mock(), Mock(), Mock()
        driver.execute_script.side_effect = [
            {"stage":"ready", "values":{}, "closeReceipt":close},
            {"stage":"ready", "values":{}, "toggle":toggle},
            {"stage":"ready", "values":{"balance":0.75}},
            {"stage":"ready", "values":{"balance":0.75}},
        ]
        self.assertEqual(wallet._read_dara_wallet(driver, pause=lambda _:None), ({"balance":0.75}, "ready"))
        close.click.assert_called_once()
        toggle.click.assert_called_once()

    def test_next_time_is_scoped_and_not_synthesized(self):
        now = datetime(2026, 12, 8, 1, tzinfo=timezone.utc)
        self.assertEqual(pick_dara_countdown(
            [{"rank": 4, "text": "Next in", "end": "2026-12-08T03:12:59Z"}], now=now), "02:12:59")
        self.assertIsNone(pick_dara_countdown([{"rank":3,"text":"12:09"}]))
        self.assertIsNone(pick_dara_countdown([{"rank":3,"text":"1h"},{"rank":3,"text":"2h"}]))


CHROMIUM = os.environ.get("BALANCE_CHROMIUM") or shutil.which("chromium")


@unittest.skipUnless(CHROMIUM, "Chromium required for Dara DOM fixtures")
class DaraDOMTests(unittest.TestCase):
    def test_detects_wallet_login_free_wheel_timer_and_transaction_boundaries(self):
        fixture = r"""
const root=document.querySelector('#fixture');
const header='<header><button aria-label="My Account">Account</button>'+
  '<output aria-label="Special Coins Balance">3.85</output>'+
  '<output aria-label="Redeemable SC Balance">1.20</output><output data-currency="gc">999999</output></header>';
const wheel='<div role="dialog" aria-label="Daily Bonus"><h2>Daily Bonus</h2>'+
  '<p>Free daily spin</p><button id=spin class=btn-rotate>Spin</button></div>';
const locked=wheel.replace('<button id=spin class=btn-rotate>Spin</button>',
  '<p>Already collected</p><p>Next reward in <span role="timer">03h 12m 59s</span></p>');
const promo='<div id=promo role=dialog><h2>Special offer</h2><button>Buy $4.99</button>'+
  '<button id=close aria-label="Close offer">×</button></div>';
const liveWallet='<div class="header-content"><div class="header-switch">'+
    '<div class="header-coin"><img alt="GC"><div class="coin-amount"></div></div>'+
    '<div class="header-coin focus"><img alt="SC-select"><div class="coin-amount">3.85</div></div></div>'+
    '<div class="assets-popup"><div class="assets-item"><h4>Redeemable Balance</h4>'+
    '<p class="scoin"><img alt="SC coin">1.20</p></div><div class="assets-item"><h4>Unplayed Balance</h4>'+
    '<p class="scoin"><img alt="SC coin">2.65</p></div></div></div>';
const liveWheel='<div class="popup-wrap daily-wheel"><div class="popup-header">'+
    'Spin the Bronze Wheel each day to collect free coins!</div><div>Player won 10.99 SC</div>'+
    '<button id=actual-spin class=btn-rotate>SPIN &amp; WIN</button></div>';
const liveReceipt='<div class="popup-wrap award-popup"><div class="award-title">DAILY BONUS</div>'+
    '<div class="award-content"><img alt="SC coin">0.25</div><button class="btn-cancel" id=receipt-close>Close</button></div>';
const login='<main><form method=post><h1>Sign in</h1><input id=email autocomplete=username>'+
  '<input id=password type=password><button id=submit disabled>Log in</button></form></main>';
function scan(html,mode='flow',path='/lobby',host='daracasino.com'){
    root.innerHTML=html;
    const run=new Function('location','return function(){'+SCRIPT+'};');
    const location={hostname:host,pathname:path,protocol:'https:',port:'',origin:'https://'+host,href:'https://'+host+path};
    return JSON.parse(JSON.stringify(run(location)(host,mode), (_,v)=>v instanceof Element ? v.id : v));
}
const rows=[
  scan(header+wheel),
  scan(header+locked),
  scan(header+wheel.replace('Free daily spin','Costs 1 SC to spin')),
  scan(header+'<main><button id=game class=btn-rotate>Spin</button></main>'),
  scan(header+wheel+promo),
  scan(header+wheel+promo.replace('Special offer','Verify your location')),
  scan(header,'wallet'), scan(header+promo,'wallet'),
  scan(login,'flow','/en/Login'),
  scan(login.replace('method=post','action="https://elsewhere.test/" method=post'),'flow','/login'),
  scan(header+wheel,'flow','/play/slots'),
  scan(header+wheel,'flow','/lobby','daracasino.com.example.test'),
  scan(header.replace('3.85','8.25')+'<header><output aria-label="SC Balance">3.85</output></header>','wallet'),
  scan(liveWallet+liveWheel),
  scan(liveWallet+liveWheel.replace('popup-wrap daily-wheel','popup-wrap daily-wheel pay')),
  scan(liveWallet+liveReceipt),
  scan(liveWallet+liveReceipt,'wallet'),
  scan(liveReceipt,'wallet'),
  scan(login.replace('<form method=post>','<div class="login-box">').replace('</form>','</div>'),'flow','/en/Login'),
];
document.querySelector('pre').textContent=JSON.stringify(rows);
"""
        with tempfile.TemporaryDirectory() as d:
            page = Path(d) / "dara.html"
            page.write_text('<!doctype html><meta charset=utf-8><style>[role=dialog],.popup-wrap{position:fixed;'
                            'top:80px;left:80px;width:460px;height:245px;padding:20px;background:white}#promo{z-index:2}'
                            '</style><div id=fixture></div><pre id=result></pre><script>const SCRIPT='
                            + json.dumps(DARA_DOM) + ';' + fixture + '</script>', encoding="utf-8")
            run = subprocess.run([CHROMIUM, "--headless", "--no-sandbox", "--dump-dom", page.as_uri()],
                                 check=True, capture_output=True, text=True, timeout=30)
        match = re.search(r'<pre id="result">(.*?)</pre>', run.stdout, re.S)
        self.assertTrue(match and match[1], run.stderr)
        rows = json.loads(match[1])
        self.assertEqual(rows[0]["collect"], "spin")
        self.assertTrue(rows[1]["ended"])
        self.assertEqual(pick_dara_countdown(rows[1]["timers"]), "03:12:59")
        self.assertIsNone(rows[2]["collect"])
        self.assertIsNone(rows[3]["collect"])
        self.assertEqual(rows[4]["close"], "close")
        self.assertEqual(rows[5]["stage"], "protected")
        self.assertEqual(rows[6]["values"], {"balance":3.85,"redeemable":1.2})
        self.assertEqual(rows[7]["stage"], "overlay")
        self.assertEqual(rows[8]["form"], {"email":"email","password":"password","submit":"submit"})
        self.assertIsNone(rows[9]["form"])
        self.assertEqual([r["stage"] for r in rows[10:12]], ["off-route", "off-route"])
        self.assertEqual(rows[12]["conflicts"], ["balance"])
        self.assertEqual(rows[13]["collect"], "actual-spin")
        self.assertIsNone(rows[14]["collect"])
        self.assertEqual(len(rows[15]["receipts"]), 1)
        self.assertEqual(rows[16]["values"], {"balance":3.85,"redeemable":1.2})
        self.assertEqual(rows[17]["closeReceipt"], "receipt-close")
        self.assertEqual(rows[18]["form"]["submit"], "submit")
