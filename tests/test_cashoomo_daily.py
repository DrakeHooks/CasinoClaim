"""Cashoomo's trusted DOM candidates and one-click/report safety."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

import cashoomoAPI as cash
from cashoomo_rewards import DAILY_REWARD_VIEW


class CashoomoDailyFlowTests(unittest.IsolatedAsyncioTestCase):
    async def test_modal_disappearance_alone_is_unverified(self):
        button, driver, channel = Mock(), Mock(), Mock(send=AsyncMock())
        driver.current_url = cash.MAIN_URL
        with (patch.object(cash, "_daily_view", side_effect=[
                {"state":"claim","element":button}, {"state":"claim","element":button,"receipts":[]}]
                + [{"state":"pending"}]*25),
              patch.object(cash.asyncio,"sleep",new_callable=AsyncMock)):
            await cash.claim_cashoomo_bonus(None,driver,channel)
        button.click.assert_called_once()
        channel.send.assert_awaited_once_with("Cashoomo Daily Bonus Unverified.")
        driver.get.assert_not_called()

    async def test_fresh_receipt_records_one_click_and_waits_for_daily_clock(self):
        button, driver, channel = Mock(), Mock(), Mock(send=AsyncMock())
        driver.current_url = "https://cashoomo.com/es/main/"
        claim = {"state": "claim", "element": button, "receipts": ["prior"]}
        proof = {"state": "unavailable", "receipts": ["prior", "fresh"]}
        timer = {**proof, "countdown": "11:04:59"}
        with (patch.object(cash, "_daily_view", side_effect=[claim, claim, proof, timer]),
              patch.object(cash, "record_claim_countdown") as save,
              patch.object(cash, "_claim_report", new_callable=AsyncMock) as report,
              patch.object(cash.asyncio, "sleep", new_callable=AsyncMock)):
            await cash.claim_cashoomo_bonus(None, driver, channel)
        button.click.assert_called_once()
        driver.get.assert_not_called()
        save.assert_called_once_with("cashoomo", "11:04:59")
        report.assert_awaited_once_with(channel, driver, "claimed")
        channel.send.assert_awaited_once_with("Next Cashoomo Bonus Available in: 11:04:59")

    async def test_lock_without_claim_proof_is_unavailable_not_claimed(self):
        button, driver, channel = Mock(), Mock(), Mock(send=AsyncMock())
        driver.current_url = cash.MAIN_URL
        with (patch.object(cash, "_daily_view", side_effect=[
                  {"state":"pending", "dailyPanel":True},
                  {"state":"claim", "element":button, "receipts":["old"]},
              ] + [{"state":"unavailable", "countdown":"08:42:00", "receipts":["old"]}] * 24),
              patch.object(cash, "record_claim_countdown") as save,
              patch.object(cash, "_claim_report", new_callable=AsyncMock) as report,
              patch.object(cash.asyncio, "sleep", new_callable=AsyncMock)):
            await cash.claim_cashoomo_bonus(None, driver, channel)
        driver.get.assert_not_called()
        button.click.assert_called_once()
        report.assert_awaited_once_with(channel, driver, "unavailable")
        save.assert_called_once_with("cashoomo", "08:42:00")

    async def test_same_site_block_is_not_reloaded(self):
        driver, channel = Mock(), Mock(send=AsyncMock())
        driver.current_url = cash.MAIN_URL
        with (patch.object(cash, "_daily_view", return_value={"state":"blocked"}),
              patch.object(cash, "observe_site_access", return_value=None)):
            await cash.claim_cashoomo_bonus(None,driver,channel)
        driver.get.assert_not_called()
        channel.send.assert_awaited_once_with("Cashoomo Daily Bonus Stopped: access or sign-in required.")


CHROME = os.environ.get("BALANCE_CHROMIUM") or shutil.which("chromium")


@unittest.skipUnless(CHROME,"Needs local Chromium")
class CashoomoDailyDOMTests(unittest.TestCase):
    def test_localized_and_original_candidates_without_paid_or_old_tile_claim(self):
        script = r"""
const legacy='<div class="modal-daily-bonus-claim"><h2>Daily Bonus</h2>'+
   '<div class="modal-daily-bonus-claim__button">Claim Bonus</div></div>';
