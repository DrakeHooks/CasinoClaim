"""Fixtures for Yay's post-claim telemetry, with no network/login interactions."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

import balance_gatherer as gatherer
import yaycasinoAPI as yay


LOBBY = "https://www.yaycasino.com/lobby"
CHROMIUM = os.getenv("BALANCE_CHROMIUM") or shutil.which("chromium") or shutil.which("google-chrome")


class YayClaimTelemetryTests(unittest.TestCase):
    def test_locked_timer_is_retried_and_persisted_without_discord(self):
        sink = Mock()
        self.addCleanup(gatherer.configure_claim_countdown_sink, None)
        gatherer.configure_claim_countdown_sink(sink)
        sb = Mock()
        sb.get_current_url.return_value = LOBBY
        sb.execute_script.side_effect = [[], ["Unlocks in 21h 8m 9s"]]
        with patch.object(gatherer.time, "time", return_value=100):
            yay._record_post_claim_countdown(sb)
        sink.assert_called_once_with("yaycasino", 100 + 21 * 3600 + 8 * 60 + 9)
        sb.wait.assert_called_once_with(0.35)

    def test_timer_skips_ambiguous_matches_wrong_origin_and_invalid_values(self):
        sink = Mock()
        self.addCleanup(gatherer.configure_claim_countdown_sink, None)
        gatherer.configure_claim_countdown_sink(sink)
        sb = Mock()
        sb.get_current_url.return_value = LOBBY
        sb.execute_script.return_value = ["Unlocks in 21h", "Unlocks in 22h"]
        yay._record_post_claim_countdown(sb)
        sb.get_current_url.return_value = "https://example.invalid/"
        yay._record_post_claim_countdown(sb)
        for bad in ("0:00:01", "00:61:00", "0000:00:01", "721:00:00", "00:00:00", "1:30:10", "００:00:01"):
            gatherer.record_yay_claim_countdown(bad)
        sink.assert_not_called()

    def test_only_latest_stable_wallet_pair_is_recorded_and_menu_is_restored(self):
        sink = Mock()
        self.addCleanup(gatherer.configure_balance_gatherer, [], None)
        gatherer.configure_balance_gatherer([{"id":"yaycasino","url": LOBBY,"mode":"auto"}], sink)
        driver, open_button, close_button = Mock(), Mock(), Mock()
        evidence = iter([
            {"recognized": True, "values": {"balance": 1.19}},
            {"recognized": True, "values": {"balance": 1.19, "redeemable": 0.19}},
            {"recognized": True, "values": {}},
            {"recognized": True, "values": {"balance": 2.19, "redeemable": 0.19}},
            {"recognized": True, "values": {"balance": 2.19, "redeemable": 0.19}},
        ])
        controls = {"open-wallet": open_button, "close-wallet": close_button}
        driver.execute_script.side_effect = lambda script, host, action=None: (
            next(evidence) if script == gatherer._YAY_WALLET else controls.get(action)
        )
        reader = gatherer._read_yay_wallet
        with patch.object(gatherer, "_read_yay_wallet", side_effect=lambda d, url: reader(d,url,pause=lambda _:None)):
            gatherer.capture_browser_balance("yaycasino", Mock(driver=driver))
        sink.assert_called_once_with("yaycasino", balance=2.19, redeemable=0.19)
        open_button.click.assert_called_once()
        close_button.click.assert_called_once()


@unittest.skipUnless(CHROMIUM, "Chromium is required for Yay wallet DOM fixtures")
class YayWalletDOMTests(unittest.TestCase):
    def test_visible_wallet_rows_and_safe_controls(self):
        fixture = r"""
const compile = script => new Function('location', 'return function(){'+script+'}');
const page = document.querySelector('main');
const row = (name,value) =>
    '<div class="FCDropDownText textFC"><p>'+name+'</p><h3>'+value+'</h3></div>';
const gc = row('Gold Coins Balance','GC 10,000');
const redeem = row('Redeemable Sweeps Coins Balance','<span>SC</span>0.19');
const unplayed = row('Unplayed Sweeps Coins Balance','<span>SC</span>2.00');
const panel = (contents, attr='') =>
    '<div class="FCDropDown selectedSC"><div id="yay-wallet" class="FCDropDownContainer" '+attr+'>'+contents+'</div></div>';
