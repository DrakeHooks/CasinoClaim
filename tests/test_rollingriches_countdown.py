"""Rolling Riches unlock regressions; no live casino or desktop clicks."""
import ast
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from rollingriches_countdown import ROLLING_RICHES_COUNTDOWN, RichesCountdown


CHROMIUM = os.getenv("BALANCE_CHROMIUM") or shutil.which("chromium")
MODULE = Path(__file__).resolve().parents[1] / "rollingrichesAPI.py"


class RollingRichesCountdownTests(unittest.IsolatedAsyncioTestCase):
    def test_remaining_uses_elapsed_time_and_does_not_record_zero(self):
        with patch("rollingriches_countdown.time.monotonic", return_value=120.9):
            self.assertEqual(RichesCountdown(11986, True, 100).remaining(), "03:19:26")
            self.assertIsNone(RichesCountdown(20, True, 100).remaining())
            self.assertIsNone(RichesCountdown(0, True, 120).remaining())

    async def test_locked_exit_reports_without_changing_other_outcomes(self):
        # Exercise the exact production function without importing desktop-only PyAutoGUI.
        source = ast.parse(MODULE.read_text())
        names = {"_record_rr_countdown", "_report_locked_daily_bonus"}
        methods = ast.Module(body=[node for node in source.body if getattr(node, "name", "") in names],
                             type_ignores=[])
        scope = {"record_claim_countdown": Mock(), "_log": AsyncMock(),
                 "_driver_shot": AsyncMock(return_value="screenshot"), "_send_one_shot": AsyncMock()}
        exec(compile(methods, str(MODULE), "exec"), scope)
        report = scope["_report_locked_daily_bonus"]
        driver, channel = Mock(), Mock()
        self.assertFalse(await report(driver, channel, None))
        self.assertFalse(await report(driver, channel, RichesCountdown(11986, False, time.monotonic())))
        scope["_send_one_shot"].assert_not_called()
        self.assertTrue(await report(driver, channel, RichesCountdown(11986, True, time.monotonic())))
        scope["record_claim_countdown"].assert_called_once_with("rollingriches", "03:19:46")
        scope["_send_one_shot"].assert_awaited_once_with(
            channel, "[Rolling Riches] Bonus unavailable. Next bonus in: 03:19:46", "screenshot")
        scope["record_claim_countdown"].reset_mock()
        self.assertTrue(await report(driver, channel, RichesCountdown(0, True, time.monotonic())))
        scope["record_claim_countdown"].assert_not_called()

    async def test_outcome_retries_until_timer_settles(self):
        source = ast.parse(MODULE.read_text())
        methods = ast.Module(body=[node for node in source.body
            if getattr(node, "name", "") == "_read_rr_outcome_countdown"], type_ignores=[])
        fresh = RichesCountdown(5482, False, time.monotonic())
        old = RichesCountdown(12, False, time.monotonic())
        scope = dict(asyncio=SimpleNamespace(sleep=AsyncMock()),
                     _read_rr_countdown=Mock(side_effect=[None, RichesCountdown(0, True, 0), fresh]))
        exec(compile(methods, str(MODULE), "exec"), scope)
        read = scope["_read_rr_outcome_countdown"]
        self.assertIs(await read("driver", old), fresh)
        self.assertEqual(scope["asyncio"].sleep.await_count, 2)
        scope["_read_rr_countdown"].side_effect = [None] * 4
        self.assertIs(await read("driver", old), old)
        scope["_read_rr_countdown"].side_effect = [None] * 4
        self.assertIsNone(await read("driver", RichesCountdown(0, True, 0)))

    async def test_locked_screenshot_path_skips_both_claim_steps(self):
        code = ast.parse(MODULE.read_text())
        methods = ast.Module(body=[node for node in code.body if getattr(node, "name", "") in
                                   {"rolling_riches_casino", "_read_rr_outcome_countdown"}], type_ignores=[])
        wait = Mock()
        header, button = Mock(), Mock()
        wait.return_value.until.side_effect = [header, button]
        driver = Mock(current_url="https://www.rollingriches.com/lobby")
        template = Mock(return_value=(True, 1.0, None))
        report = AsyncMock(side_effect=lambda driver, channel, reading: bool(reading and reading.locked))
        # Only the locked read can stop the untouched primary and final actions.
        reading = Mock(side_effect=[RichesCountdown(120, True, time.monotonic())])
        scope = dict(
            asyncio=SimpleNamespace(Event=Mock, create_task=lambda _: AsyncMock()(), sleep=AsyncMock()),
            _popup_closer_task=Mock(), _log=AsyncMock(), read_login=Mock(return_value="tester:fixture"),
            _ensure_viewport=Mock(), _login_six_tries=AsyncMock(return_value=True), LOBBY_URL=driver.current_url,
            _close_popup=AsyncMock(), _driver_shot=AsyncMock(), checkpoint_wallet=Mock(),
            WebDriverWait=wait, EC=Mock(), By=Mock(), HEADER_RICHES_BTN="header",
            _close_rr_popup_via_cv=AsyncMock(return_value=True), _open_daily_bonus_dom_first=AsyncMock(return_value=True),
            _read_rr_countdown=reading, _report_locked_daily_bonus=report,
            XPATH_CLAIM_BTN="claim", _click_template_with_retries=template, RR_FINAL_TEMPLATE="confirm",
            _send_one_shot=AsyncMock(), _record_rr_countdown=Mock(return_value=None),
            TimeoutException=TimeoutError, traceback=__import__("traceback"),
        )
        exec(compile(methods, str(MODULE), "exec"), scope)
        channel = Mock(send=AsyncMock())
        await scope["rolling_riches_casino"](None, driver, channel)
        template.assert_not_called()
        driver.execute_script.assert_called_once_with("arguments[0].click();", header)
        scope["_send_one_shot"].assert_not_called()

        driver.execute_script.reset_mock()
        wait.return_value.until.side_effect = [header, button]
        reading.side_effect = [None, None, None, None, RichesCountdown(5482, False, time.monotonic())]
        scope["_record_rr_countdown"].return_value = "01:31:22"
        report.reset_mock()
        await scope["rolling_riches_casino"](None, driver, channel)
        self.assertEqual([call.args[-1] for call in driver.execute_script.call_args_list], [header, button])
        template.assert_called_once_with("confirm", tries=4, delay=0.9)
        self.assertEqual(scope["_send_one_shot"].await_args.args[1], "Rolling Riches Daily Bonus Claimed!")
        self.assertEqual(scope["_record_rr_countdown"].call_args.args[0].seconds, 5482)
        channel.send.assert_awaited_once_with("Next Rolling Riches Bonus Available in: 01:31:22")

    def test_dashboard_receives_an_unlock_not_an_expiry(self):
        from balance_gatherer import configure_claim_countdown_sink, record_claim_countdown
        from dashboard import Dashboard

        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {
            "DASHBOARD_PASSWORD": "fixture-only", "DASHBOARD_STATE_PATH": str(Path(folder) / "state.json"),
        }):
            dashboard = Dashboard(lambda: {}, lambda _: None, lambda _: None, catalog=[
                {"id": "rollingriches", "name": "Rolling Riches", "url": "https://rollingriches.com/lobby", "mode": "auto"},
            ])
            configure_claim_countdown_sink(dashboard.record_countdown)
            try:
                now = time.time()
                record_claim_countdown("rollingriches", "03:19:46")
                record_claim_countdown("rollingriches", "05:00:00", kind="expiry")
                row = dashboard.snapshot()["sites"][0]
                self.assertAlmostEqual(row["available_at"], now + 11986, delta=2)
                self.assertIsNone(row["reward_expires_at"])
            finally:
                configure_claim_countdown_sink(None)

    @unittest.skipUnless(CHROMIUM, "Rendered fixture requires Chromium")
    def test_sc_card_is_distinguished_from_gc_points_and_unrelated_clocks(self):
        script = r"""
const f=document.querySelector('#fixture');
const scope=new Function('location','return function(){'+SCRIPT+'};');
const scan=scope({protocol:'https:',hostname:'rollingriches.com'});
const foreign=scope({protocol:'https:',hostname:'example.com'});
const claim='<button>Claim Reward<br>Valid till: Dec 10, 2026</button>';
const card=(title,asset,timer,tail,id='',state='completed')=>
    '<div class="animated zoomIn"><div class="home-overview-box mission"><div class="mission-item-container">'+
    '<div class="mission-item-title">'+title+'</div>'+
    '<div class="mission-item-status '+state+'" id="'+id+'">'+timer+'</div>'+asset+
    '<div class="mission-item-description">Log in and unlock your daily bonus! 🎁</div>'+tail+
    '</div></div></div>';
const lightning=card('Daily Bonus','<img alt="Points">','Available in 03:19:46',claim);
const gc=card('Daily Login Bonus','<img alt="Gold Coins">','Available in 03:19:46',claim);
const progress='<div class="mission-progress">Ready later</div>';
const sc=card('Daily Bonus','<img alt="SC">','Available in 03:19:46',progress,'sc-status');
const xpath="//*[@id='sc-status']";
const result={};
f.innerHTML='<div>Next in 09:14:00</div><div>'+lightning+gc+sc+'</div>';
result.normal=scan(xpath);
result.foreign=foreign(xpath);
f.innerHTML='<div>'+lightning+gc+sc.replace('alt="SC"','')+'</div>';
result.screenshotShape=scan(xpath);
result.movedShape=scan('//*[@id="never-found"]');
f.innerHTML='<div>'+lightning+gc+'</div>';
result.onlyOtherRewards=scan("//*[contains(@class,'mission-item-status')]");
f.innerHTML='<div>'+lightning+gc+sc.replace(progress,claim)+'</div>';
result.claimable=scan(xpath);
f.innerHTML='<div>'+lightning+gc+sc.replace('03:19:46','00:00:00')+'</div>';
result.zero=scan(xpath);
f.innerHTML='<div>'+lightning+gc+sc.replace('Available in 03:19:46','Valid till 03:19:46')+'</div>';
result.expiry=scan(xpath);
f.innerHTML='<div>'+sc+'<div hidden>'+sc.replace('03:19:46','19:55:00')+'</div></div>';
result.hidden=scan(xpath);
f.innerHTML='<div>'+sc+sc.replace('03:19:46','19:55:00')+'</div>';
result.ambiguous=scan(xpath);
const liveCard=(title,tail,clock='01:31:22',asset='')=>
    '<article><h3>'+title+'</h3><div><span>AVAILABLE IN</span> <b>'+clock+'</b></div>'+asset+tail+'</article>';
const pointsLive=liveCard('Daily Bonus',claim);
const gcLive=liveCard('Daily Login Bonus',claim);
const scLive=liveCard('Daily Bonus','<div role="progressbar"></div>');
f.innerHTML='<div role="dialog"><div>'+pointsLive+gcLive+scLive+'</div></div>';
result.liveScreenshot=scan('//*[@id="changed"]');
f.innerHTML='<div role="dialog"><div>'+pointsLive+gcLive+scLive.replace('01:31:22','03:20:12')+'</div></div>';
result.differentClocks=scan(xpath);
f.innerHTML='<div role="dialog"><div>'+liveCard('Daily Bonus','', '01:31:22', '<img src="coin_sc.webp">')+'</div></div>';
result.movedExplicit=scan(xpath);
f.innerHTML='<div role="dialog">'+scLive+'</div><div hidden>'+pointsLive+gcLive+'</div>';
result.hiddenNeighbors=scan(xpath);
document.querySelector('#result').textContent=JSON.stringify(result);
"""
        with tempfile.TemporaryDirectory() as directory:
            page = Path(directory) / "daily-bonus.html"
            page.write_text('<!doctype html><meta charset=utf-8><div id="fixture"></div><pre id="result"></pre>'
                            '<script>const SCRIPT=' + json.dumps(ROLLING_RICHES_COUNTDOWN) + ';'
                            + script + '</script>', encoding="utf-8")
            output = subprocess.run([CHROMIUM, "--headless", "--no-sandbox", "--dump-dom", page.as_uri()],
                                    check=True, capture_output=True, text=True, timeout=30).stdout
        result = json.loads(re.search(r'<pre id="result">(.*?)</pre>', output, re.S)[1])
        expected = {"seconds": 11986, "locked": True}
        self.assertEqual(result["normal"], expected)
        self.assertEqual(result["screenshotShape"], expected)
        self.assertEqual(result["movedShape"], expected)
        self.assertEqual(result["claimable"], {"seconds": 11986, "locked": False})
        self.assertEqual(result["zero"], {"seconds": 0, "locked": True})
        self.assertEqual(result["hidden"], expected)
        self.assertEqual(result["liveScreenshot"], {"seconds": 5482, "locked": False})
        self.assertEqual(result["movedExplicit"], {"seconds": 5482, "locked": True})
        for key in ("foreign", "onlyOtherRewards", "expiry", "ambiguous", "differentClocks", "hiddenNeighbors"):
            self.assertIsNone(result[key])
