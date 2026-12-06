"""Optional Chromium fixtures exercise the production balance scanner's DOM rules."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest

import balance_gatherer as gatherer


CHROMIUM = os.getenv("BALANCE_CHROMIUM") or shutil.which("chromium") or shutil.which("google-chrome")


@unittest.skipUnless(CHROMIUM, "Chromium is required for wallet DOM fixtures")
class BalanceWalletDOMTests(unittest.TestCase):
    def test_scopes_currency_amounts_to_a_verified_wallet(self):
        fixture = r"""
const scan = new Function('location', 'return function() {' + SCAN + '};');
const profile = '<button aria-label="Open profile">Profile</button>';
function check(body, opts={}, expected='zulacasino.com') {
    const loc = {protocol:'https:',port:'',hostname:'www.zulacasino.com',pathname:'/lobby',...opts};
    document.querySelector('main').innerHTML = '<header>'+profile+body+'</header>';
    return scan(loc).call({}, expected);
}
// The inner function's arguments[0] is the verified casino host.
const values = [
    check('<p>SC Balance: 123.45</p><p>Redeemable SC: 4.25</p>'),
    check('<button><img alt="SC" width="12" height="12">0.65</button>'),
    check('<button><img alt="GC" width="12" height="12">5,000</button>'),
    check('<div><span>SC Balance</span><strong>1,234.56</strong></div><span>Balance: 20 GC</span>'),
    check('<span>SC Balance: 20</span><span>SC Balance: 25</span><span>Redeemable SC: 1</span>'),
    check('<div hidden><span>SC Balance: 800</span></div>'),
    check('<div class="coin-store-reward-package"><span>SC Balance: 300</span><button>Buy</button></div>'),
    check('<span>SC Balance: 75</span>',{pathname:'/checkout'}),
    check('<span>SC Balance: 75</span>',{hostname:'www.zulacasino.com.invalid'}),
    check('<span>SC Balance: 75</span><input type="password">'),
    check('<span>SC Balance: 75</span><div role="dialog"><h2>Payment method</h2></div>'),
    check('<div><p>Unplayed Sweeps Coins Balance</p><span>SC 7.2</span></div><div><p>Redeemable Sweeps Coins Balance</p><span>SC 3.1</span></div>'),
    check('<button><img alt="SC" width="12" height="12">0.65</button><div><p>Pending Sweeps Coins Balance</p><span>SC 7.2</span></div>'),
    check('<output data-tid="sc-balance">0.71</output>'),
    check('<p>Stake Cash balance: 3.25</p><p>Gold Coin balance: 782</p>',{hostname:'stake.us'},'stake.us'),
    check('<p>Stake Cash balance: 3.25</p>',{hostname:'www.zulacasino.com'},'zulacasino.com'),
];
document.getElementById('result').textContent = JSON.stringify(values);
"""
        with tempfile.TemporaryDirectory() as folder:
            page = Path(folder) / "wallet.html"
            page.write_text(
                '<!doctype html><meta charset="utf-8"><main></main><pre id="result"></pre><script>'
                + "const SCAN = " + json.dumps(gatherer._VISIBLE_BALANCES) + ";\n" + fixture + "</script>",
                encoding="utf-8",
            )
            output = subprocess.run(
                [CHROMIUM, "--headless", "--no-sandbox", "--disable-dev-shm-usage",
                 "--disable-background-networking", f"--user-data-dir={folder}/profile",
                 "--dump-dom", page.as_uri()],
                text=True, capture_output=True, check=True, timeout=30,
            ).stdout
        actual = json.loads(re.search(r'<pre id="result">(.*?)</pre>', output, re.S).group(1))
        self.assertEqual(actual, [
            {"balance": 123.45, "redeemable": 4.25}, {"balance": 0.65}, {}, {"balance": 1234.56},
            {"redeemable": 1}, {}, {}, None, None, None, None,
            {"redeemable": 3.1}, {"balance": 0.65}, {"balance": 0.71}, {"balance": 3.25}, {},
        ])
