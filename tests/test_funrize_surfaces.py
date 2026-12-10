"""Screenshots recreated as local browser fixtures; no live account or purchase."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import Mock

import balance_gatherer as wallets
from dashboard.bot_bridge import countdown_event
from funrize_surfaces import FUNRIZE_SURFACE, normalize_funrize_timer, pick_funrize_timer


class FunrizeCandidatesTests(unittest.TestCase):
    def test_parse_and_rank_daily_timers(self):
        expected = {
            "Next in 03 h 50 m 29 s": "03:50:29",
            "03:50:29": "03:50:29",
            "Available again in 11 M 7 S": "00:11:07",
            "Unlocks in: 02 H 32 M 18 S": "02:32:18",
            "Unlocking in 02:32:18": "02:32:18",
            "1 day 2 hours 3 minutes 4 seconds": "26:03:04",
            "0m 0s": None, "07 H 90 M": None, "H 7": None,
            "Ends in 03 H 50 M 29 S": None, "Today’s 0.30": None,
            "00 00:00:00": None, "5D 20H 51M": None, "": None,
        }
        for raw, value in expected.items():
            with self.subTest(raw=raw):
                self.assertEqual(normalize_funrize_timer(raw), value)
        self.assertIsNone(pick_funrize_timer([{"rank":4,"text":"2h"},{"rank":4,"text":"5h"}]))
        timer = pick_funrize_timer([{"rank":9,"text":"03h50m29s"},{"rank":4,"text":"5h"}])
        self.assertEqual(countdown_event(f"Next Funrize Bonus Available in: {timer}", now=0), ("funrize", 13829))

    def test_wallet_requires_two_matching_account_amounts(self):
        driver = Mock()
        driver.execute_script.side_effect = [{"state":"ready", "saw":True, "value":v} for v in (.3, .52, .52)]
        self.assertEqual(wallets._read_funrize_wallet(driver, pause=lambda _: None), (.52, "ready"))
        driver.execute_script.side_effect = [
            {"state":"ready", "saw":True, "value":.52}, {"state":"protected"},
        ]
        self.assertEqual(wallets._read_funrize_wallet(driver, pause=lambda _: None), (None, "protected"))


    def test_shared_wallet_reads_entries_before_generic_preflight(self):
        driver, sink, logs = Mock(), Mock(), Mock()
        wallets.configure_balance_gatherer([{"id":"funrize","url":"https://funrize.com/","mode":"auto"}],
                                           sink, event_sink=logs)
        self.addCleanup(wallets.configure_balance_gatherer, [], None)
        reported = False

        def execute(script, *args):
            self.assertTrue(reported)
            # This is the exact shared-run entry point used by Discord and
            # the scheduler. Its generic preflight would reject this overlay.
            if script == wallets._POST_CLAIM_VIEW:
                return None
            self.assertEqual(script, FUNRIZE_SURFACE)
            self.assertEqual(args, ("funrize.com", "wallet"))
            return {"state":"ready","saw":True,"value":0.52}

        driver.execute_script.side_effect = execute
        with wallets.shared_balance_run("funrize", driver):
            sink.assert_not_called()
            reported = True
        sink.assert_called_once_with("funrize", balance=0.52)
        self.assertEqual(driver.execute_script.call_count, 2)
        logs.assert_called_with("wallet_funrize_header", "funrize")
        driver.get.assert_not_called()

    def test_funrize_protected_page_never_retries_or_writes(self):
        driver, sink, logs = Mock(), Mock(), Mock()
        wallets.configure_balance_gatherer([{"id":"funrize","url":"https://funrize.com/","mode":"auto"}],
                                           sink, event_sink=logs)
        self.addCleanup(wallets.configure_balance_gatherer, [], None)
        driver.execute_script.return_value = {"state":"protected"}
        with wallets.shared_balance_run("funrize", driver):
            pass
        sink.assert_not_called()
        logs.assert_called_with("wallet_protected", "funrize")
        driver.execute_script.assert_called_once_with(FUNRIZE_SURFACE, "funrize.com", "wallet")



CHROMIUM = os.environ.get("BALANCE_CHROMIUM") or shutil.which("chromium")


@unittest.skipUnless(CHROMIUM, "Chromium is required for rendered Funrize fixtures")
class FunrizeDOMTests(unittest.TestCase):
    def test_wallet_timer_and_safe_promo_actions(self):
        fixture = r"""
const target=document.querySelector('#fixture');
const daily='<div class="card card-dailyLogin"><div class="card-main"><div class="card-head">'+
  '<div class="promo-timer"><span>Next in</span><span class="date-text">03 h 50 m 29 s</span></div>'+
  '<span class="title">Login Reward Available Daily</span></div><p>Today’s Reward 0.30</p></div></div>';
const scratch='<div><h2>Scratch Mania</h2><div class="promo-timer">Ends in 05D 20H 51M</div></div>';
const relocated='<section><h3>Daily Login Reward</h3><div><span>Available in 02h 04m 9s</span></div></section>';
const header='<header><div class="balance-tabs"><div class="balance-tab active"><div class="sweeps-stakes">'+
  '<div class="prize entries"><img alt="entries"><span data-tid="entries-coins"><span>0.52</span></span></div>'+
  '</div></div><div class="balance-tab"><img alt="coins"><span>4,075,750</span></div></div></header>';
