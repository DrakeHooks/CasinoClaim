"""Catalog-wide semantic wallet recovery against offline browser fixtures."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

import balance_gatherer as wallet
import lonestarAPI as lonestar
from dashboard.catalog import CATALOG

CHROMIUM = os.getenv("BALANCE_CHROMIUM") or shutil.which("chromium")
SITE_ROWS = [row for row in CATALOG if row["mode"] in {"auto", "command"}]


class SemanticRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.sink, self.events = Mock(), Mock()
        wallet.configure_balance_gatherer(CATALOG, self.sink, self.events)
        self.addCleanup(wallet.configure_balance_gatherer, [], None)

    def test_every_active_casino_recovers_through_the_real_capture_entry_point(self):
        recover = wallet._recover_lobby_wallet
        with patch.multiple(wallet, _read_yay_wallet=Mock(return_value={}),
                            _read_realprize_wallet=Mock(return_value=({}, False)),
                            read_entries_wallet=Mock(return_value=(None, "missing")),
                            _read_fortune_wins_wallet=Mock(return_value=({}, False))),              patch.object(wallet, "_stable_visible", return_value={}),              patch.object(wallet, "_recover_lobby_wallet",
                          side_effect=lambda *args, **kw: recover(*args, **kw, pause=lambda _: None)):
            for row in SITE_ROWS:
                site, url = row["id"], row["url"]
                host, path = wallet._hostname(url), wallet._wallet_lobby_path(url)
                with self.subTest(site=site):
                    self.sink.reset_mock()
                    if site == "reelzappy":
                        # The new sister-site profile deliberately has no
                        # generic account/redeemable recovery outside its
                        # guarded browser run. Its dedicated DOM tests cover
                        # the post-claim lobby return; this verifies dispatch.
                        driver = Mock(current_url=url)
                        with patch("sportzino_wallet.read_reelzappy_wallet",
                                   return_value=(8.12, "ready")) as read:
                            wallet.capture_balance(site, driver)
                        read.assert_called_once_with(driver, allow_display_switch=True)
                        self.sink.assert_called_once_with(site, balance=8.12)
                        continue
                    on_lobby = False
                    visits = []

                    def execute(script, *parameters):
                        nonlocal on_lobby
                        if site == "lonestar":
                            if script == lonestar._STATE_SCRIPT:
                                self.assertEqual(parameters, ("wallet",))
                                return {"state": "fallback"}
                            if not parameters:  # same-origin, signed-in access observation
                                return {"title": "Lone Star Casino", "body": "Lobby"}
                        hostname, *args = parameters
                        self.assertEqual(hostname, host)
                        if script != wallet._RECOVERY_SNAPSHOT:
                            return {}
                        expected_path, action, prior = args
                        self.assertEqual(expected_path, path)
                        if action == "visit":
                            self.assertTrue(prior)
                            visits.append(expected_path)
                            on_lobby = True
                            driver.current_url = url
                            return True
                        if action != "read":
                            return None
                        return {"lobby": on_lobby, "ready": True, "trusted": True, "layers": 0,
                                "path": path if on_lobby else "/rewards",
                                "values": {"balance": 8.12, "redeemable": 1.75} if on_lobby else {}}

                    driver = Mock(current_url=f"https://{host}/rewards")
                    driver.execute_script.side_effect = execute
                    wallet.capture_balance(site, driver)
                    self.sink.assert_called_once_with(site, balance=8.12, redeemable=1.75)
                    self.assertEqual(visits, [path])
        self.assertEqual(len(SITE_ROWS), 40)
        for row in CATALOG:
            if row["mode"] in {"tracker", "legacy"}:
                self.sink.reset_mock()
                driver = Mock()
                wallet.capture_balance(row["id"], driver)
                self.sink.assert_not_called()
                driver.execute_script.assert_not_called()

    def test_site_currency_display_is_restored_after_verified_read(self):
        state = "gold"
        actions = []
        to_sweeps, to_gold = Mock(), Mock()
        def use(next_state):
            nonlocal state
            actions.append(next_state)
            state = next_state
        to_sweeps.click.side_effect = lambda: use("sweeps")
        to_gold.click.side_effect = lambda: use("gold")
        def execute(script, host, path, action, prior):
            if action == "sweeps-view":
                return to_sweeps if state == "gold" else None
            if action == "restore-gold":
                return to_gold if state == "sweeps" else None
            if action == "read":
                return {"trusted": True, "lobby": True, "layers": 0, "ready": True,
                        "values": {"balance": 5.75, "redeemable": 2} if state == "sweeps" else {}}
        driver = Mock()
        driver.execute_script.side_effect = execute
        result = wallet._recover_lobby_wallet("spinpals", driver, "https://spinpals.com/", {}, pause=lambda _: None)
        self.assertEqual(result, ({"balance": 5.75, "redeemable": 2}, False))
        self.assertEqual(actions, ["sweeps", "gold"])

    def test_catalog_path_rejects_url_tricks_and_query_tokens(self):
        for url in ("https://spinpals.com//external.test", "https://spinpals.com/lobby?token=x",
                    "https://spinpals.com/lobby#modal", "https://spinpals.com/%2f%2f", "https://x@spinpals.com/",
                    "http://spinpals.com/", "https://spinpals.com:8443/"):
            with self.subTest(url=url):
                self.assertIsNone(wallet._wallet_lobby_path(url))
        self.assertEqual(wallet._wallet_lobby_path("https://spinpals.com/casino/lobby/"), "/casino/lobby")


@unittest.skipUnless(CHROMIUM, "Chromium is required for semantic wallet DOM fixtures")
class SemanticDOMTests(unittest.TestCase):
    maxDiff = None

    def test_layout_without_css_and_transaction_access_boundaries(self):
        fixture = r"""
