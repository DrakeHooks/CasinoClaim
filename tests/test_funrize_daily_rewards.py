"""Screenshot-shaped Funrize daily-reward acceptance tests; no live account."""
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

CHROMIUM = os.environ.get("BALANCE_CHROMIUM") or shutil.which("chromium")


@unittest.skipUnless(CHROMIUM, "Rendered fixtures require Chromium")
class FunrizeDailyRewardsDOM(unittest.TestCase):
    def test_locked_streak_without_a_text_heading_or_today_marker(self):
        script = r"""
const f=document.querySelector('#fixture');
const tile=(n,body)=>'<article><span>Day '+n+'</span>'+body+'</article>';
const clock='<section><strong>Unlocks in:</strong><output><span>0</span><span>2</span>'+
    '<span>H</span><span>3</span><span>2</span><span>M</span><span>1</span><span>6</span><span>S</span></output></section>';
const popup='<section class="panel"><img alt="" src="art.png"><p>Log in daily — get guaranteed free rewards</p>'+
    '<div class="grid">'+[1,2,3].map(n=>tile(n,'<b>Claimed</b>')).join('')+tile(4,clock)+
    tile(5,'<b>Secret Box</b>')+tile(6,'<b>7</b>')+tile(7,'<b>10 Free Plays</b>')+
    '</div><button>BACK TO THE GAME</button></section>';
const scan=(html,action='streak')=>{
    f.innerHTML='<main><p>Adventure Map</p><div>Unlocks in: 09 H 35 M 15 S</div></main>'+html;
    return new Function('location','return function(){'+SCRIPT+'};')(
      {protocol:'https:',port:'',hostname:'funrize.com',pathname:'/lobby'})(action);
};
const fixtureDaySix='<div role="dialog" class="panel"><img alt="Daily Rewards">'+
        '<div class="decorative">Log in daily — get guaranteed free rewards</div><div class="grid">'+
        [1,2,3,4,5].map(n=>tile(n,'<b class="decorative">Claimed</b>')).join('')+
        tile(6,'<div class="decorative"><span>Unlocks</span> <span>in:</span><output>10 H 30 M 22 S</output></div><span>7</span>')+
        tile(7,'<b>10 Free Plays</b>')+'</div><button>BACK TO THE GAME</button></div>';
document.querySelector('#result').textContent=JSON.stringify({
    oldClaim:scan(popup,'claim'), locked:scan(popup),
    active:scan(popup.replace('</button>','</button><button>Collect</button>')),
    hidden:scan(popup.replace(clock,'<div hidden>'+clock+'</div>')),
    competing:scan(popup.replace('</output>','</output><b>Unlocks in: 09:12:14</b>')),
    guarded:scan(popup+'<div role="dialog"><h1>Verify your identity</h1></div>'),
    obscured:scan(popup+'<div style="position:fixed;inset:0;z-index:99;background:black"></div>'),
    marketing:scan(popup.replace('guaranteed free rewards','premium rewards')),
    daySix:scan(fixtureDaySix),
    daySixPanel:scan(fixtureDaySix, 'popup'),
    daySixObscured:scan(fixtureDaySix+'<div style="position:fixed;inset:0;z-index:99;background:black"></div>'),
    safeNotice:scan('<div class="panel" role="dialog"><h2>What’s new</h2><p>We redesigned the lobby</p>'+
        '<button aria-label="Dismiss announcement">×</button></div>', 'popup'),
    deceptive:scan('<div class="panel" role="dialog"><h2>Account notice</h2><span>Special offer</span>'+
        '<button aria-label="Close">×</button></div>', 'popup'),
});
"""
        with tempfile.TemporaryDirectory() as folder:
            page = Path(folder) / "streak.html"
            page.write_text(
                '<!doctype html><meta charset=utf-8><style>.panel{position:fixed;top:10%;left:22%;width:54%;'
                'background:#682891;color:white;padding:25px}.grid{display:grid;grid-template-columns:repeat(3,1fr);gap:12px}'
                'article{height:72px}.grid output{display:block}.grid output span{display:inline-block}'
                '.decorative,[role=dialog] article > span:first-child{pointer-events:none}</style>'
                '<div id=fixture></div><pre id=result></pre><script>const SCRIPT='
                + json.dumps(FUNRIZE_SURFACE) + ';' + script + '</script>', encoding="utf-8")
            output = subprocess.run([CHROMIUM, "--headless", "--no-sandbox", "--dump-dom", page.as_uri()],
                                    check=True, capture_output=True, text=True, timeout=30)
        values = json.loads(re.search(r'<pre id="result">(.*?)</pre>', output.stdout, re.S)[1])
        self.assertIn(values["oldClaim"]["state"], {"idle", "overlay", "pending"})
        self.assertEqual(values["locked"]["state"], "locked")
        self.assertEqual(pick_funrize_timer(values["locked"]["timers"]), "02:32:16")
        self.assertEqual(values["guarded"]["state"], "protected")
        self.assertEqual(pick_funrize_timer(values["daySix"].get("timers")), "10:30:22")
        self.assertEqual(values["daySixPanel"]["state"], "daily")
        self.assertIsNone(values["daySixPanel"].get("element"))
        self.assertIsNone(pick_funrize_timer(values["daySixObscured"].get("timers")))
        self.assertEqual(values["safeNotice"]["state"], "promotion")
        self.assertIsNotNone(values["safeNotice"].get("element"))
        self.assertEqual(values["deceptive"]["state"], "overlay")
        for key in ("active", "hidden", "competing", "obscured", "marketing"):
            self.assertIsNone(pick_funrize_timer(values[key].get("timers")), key)

    def test_tomorrows_secret_reward_timer_ignores_promotion_footer(self):
        script = r"""
const f=document.querySelector('#fixture');
const modal='<dialog open><section><h2>Your reward</h2><p>5 FP in an arcade game</p>'+
    '<button>PLAY NOW</button><div><strong>Come back in:</strong><output>'+
    '<span>21 H</span><span>21 M</span><span>44 S</span></output></div>'+
    '<p>to claim tomorrow’s secret reward</p></section>'+
    '<footer><p>Special offer for you</p><p>Come back in 2 H 35 M 15 S</p><button>$9.99</button></footer></dialog>';
const scan=html=>{
    f.innerHTML='<main><h2>Login Reward</h2><span>Vanish in 21 H 21 M 43 S</span></main>'+html;
    return new Function('location','return function(){'+SCRIPT+'};')(
        {protocol:'https:',port:'',hostname:'funrize.com',pathname:'/promotions'})('streak');
};
document.querySelector('#result').textContent=JSON.stringify([
    scan(modal), scan(modal.replace('<strong>','<strong hidden>')),
    scan(modal.replace('tomorrow’s secret reward','the special offer')),
    scan(modal.replace('>PLAY NOW','>COLLECT')),
    scan(modal.replace('</output>', '</output><span>Come back in 23:21:44</span>')),
    scan(modal+'<h1>Verify your identity</h1>'),
]);
"""
        with tempfile.TemporaryDirectory() as folder:
            page = Path(folder) / "tomorrow.html"
            page.write_text(
                '<!doctype html><meta charset=utf-8><style>dialog{top:20px}output span{display:inline-block}</style>'
                '<div id=fixture></div><pre id=result></pre><script>const SCRIPT='
                + json.dumps(FUNRIZE_SURFACE) + ';' + script + '</script>', encoding="utf-8")
            result = subprocess.run([CHROMIUM,"--headless","--no-sandbox","--dump-dom",page.as_uri()],
                                    capture_output=True, text=True, check=True, timeout=30)
        rows = json.loads(re.search(r'<pre id="result">(.*?)</pre>', result.stdout, re.S)[1])
        self.assertEqual(rows[0]["source"], "tomorrow")
        self.assertEqual(pick_funrize_timer(rows[0]["timers"]), "21:21:44")
        self.assertEqual(rows[-1]["state"], "protected")
        for row in rows[1:]:
            self.assertIsNone(pick_funrize_timer(row.get("timers")))

    def test_screenshot_overlay_claim_candidate_today_proof_and_wallet(self):
        template = r"""
const target=document.querySelector('#fixture');
const overlay='<div class="fixed-dim"><div class="changed-class"><button aria-label="Close">×</button>'+
  '<div>DAILY REWARDS</div><p>Log in daily — get guaranteed free rewards</p>'+
  '<div class="tile-grid"><div><span>Day 1</span><small>Claimed</small></div>'+
  '<div><span>Today</span><span>3 FP</span></div><div><span>Day 3</span><span>4 FP</span></div></div>'+
  '<button id="collect" type="button">COLLECT</button></div></div>';
const content='<header inert><div class="balance-tabs"><div class="sweeps-stakes">'+
  '<img alt="entries"><span data-tid="entries-coins"><span>0.52</span></span>'+
  '</div></div></header><main><button id="fake">Collect</button><p>Scratch Mania</p></main>';
const scan=(html,action='claim',pathname='/promotions')=>{
  target.innerHTML=html;
  const result=new Function('location','return function(){'+SCRIPT+'};')(
    {protocol:'https:',port:'',hostname:'funrize.com',pathname})(action);
  if(result.element)result.element=result.element.id;
  return result;
};
const withFooter=overlay.replace('class="changed-class"','class="changed-class modal"')
    .replace('<button id="collect" type="button">COLLECT</button>',
             '<footer class="popup"><button id="collect" type="button">COLLECT</button></footer>');
const lock='<div class="whatever"><strong>Unlocks in:</strong><output>'+
  '<span>02 H</span><span>32 M</span><span>18 S</span></output></div>';
const timerOverlay=overlay.replace('<span>Today</span><span>3 FP</span>', '<span>Day 4</span>'+lock)
  .replace('<button id="collect" type="button">COLLECT</button>','<button>BACK TO THE GAME</button>');
document.querySelector('#result').textContent=JSON.stringify([
  scan(content+overlay), scan(content+overlay,'popup'), scan(content+overlay,'wallet'),
  scan(content+overlay.replace('id="collect"','id="collect" disabled').replace('>Claimed</small>','>Already claimed</small>')),
  scan(content+overlay.replace('<span>3 FP</span>','<span>3 FP</span><small>Claimed</small>')),
  scan(content+overlay.replace('COLLECT</button>','COLLECT</button><button>Collect</button>')),
  scan(content), scan(content+'<div role=status>Daily reward claimed successfully!</div>'),
  scan(content+overlay+'<div role="dialog"><h2>Verify your identity</h2></div>'),
  scan(content+overlay.replace('DAILY REWARDS','Buy coins').replace('guaranteed free rewards','exclusive package')),
  scan(content+overlay.replace('<div>DAILY REWARDS</div>','<img alt="" src="unknown-art.svg">'),'claim','/'),
  scan(content+overlay.replace('<div>DAILY REWARDS</div>','<img alt="" src="unknown-art.svg">'),'claim','/en/lobby/'),
  scan(content+overlay.replace('<div>DAILY REWARDS</div>','<img alt="" src="unknown-art.svg">')
    .replace('<button id="collect" type="button">COLLECT</button>','<div id="collect" role="button" tabindex="0">COLLECT</div>'),'claim','/'),
  scan(content+overlay.replace('guaranteed free rewards','exclusive package'),'claim','/'),
  scan(content+overlay,'claim','/checkout'),
  scan(content+'<div role=status>You’ve collected your daily rewards!</div>','claim','/'),
  scan(content+withFooter,'claim','/en-US/rewards'),
  scan(content+withFooter.replace('</footer>','</footer><h2>Verify your identity</h2>'),'claim','/en-US/rewards'),
  scan(content+withFooter,'evidence','/en-US/rewards'),
  scan(content+withFooter,'evidence','/checkout'),
  scan(content+timerOverlay,'modal','/'),
  scan(content+timerOverlay.replace('whatever','whatever popup'),'modal','/'),
  scan(content+timerOverlay.replace('DAILY REWARDS', 'Flash Sale').replace('guaranteed free rewards','exclusive package'),'modal','/'),
  scan(content+timerOverlay.replace('class="whatever"','class="whatever" hidden'),'modal','/'),
  scan(content+timerOverlay+'<div role="dialog"><h2>Verify your identity</h2></div>','modal','/'),
]);
"""
        with tempfile.TemporaryDirectory() as folder:
            page = Path(folder) / "funrize.html"
            page.write_text(
                '<!doctype html><meta charset=utf-8><style>.fixed-dim{position:fixed;inset:0;z-index:5}'
                '.changed-class{position:absolute;left:30%;top:20%;width:300px;padding:32px;background:white}'
                '.tile-grid{display:flex;gap:10px}.tile-grid span,.tile-grid small{display:block}'
                'img{width:20px;height:20px}</style><div id=fixture></div><pre id=result></pre>'
                '<script>const SCRIPT=' + json.dumps(FUNRIZE_SURFACE) + ';' + template + '</script>',
                encoding="utf-8")
            result = subprocess.run([CHROMIUM,"--headless","--no-sandbox","--dump-dom",page.as_uri()],
                                    capture_output=True, text=True, check=True, timeout=30)
        match = re.search(r'<pre id="result">(.*?)</pre>',result.stdout,re.S)
        self.assertTrue(match and match[1], result.stderr)
        rows = json.loads(match[1])
        self.assertEqual([row["state"] for row in rows],
                         ["collect","daily","ready","pending","claimed","ambiguous","idle","idle","protected","idle",
                          "collect","collect","collect","idle","protected","idle","collect","protected","safe","protected",
                          "ready","ready","ready","ready","protected"])
        self.assertEqual(rows[0]["element"], "collect")
        self.assertEqual(rows[0]["receipts"], [])
        self.assertEqual(rows[2]["value"], .52)
        self.assertEqual(rows[7]["receipts"], ["Daily reward claimed successfully!"])
        self.assertEqual(rows[15]["receipts"], ["You’ve collected your daily rewards!"])
        self.assertEqual([rows[i]["element"] for i in (10,11,12)], ["collect"] * 3)
        for row in rows[20:22]:
            self.assertEqual(pick_funrize_timer(row["timers"]), "02:32:18")
            self.assertTrue(any(timer.get("popupUnlock") for timer in row["timers"]))
        for row in rows[22:]:
            self.assertIsNone(pick_funrize_timer(row.get("timers")))