const promo='<div role="dialog" id="offer"><h2>Special offer</h2><button id="buy">Buy $49.99</button>'+
  '<button id="close" aria-label="Close offer">×</button></div>';
const guard=promo.replace('Special offer','Verify your location');
const dailyModal='<div role="dialog" aria-label="Login Reward"><div role=timer>Next in 2H 4M 9S</div>'+
  '<button id=collect>Collect</button></div>';
function scan(html, action='page', hostname='funrize.com') {
    target.innerHTML=html;
    const run=new Function('location','return function(){'+SCRIPT+'};');
    const result=run({protocol:'https:',hostname,port:'',pathname:'/promotions'})(action);
    if(result.element) result.element=result.element.id;
    return result;
}
const rows=[
  scan(header+'<main>'+scratch+daily+'</main>'),
  scan(header+'<main>'+scratch+relocated+'</main>'),
  scan(header+dailyModal,'modal'), scan(header+promo,'popup'),
  scan(header+promo.replace('Special offer','Terms were updated'),'popup'),
  scan(header+guard,'popup'),
  scan(header+dailyModal,'popup'),
  scan(header+promo.replace('Special offer','Information'),'popup'),
  scan(header+promo.replace('×</button>','×</button><button aria-label="Close offer">×</button>'),'popup'),
  scan(header+'<main>'+scratch+daily+'</main>','wallet'),
  scan(header.replace('data-tid="entries-coins"','')+'<main>'+daily+'</main>','wallet'),
  scan('<header><output aria-label="Sweepstakes Coins Balance">0.52</output></header>','wallet'),
  scan('<header><button>Log in</button></header><main>'+daily+'</main>','wallet'),
  scan(header+promo,'wallet'), scan(header+guard,'wallet'), scan(header,'wallet','funrize.example'),
  scan('<header><div class="balance-tabs"><div data-currency="SC">1.23</div><div data-currency="SC">2.34</div></div></header>','wallet'),
  scan(header.replace('<header>', '<header aria-hidden="true">') + promo,'wallet'),
  scan(header.replace('<header>', '<header inert>') + dailyModal,'wallet'),
  scan(header.replace('<header>', '<header aria-hidden="true">') + guard,'wallet'),
  scan(header.replace('<header>', '<header aria-hidden="true">') + promo.replace('Special offer','Unknown message'),'wallet'),
  scan(header.replace('0.52','<span>0.</span><span>52</span>'),'wallet'),
  scan('<main>'+header.replace('0.52','99.99')+'</main>' + header,'wallet'),
  scan('<section class="top-fixed">' + header.replace('<header>','').replace('</header>','') + '</section>','wallet'),
  scan(header+'<div role=dialog aria-hidden=true><input autocomplete=one-time-code></div>','wallet'),
  scan(header+'<div role=dialog>Checking out <input autocomplete=cc-number></div>','wallet'),
];
document.querySelector('pre').textContent=JSON.stringify(rows);
"""
        with tempfile.TemporaryDirectory() as folder:
            page = Path(folder) / "funrize.html"
            page.write_text('<!doctype html><meta charset=utf-8><style>img{min-width:15px;display:inline-block}'
                            '[role=dialog]{position:fixed;left:80px;top:70px;width:420px;height:240px;'
                            'padding:15px;background:white;z-index:5}</style><div id=fixture></div>'
                            '<pre id=result></pre><script>const SCRIPT=' + json.dumps(FUNRIZE_SURFACE) + ';'
                            + fixture + '</script>', encoding="utf-8")
            result = subprocess.run([CHROMIUM, "--headless", "--no-sandbox", "--dump-dom", page.as_uri()],
                                    check=True, capture_output=True, text=True, timeout=30)
        match = re.search(r'<pre id="result">(.*?)</pre>', result.stdout, re.S)
        self.assertTrue(match and match[1], result.stderr)
        rows = json.loads(match[1])
        self.assertEqual([pick_funrize_timer(row["timers"]) for row in rows[:3]],
                         ["03:50:29", "02:04:09", "02:04:09"])
        self.assertEqual(rows[3], {"state":"promotion","element":"close"})
        self.assertEqual([r["state"] for r in rows[4:9]], ["overlay","protected","daily","overlay","promotion"])
        self.assertIsNone(rows[8]["element"])
        self.assertEqual([r.get("value") for r in rows[9:12]], [.52, .52, .52])
        self.assertEqual([r["state"] for r in rows[12:16]], ["no-session","ready","protected","protected"])
        self.assertTrue(rows[16]["conflict"])
        self.assertEqual([rows[i].get("value") for i in (13, 17, 18, 21, 22, 23)], [.52] * 6)
        self.assertEqual([rows[i]["state"] for i in (19, 20, 24, 25)],
                         ["protected","overlay","protected","protected"])