const header = (amount, content='') =>
    '<header><nav><button id="menu" type="button" aria-controls="yay-wallet">SC '+amount+'</button>'+content+'</nav></header>';
const wallet = (amount, contents, attr='') => header(amount,panel(contents,attr));
function check(markup, action, opts={}) {
    const loc={protocol:'https:',port:'',hostname:'www.yaycasino.com',pathname:'/lobby',...opts};
    page.innerHTML=markup;
    if (!action) return compile(WALLET)(loc).call({},'yaycasino.com');
    return compile(ACTIONS)(loc).call({},'yaycasino.com',action)?.id || null;
}
const scIcon='<img alt="SC" width="16" height="16" src="data:image/svg+xml,%3Csvg%20xmlns=%22http://www.w3.org/2000/svg%22/%3E">';
const gcIcon=scIcon.replace('alt="SC"','alt="GC"');
const compact = '<header><nav><div style="display:inline-flex"><div>'+gcIcon+'</div><div id="compact" style="cursor:pointer;width:110px;height:32px">'+scIcon+' 2.19</div></div> <button>Coin Store</button></nav></header>';
const fixture = [
    check(wallet('2.19',gc+redeem+unplayed)),
    check(panel(gc+redeem+unplayed)),
    check(wallet('2.19',gc+redeem+unplayed,'hidden')),
    check(wallet('2.19',gc+redeem+unplayed,'hidden'),'open-wallet'),
    check(wallet('2.19',gc+redeem+unplayed),'close-wallet'),
    check(wallet('1.19',gc+redeem+unplayed)),
    check(wallet('2.19',gc+redeem+unplayed+row('Redeemable Sweeps Coins Balance','SC 0.20'))),
    check(panel(gc+unplayed)),
    check(panel(gc+row('Redeemable Sweeps Coins Balance','USD 0.19'))),
    check(wallet('2.19',gc+redeem+unplayed) + '<div role="dialog"><h2>Checkout</h2></div>'),
    check(wallet('2.19',gc+redeem+unplayed),null,{hostname:'yaycasino.com.invalid'}),
    check(wallet('2.19',gc+redeem+unplayed) + '<input type="password">','open-wallet'),
    check('<header><button type="button" id="menu" aria-label="Show wallet">SC 2.19</button></header>','open-wallet'),
    check('<header><a id="menu" href="/checkout" aria-label="Show wallet">SC 2.19</a></header>','open-wallet'),
    check(wallet('2.19',gc+redeem+unplayed,'hidden')+'<div role="dialog"><div class="daily-bonus-box-wrap">Daily Bonus</div><button id="close" aria-label="Close" type="button">×</button></div>','close-rewards'),
    check(wallet('2.19',gc+redeem+unplayed,'hidden')+'<div role="dialog"><div>Some promotion</div><button id="close" aria-label="Close" type="button">×</button></div>','close-rewards'),
    check(compact,'open-wallet'),
    check(compact),
    check(compact.replace('Coin Store','Buy'),'open-wallet'),
    check(compact.replace(gcIcon,''),'open-wallet'),
    check(compact.replace(' 2.19',''),'open-wallet'),
    check(compact+'<div role="dialog">Account</div>','open-wallet'),
];
document.querySelector('pre').textContent=JSON.stringify(fixture);
"""
        with tempfile.TemporaryDirectory() as folder:
            page = Path(folder) / "wallet.html"
            page.write_text(
                '<!DOCTYPE html><meta charset="UTF-8"><main></main><pre id="result"></pre><script>'
                + f"const WALLET={json.dumps(gatherer._YAY_WALLET)};const ACTIONS={json.dumps(gatherer._YAY_OPEN_CLOSE)};"
                + fixture + "</script>",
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
            {"recognized": True, "values": {"balance": 2.19, "redeemable": 0.19}},
            {"recognized": True, "values": {"balance": 2.19, "redeemable": 0.19}},
            {"recognized": True, "values": {"balance": 2.19}},
            "menu", "menu",
            *[{"recognized": True, "values": {}} for _ in range(4)],
            None, None, None, "menu", None, "close", None,
            "compact", {"recognized": True, "values": {"balance": 2.19}},
            None, None, None, None,
        ])
