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
