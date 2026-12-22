"""Rendered Cashoomo reward clocks; never use a live account."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

from cashoomo_countdown import DAILY_COUNTDOWN_JS


CHROMIUM = os.environ.get("BALANCE_CHROMIUM") or shutil.which("chromium")


@unittest.skipUnless(CHROMIUM, "Needs a local Chromium")
class CashoomoCountdownTests(unittest.TestCase):
    def test_daily_unlock_countdown_requires_local_nonpromotional_evidence(self):
        javascript = r"""
const payload = document.querySelector('#payload');
const q=(root,s)=>[...root.querySelectorAll(s)];
const clean=s=>(s||'').replace(/\s+/g,' ').trim();
const text=e=>clean(e?.innerText);
const shown=e=>e && e.getClientRects().length && !e.closest('[hidden],[inert],[aria-hidden="true"]') &&
    getComputedStyle(e).visibility==='visible' && e.checkVisibility?.({checkOpacity:true})!==false;
const scan=(markup,active=true)=>{
    payload.innerHTML=markup;
    return readDailyCountdown(q(payload,'.candidate'),active?payload.querySelector('#daily'):null);
};
const modal=markup=>'<div id="daily" role="dialog"><h2>Daily Reward</h2>'+markup+'</div>';
const widget=markup=>'<div class="candidate widget__daily-reward"><h3>Daily Bonus</h3>'+markup+'</div>';
const promotions='<section><h2>Daily Quest</h2><time>19:35:23</time></section>'+
    '<section><h2>Enchanted Vault</h2><time>12:35:24</time></section>'+
    '<section><h2>Christmas Countdown</h2><time>10:00:00</time></section>';
const paid='<div class="boost-rewards"><h3>Boost Rewards</h3><div><span>Next in</span>'+
    '<time>22:22:22</time></div></div>';
const next='<div><span>Next Daily Reward Available in:</span><time>05:04:03</time></div>';
const split='<div><span>Available again in</span><div role="timer">'+
    '<span>11</span><span>H</span><span>05</span><span>M</span><span>45</span><span>S</span></div></div>';
const rows=[
    scan(promotions+modal('<button>Claim</button>'+paid)),
    scan(promotions+modal(next+paid)),
    scan(modal(split)),
    scan(modal('<div>Próxima recompensa diaria en: 3 horas 4 minutos 6 segundos</div>')),
    scan(modal('<time role="timer">09:08:07</time>')),
    scan(modal('<div><span>Expires in</span><time>09:08:07</time></div>')),
    scan(modal('<p aria-hidden=true>Available in 10:20:30</p><time style="opacity:0">13:31:19</time>')),
    scan(modal(next+'<div>Next reward in 05:04:04</div>')),
    scan(modal('<div>Next in 00:00:00</div>')),
    scan(promotions+widget(next),false),
    scan(promotions+widget('<time>06:05:04</time>'),false),
    scan('<div class=candidate><h2>Daily Quest</h2>'+next+'</div>',false),
    scan(modal('<time>08:07:06</time><div><h3>Enchanted Vault</h3><time>12:35:24</time></div>')),
    scan(modal('<div><output aria-label="Next daily reward in"><span>05</span>:'+
        '<span>04</span>:<span>03</span></output></div>')),
    scan(modal('<div><span>Unlocks in</span><time>01:72:02</time></div>')),
    scan(modal('<div>Available in <span aria-hidden="true">11:22:33</span></div>')),
    scan(modal('<time><span>11:</span><span style="opacity:0">22:33</span></time>')),
];
document.querySelector('#result').textContent=JSON.stringify(rows);
"""
        with tempfile.TemporaryDirectory() as folder:
            page=Path(folder)/"cashoomo-countdown.html"
            page.write_text('<!doctype html><meta charset=utf-8><div id=payload></div><pre id=result></pre>'
                            '<script>'+DAILY_COUNTDOWN_JS+javascript+'</script>',encoding="utf-8")
            result=subprocess.run([CHROMIUM,"--headless","--no-sandbox","--dump-dom",page.as_uri()],
                                  check=True,capture_output=True,text=True,timeout=30)
        captured=re.search(r'<pre id="result">(.*?)</pre>',result.stdout,re.S)
        self.assertTrue(captured and captured[1],result.stderr)
        self.assertEqual(json.loads(captured[1]),[
            None,"05:04:03","11:05:45","03:04:06","09:08:07",None,None,None,None,
            "05:04:03",None,None,"08:07:06","05:04:03",None,None,None])
