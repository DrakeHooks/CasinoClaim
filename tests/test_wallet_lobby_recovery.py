"""Offline regression for signed-in recovery, not login or claim behavior."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

import balance_gatherer as wallet
from dashboard import Dashboard
import test_dashboard_server as fixture


CHROMIUM = os.getenv("BALANCE_CHROMIUM") or shutil.which("chromium")
SITES = [
    {"id": "sportzino", "name": "Sportzino", "mode": "auto", "url": "https://sportzino.com/"},
    {"id": "spree", "name": "Spree", "mode": "auto", "url": "https://spree.com/slots"},
    {"id": "yaycasino", "name": "Yay Casino", "mode": "auto", "url": "https://www.yaycasino.com/lobby"},
    {"id": "fortunewheelz", "name": "Fortune Wheelz", "mode": "auto", "url": "https://fortunewheelz.com/lobby"},
]


class WalletRecoveryTests(unittest.TestCase):
    def setUp(self):
        self.sink, self.events = Mock(), Mock()
        wallet.configure_balance_gatherer(SITES, self.sink, self.events)
        self.addCleanup(wallet.configure_balance_gatherer, [], None)
        self.driver = Mock()
        original = wallet._recover_lobby_wallet
        patcher = patch.object(wallet, "_recover_lobby_wallet",
                               side_effect=lambda *a, **k: original(*a, **k, pause=lambda _: None))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_sportzino_regular_offer_is_closed_and_new_wallet_saved_once(self):
        popup, offer = True, Mock()
        visits = []

        def dismiss():
            nonlocal popup
            popup = False

        offer.click.side_effect = dismiss

        def execute(script, host, *args):
            self.assertEqual(host, "sportzino.com")
            if script == wallet._VISIBLE_BALANCES:
                return {}
            if script == wallet._RECOVERY_SNAPSHOT:
                path, action, _ = args
                self.assertEqual(path, "/")
                if action == "close-promo":
                    return offer
                if action == "visit":
                    visits.append(path)
                return {"lobby": True, "trusted": True, "ready": True, "layers": int(popup), "ambiguous": [],
                        "values": {"balance": 11.25, "redeemable": 6} if not popup else {}}

        self.driver.execute_script.side_effect = execute
        wallet.capture_balance("sportzino", self.driver)
        self.sink.assert_called_once_with("sportzino", balance=11.25, redeemable=6)
        offer.click.assert_called_once()
        self.assertEqual(visits, [])

    def test_yay_revisits_lobby_once_after_rewards_and_reads_fresh_balance(self):
        lobby = False
        visits = []

        def execute(script, host, *args):
            self.assertEqual(host, "yaycasino.com")
            if script == wallet._RECOVERY_SNAPSHOT:
                nonlocal lobby
                path, action, _ = args
                if action == "visit":
                    visits.append(path)
                    lobby = True
                    return True
                return {"lobby": lobby, "trusted": True, "ready": True, "layers": 0, "ambiguous": [], "values": {}}
            if script == wallet._YAY_WALLET:
                return {"recognized": True, "values": {"balance": 9.99, "redeemable": 4} if lobby else {}}
            return None

        self.driver.execute_script.side_effect = execute
        original = wallet._read_yay_wallet
        with patch.object(wallet, "_read_yay_wallet", side_effect=lambda *a: original(*a, pause=lambda _: None)):
            wallet.capture_balance("yaycasino", self.driver)
        self.assertEqual(visits, ["/lobby"])
        self.sink.assert_called_once_with("yaycasino", balance=9.99, redeemable=4)

    def test_redirect_after_retry_never_persists_prior_balance(self):
        redirect = False
        def execute(script, host, *args):
            nonlocal redirect
            if script == wallet._VISIBLE_BALANCES:
                return {}
            if script == wallet._CHECKPOINT_SAFE_PAGE:
                return False
            if script == wallet._RECOVERY_SNAPSHOT:
                if redirect:
                    return None
                if args[1] == "visit":
                    redirect = True
                    return True
                return {"lobby": False, "trusted": True, "ready": True, "layers": 0}
        self.driver.execute_script.side_effect = execute
        checkpoint = wallet._RunCheckpoint("spree", self.driver, {"balance": 1}, wallet.time.monotonic())
        wallet.capture_balance("spree", self.driver, checkpoint=checkpoint)
        self.assertTrue(redirect)
        self.sink.assert_not_called()

    def test_conflict_does_not_reuse_earlier_checkpoint(self):
        def execute(script, *_):
            if script == wallet._VISIBLE_BALANCES:
                return {}
            if script == wallet._CHECKPOINT_SAFE_PAGE:
                return True
            return {"lobby": True, "trusted": True, "ready": True, "layers": 0, "values": {},
                    "ambiguous": ["balance"]}
        self.driver.execute_script.side_effect = execute
        checkpoint = wallet._RunCheckpoint("spree", self.driver, {"balance": 10}, wallet.time.monotonic())
        wallet.capture_balance("spree", self.driver, checkpoint=checkpoint)
        self.sink.assert_not_called()
        self.events.assert_called_with("wallet_conflicting", "spree")


@unittest.skipUnless(CHROMIUM, "Chromium is required for recovery DOM fixtures")
class WalletRecoveryDOMTests(unittest.TestCase):
    def test_compact_wallets_exact_promo_close_and_navigation_guards(self):
        script = r"""