class FunrizeDailyRewardsRun(unittest.IsolatedAsyncioTestCase):
    async def run_scenario(self, verified, *, popup_only=False):
        trace = []
        driver = Mock()
        channel = Mock(send=AsyncMock())
        button = Mock()
        countdown_reads = 0
        pressed = False

        def click():
            nonlocal pressed
            self.assertFalse(pressed)
            trace.append("click")
            pressed = True

        def execute(script, *args):
            nonlocal countdown_reads
            if script == wallets._POST_CLAIM_VIEW:
                return {"account":True}
            if script != FUNRIZE_SURFACE:
                return {"title":"Funrize","body":""}
            if args == ("funrize.com","wallet"):
                self.assertIn("timer",trace)
                return {"state":"ready","value":.52}
            action = args[0]
            if action == "claim":
                if pressed:
                    return {"state":"claimed" if verified else "idle","receipts":[]}
                return {"state":"collect","element":button,"receipts":[],"candidates":1}
            if action == "popup":
                return {"state":"daily" if not pressed or verified else "clear"}
            if popup_only:
                timers = [{"rank":18,"text":"Unlocks in: 02 H 32 M 18 S", "popupUnlock":True}]
                return {"state":"ready","timers":timers if action == "modal" and not pressed else []}
            if action == "page" and pressed:
                countdown_reads += 1
                return {"state":"ready","timers":[{"rank":5,"text":"03:50:29"}]}
            return {"state":"ready","timers":[]}

        async def send(message, **kwargs):
            trace.append(message)

        async def unverified(*_):
            trace.append("unverified")

        def timer(site, value, *, kind="unlock"):
            if kind == "expiry":
                self.assertIsNone(value)
                return
            trace.append("timer")

        def balance(site, **values):
            self.assertEqual((site,values),("funrize",{"balance":.52}))
            trace.append("wallet")

        button.click.side_effect = click
        driver.current_url = api.SITE_URL
        driver.get.side_effect = lambda url: setattr(driver, "current_url", url)
        driver.execute_script.side_effect = execute
        channel.send.side_effect = send
        wallets.configure_balance_gatherer(
            [{"id":"funrize","url":"https://funrize.com/","mode":"auto"}],balance)
        self.addCleanup(wallets.configure_balance_gatherer,[],None)
        with (patch.object(api.asyncio,"sleep",new_callable=AsyncMock),
              patch.object(api,"send_screenshot",new_callable=AsyncMock),
              patch.object(api,"_send_unverified",side_effect=unverified),
              patch.object(api,"record_claim_countdown",side_effect=timer),
              patch.object(api.time, "monotonic", return_value=42)):
            with wallets.shared_balance_run("funrize",driver):
                await api.funrize_flow(None,driver,channel)
        if verified or popup_only:
            driver.get.assert_not_called()
            self.assertEqual(countdown_reads, 0 if popup_only else 1)
        else:
            driver.get.assert_called_once_with(api.STORE_URL)
            self.assertGreaterEqual(countdown_reads, 1)
        countdown = "02:32:18" if popup_only else "03:50:29"
        self.assertEqual(trace,["click","Funrize Daily Bonus Claimed!" if verified else "unverified",
                                "timer",f"Next Funrize Bonus Available in: {countdown}","wallet"])

    async def test_visible_locked_popup_reports_unavailable_not_unverified(self):
        driver = Mock(current_url=api.SITE_URL)
        channel = Mock(send=AsyncMock())
        fixtures = dict(popup={"state":"clear"}, claim={"state":"idle"},
                        streak={"state":"locked","timers":[{"rank":20,"text":"02H32M16S"}]})
        with (patch.object(api, "_surface", side_effect=lambda _, stage: fixtures[stage]),
              patch.object(api, "_report_access_stop", new_callable=AsyncMock, return_value=False),
              patch.object(api, "record_claim_countdown") as sink,
              patch.object(api, "checkpoint_wallet") as wallet,
              patch.object(api, "_send_unverified", new_callable=AsyncMock) as unverified):
            await api.funrize_flow(None,driver,channel)
        driver.get.assert_not_called()
        wallet.assert_called_once_with("funrize", driver)
        unverified.assert_not_awaited()
        sink.assert_called_once_with("funrize", "02:32:16")
        self.assertEqual([call.args[0] for call in channel.send.await_args_list],
                         ["Funrize Daily Bonus Unavailable.", "Next Funrize Bonus Available in: 02:32:16"])

    async def test_post_collect_cooldown_reports_lock_without_assuming_receipt(self):
        driver = Mock(current_url=api.STORE_URL)
        channel = Mock(send=AsyncMock())
        rows = {
            "claim": {"state":"overlay"},
            "popup": {"state":"promotion"},
            "streak": {"state":"locked", "source":"tomorrow", "timers":[{"rank":20,"text":"21H21M44S"}]},
        }
        with (patch.object(api, "_surface", side_effect=lambda _, stage: rows[stage]),
              patch.object(api, "_report_access_stop", new_callable=AsyncMock, return_value=False),
              patch.object(api, "_dismiss_offer") as dismiss,
              patch.object(api, "record_claim_countdown") as record,
              patch.object(api, "_send_unverified", new_callable=AsyncMock) as unverified):
            await api._observe_collect_result(driver, channel, set())
        dismiss.assert_not_called()
        unverified.assert_not_awaited()
        record.assert_called_once_with("funrize", "21:21:44")
        self.assertEqual([call.args[0] for call in channel.send.await_args_list],
                         ["Funrize Daily Bonus Unavailable.", "Next Funrize Bonus Available in: 21:21:44"])

    async def test_already_open_reward_modal_reports_before_offer_dismissal(self):
        driver = Mock(current_url=api.STORE_URL)
        channel = Mock(send=AsyncMock())
        rows = {
            "popup": {"state":"promotion"},
            "streak": {"state":"locked", "source":"tomorrow", "timers":[{"rank":20,"text":"21H21M44S"}]},
        }
        with (patch.object(api, "_surface", side_effect=lambda _, stage: rows[stage]),
              patch.object(api, "_report_access_stop", new_callable=AsyncMock, return_value=False),
              patch.object(api, "_dismiss_offer") as dismiss,
              patch.object(api, "record_claim_countdown") as record):
            await api.funrize_flow(None, driver, channel)
        dismiss.assert_not_called()
        driver.get.assert_not_called()
        record.assert_called_once_with("funrize", "21:21:44")
        self.assertEqual([call.args[0] for call in channel.send.await_args_list],
                         ["Funrize Daily Bonus Unavailable.", "Next Funrize Bonus Available in: 21:21:44"])

    async def test_existing_modal_claim_reports_before_timer_and_wallet(self):
        await self.run_scenario(True)

    async def test_disappearing_modal_is_not_claim_proof(self):
        await self.run_scenario(False)

    async def test_popup_countdown_survives_disappearance_before_report(self):
        await self.run_scenario(False, popup_only=True)


