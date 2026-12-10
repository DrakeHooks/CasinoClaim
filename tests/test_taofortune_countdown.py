"""Rendered streak fixtures and the real TaoFortune claim entry point."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

from balance_gatherer import configure_claim_countdown_sink
import taofortuneAPI as api
from taofortune_countdown import TAO_COUNTDOWN_DOM, read_daily_streak_countdown

CHROMIUM = os.environ.get("BALANCE_CHROMIUM") or shutil.which("chromium")


@unittest.skipUnless(CHROMIUM, "Chromium required for rendered Tao Fortune fixtures")
class StreakDOMTests(unittest.TestCase):
    def test_scoped_ready_in_ignores_paid_deals_hidden_clones_and_wrong_days(self):
        js = r"""
const host = document.querySelector('main');
const clock = '<div class="badge"><small>Ready in:</small><output><span>05h</span> : <span>01m</span> : <span>07s</span></output></div>';
const card = (day, body, attr='') => '<div class="tile" '+attr+'><label>Day '+day+'</label><b>300,000</b>'+body+'</div>';
const claimed = card(5,'<button disabled>Claimed</button>');
const soon = card(7,'<button disabled>Soon</button>');
const paid = '<aside>10-Day Final Deal $9.99 <div>Ready in: 22:45:00</div></aside>';
const backdrop = '<div class="layer"><section><div aria-label="close">×</div><h2>Daily Streak</h2>'+
  '<p>Keep going! You’re on Day 5 — come back tomorrow for more!</p>'+paid+'<div>Day 5 / 10</div><div class="cards">';
const wrap = (cards, mask='') => '<article>Daily Drop <div>Ready in: 01:00:00</div></article>'+backdrop+cards+'</div></section></div>'+mask;
const run = (html, path='/promotions', domain='taofortune.com') => {
    host.innerHTML=html;
    return new Function('location',SCRIPT)({protocol:'https:',port:'',hostname:domain,pathname:path});
};
const valid = wrap(claimed+card(6,clock)+soon);
const cases = [
    run(valid), run(valid.replace('Ready in:', 'Ready <span>in</span>:')),
    run(valid.replace('05h</span> : <span>01m</span> : <span>07s','05:01:07')),
    run(wrap(claimed+card(6,clock,'hidden')+soon)),
    run(wrap(claimed+card(6,clock)+card(6,clock.replace('07s','08s'),'aria-hidden="true"')+soon)),
    run(wrap(claimed+card(6,clock)+card(6,clock.replace('07s','08s'))+soon)),
    run(wrap(claimed+card(6,clock+'<button>Collect</button>')+soon)),
    run(wrap(claimed+card(6,clock+'<button data-tid="dailyRewards_modal_play_collect" aria-disabled="true">Collect</button>')+soon)),
    run(wrap(claimed+card(7,clock))), run(wrap(claimed+card(6,clock+'<button>Buy now</button>'))),
    run(valid.replace('05h','00h').replace('01m','00m').replace('07s','00s')),
    run(valid.replace('01m','61m')), run(paid),
    run(valid+'/'), run(valid, '/checkout'), run(valid,'/promotions','elsewhere.test'),
    run(valid+'<div role="alert">Please verify that you are human</div>'),
    run(valid+'<div class="cover">Another overlay</div>'),
];
document.querySelector('pre').textContent=JSON.stringify(cases);
"""
        css = """<style>
.layer{position:fixed;inset:0;background:#0019;display:grid;place-items:center}
.layer section{background:#fff;padding:30px;width:650px}
.cards{display:flex;gap:8px}.tile{padding:12px;background:#ddd}.tile label,.tile b{display:block}
.cover{position:fixed;inset:0;z-index:9;background:#444}
</style>"""
        with tempfile.TemporaryDirectory() as temp:
            file = Path(temp, "tao.html")
            file.write_text("<!doctype html><meta charset='utf-8'>" + css + "<main></main><pre></pre><script>"
                            + "const SCRIPT=" + json.dumps(TAO_COUNTDOWN_DOM) + ";\n" + js + "</script>", encoding="utf-8")
            result = subprocess.run([CHROMIUM, "--headless", "--no-sandbox", "--dump-dom", file.as_uri()],
                                    check=True, capture_output=True, text=True, timeout=30)
        self.assertEqual(json.loads(re.search(r"<pre>(.*?)</pre>", result.stdout, re.S)[1]), [
            "05:01:07", "05:01:07", "05:01:07", None, "05:01:07", None, None, "05:01:07",
            None, None, None, None, None, "05:01:07", None, None, None, None,
        ])


class ClaimFlowTests(unittest.IsolatedAsyncioTestCase):
    async def test_locked_before_close_or_after_open_is_logged_to_dashboard_and_discord(self):
        for reads, expected_clicks in [(["05:01:07"], 0), ([None, "05:01:07"], 2)]:
            with self.subTest(expected_clicks=expected_clicks):
                driver, channel, sink = Mock(), AsyncMock(), Mock()
                driver.execute_script.side_effect = reads
                configure_claim_countdown_sink(sink)
                self.addCleanup(configure_claim_countdown_sink, None)
                with (patch.object(api, "checkpoint_wallet"), patch.object(api.asyncio, "sleep", new_callable=AsyncMock),
                      patch.object(api, "_wait_clickable"), patch.object(api, "_safe_click") as click,
                      patch.object(api.discord, "File"), patch.object(api.os, "remove"),
                      patch("balance_gatherer.time.time", return_value=1000)):
                    await api.claim_taofortune_bonus(None, driver, channel)
                sink.assert_called_once_with("taofortune", 19067)
                self.assertEqual(click.call_count, expected_clicks)
                channel.send.assert_awaited_once()
                self.assertEqual(channel.send.await_args.args[0],
                                 "TaoFortune Daily Bonus Unavailable.\nNext TaoFortune Bonus Available in: 05:01:07")

    async def test_postclaim_clock_does_not_change_existing_claim_flow(self):
        driver, channel = Mock(), AsyncMock()
        driver.execute_script.side_effect = [None, None, "05:01:07"]
        with (patch.object(api, "checkpoint_wallet"), patch.object(api.asyncio, "sleep", new_callable=AsyncMock),
              patch.object(api, "_wait_clickable"), patch.object(api, "_safe_click") as click,
              patch.object(api.discord, "File"), patch.object(api.os, "remove"),
              patch.object(api, "record_claim_countdown") as sink):
            await api.claim_taofortune_bonus(None, driver, channel)
        self.assertEqual([c.args[2] for c in click.call_args_list], ["popup button", "reward button", "claim button"])
        sink.assert_called_once_with("taofortune", "05:01:07")
        self.assertTrue(channel.send.await_args.args[0].startswith("TaoFortune Daily Bonus Claimed!"))

    def test_rejects_non_timer_results(self):
        for result in [None, "", "a", "00:00:00", "48:00:00", "05:80:00", {}, 123]:
            self.assertIsNone(read_daily_streak_countdown(Mock(**{"execute_script.return_value": result})))
