"""Funrize regressions for delayed hydration and the post-result dashboard handoff."""
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

import balance_gatherer as wallets
import funrizeAPI as api
from funrize_surfaces import FUNRIZE_SURFACE, pick_funrize_timer


class FunrizeHandoffTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.sink = Mock()
        wallets.configure_claim_countdown_sink(self.sink)
        self.addCleanup(wallets.configure_claim_countdown_sink, None)

    async def test_timer_reaches_dashboard_even_if_discord_send_fails(self):
        channel = Mock(send=AsyncMock(side_effect=RuntimeError("unavailable")))
        with patch.object(wallets.time, "time", return_value=100):
            with self.assertRaises(RuntimeError):
                await api._send_countdown(channel, "03:50:29")
        self.sink.assert_called_once_with("funrize", 13929)

    async def test_timed_card_survives_missing_legacy_open_control(self):
        view = Mock(current_url=api.STORE_URL)
        channel = Mock(send=AsyncMock())
        with (patch.object(api.asyncio, "sleep", new_callable=AsyncMock),
              patch.object(api, "_report_access_stop", new_callable=AsyncMock, return_value=False),
              patch.object(api, "_surface", side_effect=lambda _, mode: {"state":"locked" if mode == "open" else "clear"}),
              patch.object(api, "read_funrize_page_countdown", side_effect=["03:50:29", None, None, None]),
              patch.object(api, "read_funrize_modal_countdown", return_value=None),
              patch.object(wallets.time, "time", return_value=100),
              patch.object(api.time, "monotonic", return_value=100),
              patch.object(api, "funrize_casino", new_callable=AsyncMock) as login):
            await api.funrize_flow(None, view, channel)
        login.assert_not_called()
        self.assertEqual([c.args[0] for c in channel.send.await_args_list],
                         ["Funrize Daily Bonus Unavailable.", "Next Funrize Bonus Available in: 03:50:29"])
        self.sink.assert_called_once_with("funrize", 13929)

    async def test_prior_countdown_never_reports_on_new_protected_page(self):
        channel = Mock(send=AsyncMock())
        with patch.object(api, "_surface", return_value={"state":"protected"}):
            self.assertFalse(await api._report_countdown(Mock(), channel, prior=("01:00:00", 100)))
        channel.send.assert_not_awaited()
        self.sink.assert_not_called()

    def test_waits_for_hydrated_wallet_and_does_not_commit_overlay_snapshot(self):
        driver = Mock()
        ready = {"state": "ready", "saw": True, "value": .52}
        overlay = {"state": "overlay"}
        driver.execute_script.side_effect = [
            {"state":"no-session"}, {"state":"ready","value":None}, overlay,
            ready, overlay, ready, ready,
        ]
        self.assertEqual(wallets._read_funrize_wallet(driver, pause=lambda _: None), (.52, "ready"))
        self.assertEqual(driver.execute_script.call_count, 7)


CHROMIUM = os.environ.get("BALANCE_CHROMIUM") or shutil.which("chromium")


@unittest.skipUnless(CHROMIUM, "Chromium is required for rendered Funrize fixtures")
class FunrizeNewLayoutTests(unittest.TestCase):
    def test_exact_timer_and_wallet_when_spa_moves_chrome_into_main(self):
        fixture = r"""
const target=document.querySelector('#fixture');
const chrome='<div class="top-fixed"><header><div class="balance-tabs"><div class="balance-tab active">'+
  '<div class="sweeps-stakes"><div><img alt="entries"><span data-tid="entries-coins">'+
  '<span>0.52</span></span></div></div></div><div class="balance-tab"><img alt="coins">9,000</div>'+
  '</div></header></div>';
const renamed='<header><div><button><img alt="entries"><span>0.52</span></button>'+
  '<button><img alt="coins">9,000</button></div></header>';
const daily='<div class="card card-dailyLogin"><div class="card-head">'+
  '<div class="promo-timer"><span>Next in</span><span class="date-text"><span>03</span><span>h</span>'+
  '<span>50</span><span>m</span><span>29</span><span>s</span></span><span>Today 0.30</span></div></div>'+
  '<h3>Login Reward Available Daily</h3></div>';
const scratch='<section><h2>Scratch Mania</h2><div class="promo-timer">Ends in 2d</div></section>';
const promo='<div role="dialog"><h2>Special offer</h2><button>Buy $5.00</button></div>';
const identity='<div role="dialog"><h2>Verify your identity</h2></div>';
const unknown='<div role="dialog"><h2>Account notice</h2></div>';
function scan(html, action, pathname='/promotions') {
  target.innerHTML=html;
  return new Function('location','return function(){'+SCRIPT+'};')(
      {protocol:'https:',hostname:'funrize.com',port:'',pathname})(action);
}
document.querySelector('#result').textContent=JSON.stringify([
  scan('<main>'+chrome+scratch+daily+'</main>', 'wallet', '/en/lobby'),
  scan(renamed+'<main>'+daily+'</main>', 'wallet'),
  scan('<main inert>'+chrome+daily+'</main>'+promo, 'page'),
  scan('<main>'+chrome+daily+'</main>'+identity, 'wallet', '/en/lobby'),
  scan('<main inert>'+chrome+daily+'</main>'+identity, 'page'),
  scan('<main inert>'+chrome+daily+'</main>'+unknown, 'wallet'),
  scan('<main>'+chrome+daily+'</main>', 'wallet', '/checkout'),
]);
"""
        with tempfile.TemporaryDirectory() as folder:
            page = Path(folder) / "funrize.html"
            page.write_text(
                '<!doctype html><meta charset=utf-8><style>img{width:20px;height:20px}'
                '[role=dialog]{position:fixed;inset:50px;background:white;z-index:5}</style>'
                '<div id=fixture></div><pre id=result></pre><script>const SCRIPT='
                + json.dumps(FUNRIZE_SURFACE) + ';' + fixture + '</script>', encoding="utf-8")
            result = subprocess.run([CHROMIUM, "--headless", "--no-sandbox", "--dump-dom", page.as_uri()],
                                    check=True, capture_output=True, text=True, timeout=30)
        rows = json.loads(re.search(r'<pre id="result">(.*?)</pre>', result.stdout, re.S)[1])
        self.assertEqual([r.get("value") for r in rows[:2]], [.52, .52])
        self.assertEqual(pick_funrize_timer(rows[2].get("timers")), "03:50:29")
        self.assertEqual([r["state"] for r in rows[3:]], ["protected", "protected", "overlay", "protected"])