const fn = new Function('location','setTimeout','return function(){'+SCAN+'};');
const socket = document.querySelector('main');
const account = '<button aria-label="My Account">Account</button>';
const head = contents=>'<header>'+account+contents+'</header>';
const named = contents=>'<section aria-label="Wallet balances">'+contents+'</section>';
const dl = '<dl><dt>SC balance</dt><dd>1 234.50</dd><dt>Eligible for redemption</dt><dd data-currency="SC">7.20</dd></dl>';
const table = '<table><tr><th scope="row">Total SC</th><td>9.50</td></tr><tr><th scope="row">Redeemable</th><td aria-label="SC">2.50</td></tr></table>';
const role = '<div role="row"><span id="label">Sweepstakes Credits Balance</span><output aria-labelledby="label">17.25</output></div>';
const hidden = '<section id="wallet" aria-label="My Wallet" hidden><dl>'+dl+'</dl></section>';
const wallet = '<button type="button" id="toggle" aria-controls="wallet" aria-expanded="false">Wallet</button>';
const bind = '<fieldset role="radiogroup" aria-label="Wallet currency"><button id="gold" role="radio" aria-checked="true">GC</button><button id="sweep" role="radio" aria-checked="false">SC</button></fieldset>';
const link='<a href="/wallet/balances">Wallet balances</a>';
function check(content, action='read', {host='spinpals.com',path='/',current='/',actual,prior=false,shadow}={}) {
    socket.innerHTML=content;
    if(shadow) document.querySelector('wallet-card').attachShadow({mode:'open'}).innerHTML=shadow;
    let visited=null;
    const h=actual||host;
    const loc={protocol:'https:', hostname:h, port:'', pathname:current,
        origin:'https://'+h, href:'https://'+h+current, assign:x=>visited=x};
    const result=fn(loc, f=>f()).call({},host,path,action,prior);
    return [result?.id ?? result?.values ?? result,visited,result?.ambiguous ?? []];
}
const out=[
    check(head('')+named(dl)),
    check(head('')+named(table)),
    check(head('')+named(role)),
    check(head('<wallet-card></wallet-card>'), 'read', {shadow:table}),
    check(head('')+named('<dl><dt>SC Balance</dt><dd>0.00</dd></dl>')),
    check(head('')+named(dl+'<div role="group" class="promo-card">'+table+'</div>')),
    check(head('')+named(dl+'<dl><dt>SC balance</dt><dd>25.01</dd></dl>')),
    check(head('')+named('<dl><dt>GC Balance</dt><dd>9000</dd><dt>Daily Bonus SC</dt><dd>5.00</dd><dt>Minimum Redeemable SC</dt><dd>100.00</dd></dl>')),
    check(head('')+named('<div><span>Redeemable</span><span>SC</span><span>4.00</span></div>')),
    check(head(wallet)+hidden,'open-wallet'),
    check(head(wallet.replace('>Wallet<','>Buy coins<'))+hidden,'open-wallet'),
    check(head(wallet.replace('aria-controls="wallet"','aria-controls="checkout"'))+
        '<section id="checkout" aria-label="Checkout" hidden>Payment method</section>','open-wallet'),
    check(head(wallet)+hidden+'<div role="dialog">Verify your identity</div>','open-wallet'),
    check(head('')+'<div role="dialog">Daily reward. Successfully claimed.<button id="done">Close rewards</button></div>','close-promo'),
    check(head('')+'<div role="dialog">Daily Bonus. Available in 10 hours.<button>Claim now</button><button id="close">Close</button></div>','close-promo'),
    check(head(bind),'sweeps-view'),
    check(head(bind.replace('Wallet currency','Buy more coins')),'sweeps-view'),
    check(head(bind),'sweeps-view',{current:'/play/game'}),
    check(head(link),'visit-balances'),
    check(head(link.replace('/wallet/balances','https://unrelated.test/wallet/balances')),'visit-balances'),
    check(head(link.replace('/wallet/balances','/wallet/balances?checkout=1')),'visit-balances'),
    check(head(link.replace('/wallet/balances','/account/verification')),'visit-balances'),
    check(head(link),'visit-balances',{actual:'secure.spinpals.com'}),
    check(head(link),'visit',{path:'/lobby',current:'/promotions'}),
    check(head(link),'visit',{path:'//unrelated.test',current:'/promotions'}),
    check('<header><button>Log in</button></header>'+named(dl),'read',{prior:true}),
    check(head('')+named(dl)+'<h1>Sorry, you have been blocked</h1>','read',{prior:true}),
];
document.getElementById('out').textContent=JSON.stringify(out);
"""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "semantic-wallet.html"
            path.write_text('<!doctype html><meta charset=utf-8><main></main><pre id="out"></pre><script>'
                            + "const SCAN=" + json.dumps(wallet._RECOVERY_SNAPSHOT) + ";\n"
                            + fixture + "</script>", encoding="utf-8")
            run = subprocess.run([CHROMIUM, "--headless", "--disable-dev-shm-usage", "--no-sandbox",
                                  "--disable-background-networking", "--dump-dom", path.as_uri()],
                                 text=True, capture_output=True, check=True, timeout=35)
        match = re.search(r'<pre id="out">(.*?)</pre>', run.stdout, re.S)
        self.assertTrue(match and match[1], run.stderr)
        empty = [None, None, []]
        self.assertEqual(json.loads(match[1]), [
            [{"balance": 1234.5, "redeemable": 7.2}, None, []],
            [{"balance": 9.5, "redeemable": 2.5}, None, []],
            [{"balance": 17.25}, None, []],
            [{"balance": 9.5, "redeemable": 2.5}, None, []],
            [{"balance": 0}, None, []],
            [{"balance": 1234.5, "redeemable": 7.2}, None, []],
            [{"redeemable": 7.2}, None, ["balance"]],
            [{}, None, []],
            [{}, None, []],
            ["toggle", None, []], empty, empty, empty, ["done", None, []], empty,
            ["sweep", None, []], empty, empty,
            ["/wallet/balances", "/wallet/balances", []], empty, empty, empty, empty,
            [True, "/lobby", []], empty, empty, empty,
        ])