class FunrizeLastLockProbe(unittest.IsolatedAsyncioTestCase):
    async def test_promotions_fallback_reports_only_the_locked_daily_card(self):
        driver = Mock(current_url=api.SITE_URL)
        driver.get.side_effect = lambda url: setattr(driver, "current_url", url)
        channel = Mock(send=AsyncMock())
        def surface(_, mode):
            if mode == "popup":
                return {"state": "daily" if driver.current_url == api.SITE_URL else "clear"}
            if mode == "claim":
                return {"state": "pending"}
            if mode == "page":
                return {"card": "locked", "timers": [{"rank": 10, "text": "Next in 10:30:22"}]}
            return {}
        with (patch.object(api, "_surface", side_effect=surface),
              patch.object(api, "_report_access_stop", new_callable=AsyncMock, return_value=False),
              patch.object(api, "_remember_screenshot") as remember,
              patch.object(api, "record_claim_countdown") as saved,
              patch.object(api.asyncio, "sleep", new_callable=AsyncMock)):
            self.assertTrue(await api._last_lock_probe(driver, channel))
        remember.assert_called_once_with(driver)
        driver.get.assert_called_once_with(api.STORE_URL)
        saved.assert_called_once_with("funrize", "10:30:22")
        self.assertEqual([c.args[0] for c in channel.send.await_args_list],
                         ["Funrize Daily Bonus Unavailable.", "Next Funrize Bonus Available in: 10:30:22"])

    async def test_guard_unknown_popup_and_active_reward_are_left_alone(self):
        for popup, claim in (("protected", "pending"), ("login", "pending"),
                             ("overlay", "pending"), ("daily", "collect")):
            with self.subTest(popup=popup, claim=claim):
                driver = Mock(current_url=api.SITE_URL)
                channel = Mock(send=AsyncMock())
                with patch.object(api, "_surface", side_effect=lambda _, mode:
                                  {"state": {"popup": popup, "claim": claim}.get(mode, "missing")}):
                    self.assertFalse(await api._last_lock_probe(driver, channel))
                driver.get.assert_not_called()
                channel.send.assert_not_awaited()

    async def test_late_streak_lock_is_read_before_final_unverified(self):
        driver = Mock(current_url=api.STORE_URL)
        channel = Mock(send=AsyncMock())
        streak_probes = 0
        def surface(_, mode):
            nonlocal streak_probes
            if mode == "popup":
                return {"state": "daily"}
            if mode == "claim":
                return {"state": "pending"}
            if mode == "streak":
                streak_probes += 1
                if streak_probes > 7:
                    return {"state": "locked", "timers": [{"rank": 20, "text": "10H30M22S"}]}
            return {}
        with (patch.object(api, "_surface", side_effect=surface),
              patch.object(api, "_report_access_stop", new_callable=AsyncMock, return_value=False),
              patch.object(api, "record_claim_countdown") as saved,
              patch.object(api, "_send_unverified", new_callable=AsyncMock) as unverified,
              patch.object(api.asyncio, "sleep", new_callable=AsyncMock)):
            await api._observe_collect_result(driver, channel, set())
        driver.get.assert_not_called()
        unverified.assert_not_awaited()
        saved.assert_called_once_with("funrize", "10:30:22")