const es='<div role="dialog"><h2>Recompensa diaria</h2><button>Reclamar recompensa diaria</button></div>';
const no='<div role="dialog"><h2>Daily Bonus</h2><div class="day-tile"><p>Already claimed</p></div><p>Claimed</p></div>';
const blocked='<div role="dialog"><h2>Daily Bonus</h2><p>Confirm purchase</p><button>Claim</button></div>';
const scan=(dom,path='/main')=>{
    document.querySelector('#site').innerHTML=dom;
    const x=new Function('location','return function(){'+SCRIPT+'};')(
        {protocol:'https:',port:'',hostname:'cashoomo.com',pathname:path})();
    return [x.state,x.element?.innerText,x.receipts];
};
document.querySelector('pre').textContent=JSON.stringify([
  scan('<div class="widget widget__daily-reward">Daily</div>'),
  scan(legacy),
  scan(es,'/es/main/'),
  scan(no),
  scan('<div role=dialog><h2>Daily Bonus</h2><p>Come back tomorrow.</p></div>'),
  scan(blocked),
  scan(legacy,'/checkout'),
  scan('<p role=status>You have claimed your Daily Bonus!</p>'),
  scan(legacy.replace('Claim Bonus','Buy Coins')),
  scan('<button>Claim</button>')
]);"""
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"cashoomo.html"
            path.write_text('<!doctype html><meta charset=utf-8><div id=site></div><pre id=result></pre>'
                            '<script>const SCRIPT='+json.dumps(DAILY_REWARD_VIEW)+';'+script+'</script>',
                            encoding="utf-8")
            result=subprocess.run([CHROME,"--headless","--no-sandbox","--dump-dom",path.as_uri()],
                                  capture_output=True,text=True,check=True,timeout=30)
        match=re.search(r'<pre id="result">(.*?)</pre>',result.stdout,re.S)
        self.assertTrue(match and match[1],result.stderr)
        rows=json.loads(match[1])
        self.assertEqual([r[0] for r in rows],["widget","claim","claim","pending","unavailable","blocked",
                                              "blocked","pending","pending","pending"])
        self.assertEqual([rows[i][1] for i in (1,2)],["Claim Bonus","Reclamar recompensa diaria"])
        self.assertEqual(rows[7][2],["You have claimed your Daily Bonus!"])

    def test_screenshot_layout_uses_free_claim_without_clicking_boost_or_day_tiles(self):
        js = r"""
const backdrop=x=>'<div style="position:fixed;inset:0;z-index:3;background:#0008">'+x+'</div>';
const card=x=>'<section style="margin:20px auto 0;width:390px;background:white">'+x+'</section>';
const calendar='<div style="display:flex;gap:12px">'+Array.from({length:7},(_,i)=>
   '<span><b>Day '+(i+1)+'</b><small>'+(i===6?'Free Spins':'1000 GC')+'</small>'+
   (i===2?'<button id="tile">Claim</button><p>Claimed today</p>':'')+'</span>').join('')+'</div>';
const daily='<div><span>Daily Reward</span><button aria-label="Close">×</button></div>'+calendar;
const claim='<section><button id="free">Claim Reward</button></section>';
const boost='<aside><p>Make any purchase to activate rewards x3 Boost for 7 days.</p>'+
    '<button id="money" aria-label="Claim Reward">Boost Rewards</button></aside>';
const lobby='<header><button>Buy coins</button></header><div>Daily Quest 19:35:23</div>'+
   '<div>Enchanted Vault 12:35:24</div><div>Christmas Countdown 5 days</div>';
const app=document.querySelector('#site');
const scan=()=>new Function('location','return function(){'+SOURCE+'};')(
   {protocol:'https:',hostname:'cashoomo.com',port:'',pathname:'/main'})();
const inspect=x=>{
 app.innerHTML=lobby+backdrop(card(x));
 const o=scan();
 return [o.state,o.element?.id??null,o.countdown??null];
};
const output=[
 inspect(daily+claim+boost),
 inspect(daily+claim.replace('id="free"','id="free" aria-disabled="true"')+boost),
 inspect(daily+claim+claim.replace('id="free"','id="ambiguous"')+boost),
 inspect(daily+claim+boost+'<p>Identity verification</p>'),
 inspect(daily+'<p>Come back in <span>08:11:12</span></p>'+boost),
 inspect(daily+claim+'<p>Come back in <span>08:11:12</span></p>'+boost),
];
app.innerHTML=lobby+backdrop(card(daily+claim+boost));
const clicked=[];
for(const id of ['money','free','tile']) document.querySelector('#'+id).onclick=()=>clicked.push(id);
scan().element?.click();
document.querySelector('pre').textContent=JSON.stringify({output,clicked});
"""
        with tempfile.TemporaryDirectory() as folder:
            page=Path(folder, "cashoomo-calendar-popup.html")
            page.write_text('<!doctype html><meta charset=utf-8><div id=site></div><pre></pre><script>'
                            + 'const SOURCE='+json.dumps(DAILY_REWARD_VIEW)+';'+js+'</script>',
                            encoding="utf-8")
            output=subprocess.run([CHROME,"--headless","--no-sandbox","--dump-dom",page.as_uri()],
                                  check=True,capture_output=True,text=True,timeout=30)
        result=json.loads(re.search(r'<pre>(.*?)</pre>',output.stdout,re.S)[1])
        self.assertEqual(result, {
            "output": [["claim","free",None], ["pending",None,None],
                       ["ambiguous",None,None], ["blocked",None,None],
                       ["unavailable",None,"08:11:12"], ["claim","free","08:11:12"]],
            "clicked": ["free"],
        })