const compile = js=>new Function('location','setTimeout','return function(){'+js+'};');
const socket = document.querySelector('main');
const user = '<button aria-label="Open profile">Profile</button>';
const header = contents=>'<header>'+user+contents+'</header>';
const wallet = '<div data-testid="balance"><span>SC</span><span>6.35</span></div>';
const fc = '<div class="wallet"><span>Fortune Coins Balance: 200</span><span>Redeemable: 125 FC</span></div>';
const fcCompact = '<div class="coin-counter"><span>FC</span><span>200</span></div>';
const promo = '<div role="dialog"><p>Offers ends in 11:12:42</p><img alt=""><button id="play">Play Now!</button><button id="close" aria-label="Close">×</button></div>';
const dangerous = '<div role="dialog"><p>Identity verification required</p>'+promo+'</div>';
const blocked = '<h1>Sorry, you have been blocked</h1>'+promo;
function run(js, host, path, contents, action='read', active=host) {
    socket.innerHTML=contents;
    let visited=null;
    const loc = {hostname:active,protocol:'https:',port:'',pathname:path,assign:x=>visited=x};
    const lobbies = {'spree.com':'/slots','sportzino.com':'/','fortunewheelz.com':'/lobby','yaycasino.com':'/lobby'};
    const found = compile(js)(loc, f=>f()).call({},host,lobbies[host],action,true);
    return [found?.id ?? found, visited];
}
const values=(host,html)=>run(SCAN,host,'/lobby',header(html))[0];
const recover=(host,path,html,action,active)=>run(RECOVER,host,path,html,action,active);
const result = [
    values('spree.com',wallet),
    values('sportzino.com',wallet),
    values('fortunewheelz.com',fc),
    values('fortunewheelz.com',fcCompact),
    values('fortunewheelz.com',wallet),
    values('spree.com',fc),
    values('fortunewheelz.com','<div class="wallet"><span>Golden Coins Balance: 200 GC</span><span>FC bonus: 99</span></div>'),
    recover('sportzino.com','/',header(wallet)+promo,'close-promo'),
    recover('sportzino.com','/',header(wallet)+dangerous,'close-promo'),
    recover('sportzino.com','/',header(wallet)+blocked,'close-promo'),
    recover('sportzino.com','/',header(wallet)+promo+promo.replace('id="close"','id="close2"'),'close-promo'),
    recover('yaycasino.com','/rewards',header(wallet),'visit'),
    recover('yaycasino.com','/rewards',header(wallet),'visit','elsewhere.test'),
    recover('yaycasino.com','/rewards','<header><button>Log in</button></header>','visit'),
    recover('spree.com','/checkout',header(wallet),'visit'),
    recover('spree.com','/slots',header(wallet),'visit'),
    recover('spree.com','/promotions',header(wallet)+promo,'visit'),
];
document.getElementById('out').textContent=JSON.stringify(result);
"""
        declarations = ("const RECOVER="+json.dumps(wallet._RECOVERY_SNAPSHOT)+";\n"
                        "const SCAN="+json.dumps(wallet._VISIBLE_BALANCES)+";\n")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "recovery.html"
            path.write_text('<!doctype html><meta charset=utf-8><main></main><pre id="out"></pre><script>'
                            + declarations + script + "</script>", encoding="utf-8")
            output = subprocess.run([CHROMIUM, "--headless", "--no-sandbox", "--disable-dev-shm-usage",
                                     "--disable-background-networking", f"--user-data-dir={folder}/profile",
                                     "--dump-dom", path.as_uri()], text=True, capture_output=True,
                                    check=True, timeout=30).stdout
        actual = json.loads(re.search(r'<pre id="out">(.*?)</pre>', output, re.S).group(1))
        self.assertEqual(actual, [
            {"balance": 6.35}, {"balance": 6.35}, {"balance": 200, "redeemable": 125},
            {"balance": 200}, {}, {}, {},
            ["close", None], [None, None], [None, None], [None, None],
            [True, "/lobby"], [None, None], [None, None], [None, None], [None, None], [None, None],
        ])


class FortuneWheelzCurrencyTests(unittest.TestCase):
    setUp = fixture.DashboardTests.setUp
    save_config = fixture.DashboardTests.save_config
    request = fixture.DashboardTests.request
    control = fixture.DashboardTests.control

    def new_dashboard(self):
        return Dashboard(lambda: self.config, self.save_config, self.control,
                         catalog=[*fixture.CATALOG, SITES[-1]])

    def test_wheelz_fc_counts_one_for_one_without_a_startup_movement_jump(self):
        self.addCleanup(wallet.configure_balance_gatherer, [], None)
        wallet.configure_balance_gatherer([SITES[-1]], self.dashboard.record_balance,
                                           event_sink=self.dashboard.log_event)
        driver = Mock()
        driver.execute_script.return_value = {"balance": 200, "redeemable": 125}
        with wallet.shared_balance_run("fortunewheelz", driver):
            pass
        self.assertEqual(self.request("GET", "/api/balance-movement?period=day")[2]["totals"]["comparisons"], 0)
        self.dashboard.record_balance("fortunewheelz", balance=220)
        state = self.request("GET", "/api/state")[2]
        site = next(row for row in state["sites"] if row["id"] == "fortunewheelz")
        self.assertEqual((site["recorded_balance"], site["balance_unit"]), (220, "FC"))
        self.assertEqual((site["recorded_redeemable"], site["redeemable_unit"]), (125, "FC"))
        self.assertEqual(state["history"][-1]["total_balance"], 220)
        self.assertEqual(state["history"][-1]["total_redeemable"], 125)
        self.assertEqual(self.request("GET", "/api/balance-movement?period=day")[2]["totals"], {
            "net_cents": 2000, "increase_cents": 2000, "decrease_cents": 0, "comparisons": 1,
        })

    def test_old_units_and_movement_baseline_are_not_inferred(self):
        self.dashboard.record_balance("zula", balance=10, redeemable=4)
        old = json.loads(self.state_file.read_text())
        site = next(row for row in old["sites"] if row["id"] == "fortunewheelz")
        site.update(recorded_balance=200, balance_source="auto",
                    recorded_redeemable=80, redeemable_unit="FC")
        site["_movement_account_baseline"] = {"cents": 20000, "at": int(time.time()) - 60}
        self.state_file.write_text(json.dumps(old))
        restored = self.new_dashboard()
        restored.record_balance("zula", balance=10, redeemable=4)
        snapshot = restored.snapshot()
        wheelz = next(row for row in snapshot["sites"] if row["id"] == "fortunewheelz")
        self.assertEqual((wheelz["recorded_balance"], wheelz["balance_unit"]), (200, None))
        self.assertEqual(snapshot["history"][-1]["total_balance"], 10)
        self.assertEqual(snapshot["history"][-1]["total_redeemable"], 84)
        restored.record_balance("fortunewheelz", balance=220)
        self.assertEqual(restored.snapshot()["history"][-1]["total_balance"], 230)
        self.assertEqual(restored.balance_movement_snapshot("period=day")["totals"]["comparisons"], 0)
        restarted = self.new_dashboard()
        restarted.record_balance("fortunewheelz", balance=225)
        self.assertEqual(restarted.balance_movement_snapshot("period=day")["totals"]["net_cents"], 500)
