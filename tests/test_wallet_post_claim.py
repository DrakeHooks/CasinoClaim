"""The claim owns the browser until after its result has been reported."""
from contextlib import nullcontext
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

import balance_gatherer as wallet
import winbonanzaAPI as win

CHROMIUM = os.environ.get("BALANCE_CHROMIUM") or shutil.which("chromium")
URL = "https://winbonanza.com/lobby"


class PostClaimRuntimeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.sink, self.log = Mock(), Mock()
        wallet.configure_balance_gatherer([{"id": "winbonanza", "url": URL, "mode": "auto"}], self.sink, self.log)
        self.addCleanup(wallet.configure_balance_gatherer, [], None)
        self.driver = Mock()
        self.browser = Mock(driver=self.driver)

    async def test_win_bonanza_reports_result_then_leaves_rewards_and_reads_fresh_amount(self):
        for outcome in ("claimed", "unavailable"):
            with self.subTest(outcome=outcome):
                self.sink.reset_mock()
                self.log.reset_mock()
                steps = []
                route = "account"
                def execute(script, host, *params):
                    nonlocal route
                    self.assertEqual(host, "winbonanza.com")
                    if script == wallet._POST_CLAIM_VIEW:
                        action = params[1]
                        if action == "return":
                            self.assertEqual(steps, ["claim", "status"])
                            self.assertTrue(params[2])  # kept the account marker, not a balance
                            steps.append("lobby")
                            route = "fresh"
                            return True
                        return {"account": route != "rewards", "move": route == "rewards",
                                "rewards": route == "rewards", "documentEpoch": 2 if route == "fresh" else 1,
                                "ready": True, "lobby": True}
                    self.assertEqual(script, wallet._PASSIVE_SNAPSHOT)
                    self.assertEqual(route, "fresh")
                    steps.append("scan")
                    return {"state": "ready", "route": "lobby", "values": {"balance": 7.25},
                            "provenance": {"balance": "dom"}}
                self.driver.execute_script.side_effect = execute

                def claim(browser):
                    nonlocal route
                    wallet.checkpoint_wallet("winbonanza", browser)
                    self.assertEqual(self.driver.execute_script.call_args.args[0], wallet._POST_CLAIM_VIEW)
                    steps.append("claim")
                    route = "rewards"
                    return outcome

                async def report(*_):
                    self.assertEqual(steps, ["claim"])
                    self.sink.assert_not_called()
                    steps.append("status")

                with patch.multiple(win, SB=Mock(return_value=nullcontext(self.browser)),
                                    get_winbonanza_credentials=Mock(return_value=("fixture", "fixture")),
                                    run_claim_flow=Mock(side_effect=claim),
                                    _send_screenshot=AsyncMock(side_effect=report)):
                    await win.winbonanza_casino(channel=Mock(send=AsyncMock()))
                self.assertEqual(steps, ["claim", "status", "lobby", "scan", "scan", "scan"])
                self.sink.assert_called_once_with("winbonanza", balance=7.25)
                self.log.assert_any_call("wallet_post_claim_lobby", "winbonanza")

    def test_waits_for_new_document_and_stops_at_protected_redirect(self):
        driver = self.driver
        old = {"move": True, "lobby": True, "rewards": True, "ready": True, "documentEpoch": 1}
        fading = {**old, "rewards": False}
        driver.execute_script.side_effect = [old, True, fading, None]
        run = wallet._RunCheckpoint("winbonanza", self.browser)
        self.assertIs(wallet._prepare_post_claim_wallet("winbonanza", driver, URL, run, pause=lambda _: None), False)
        actions = [c.args[-2] for c in driver.execute_script.call_args_list]
        self.assertEqual(actions, ["read", "return", "read", "read"])
        self.sink.assert_not_called()


@unittest.skipUnless(CHROMIUM, "Chromium is required for wallet browser fixtures")
class PostClaimSafetyDOMTests(unittest.TestCase):
    def test_return_to_lobby_only_from_recognized_first_party_rewards(self):
        js = r"""
const root=document.querySelector('main');
const daily='<section data-testid="new-daily-bonus"><h2>Daily Bonus</h2><button>Collect</button></section>';
const reward='<div role="dialog" data-sentry-component="CoinStoreDialog">'+daily+
    '<button data-testid="checkout-button">Continue to checkout</button></div>';
const account='<header><button aria-label="Account menu">menu</button></header>';
const run=(html,path='/lobby',actual='winbonanza.com',prior=true)=>{
    root.innerHTML=html;
    let visited=null;
    const loc={hostname:actual,protocol:'https:',port:'',pathname:path,assign:x=>visited=x};
    const fn=new Function('location','setTimeout','return function(){'+JS+'};');
    return [fn(loc,cb=>cb()).call({},'winbonanza.com','/lobby','return',prior),visited];
};
const got=[
    run(account+reward),
    run(account+reward.replace(daily,'<h2>Daily Bonus Claimed!</h2>')),
    run(account+reward.replace(daily,'<h2>Coin Store</h2>')),
    run(account+reward+'<div data-testid="checkout-panel">Checkout</div>'),
    run(reward,'/lobby','winbonanza.com',false),
    run(account+reward,'/checkout'),
    run(account+reward,'/lobby','other.example'),
    run(account+reward+'<h1>Sorry, you have been blocked</h1>'),
    run(account+reward+'<h1>Order summary</h1>'),
    run(account+reward,'/game/rewards'),
    run(account+reward+'<div role="dialog">Please verify your identity</div>'),
    run(account+reward+'<iframe title="captcha challenge" src="about:blank"></iframe>'),
    run(account+reward.replace('</div>','<input autocomplete="cc-number"></div>')),
    run(account+reward.replace('</div>','<div>Payment pending</div></div>')),
    run(account+reward+'<div role="dialog">Responsible gaming: reality check</div>'),
    run('<header><button>Log in</button></header>'+reward),
    run(account,'/promotions'),
    run(account,'/game/slots'),
    run(account+'<div role="dialog">Checkout</div>'),
    run(account+'<div role="dialog">Daily Bonus sale! Checkout</div>'),
    run(account),
];
document.querySelector('pre').textContent=JSON.stringify(got);
"""
        with tempfile.TemporaryDirectory() as folder:
            file = Path(folder) / "after-claim.html"
            file.write_text("<!doctype html><meta charset=utf-8><main></main><pre></pre><script>"
                            + "const JS=" + json.dumps(wallet._POST_CLAIM_VIEW) + ";\n"
                            + js + "</script>", encoding="utf-8")
            proc = subprocess.run([CHROMIUM, "--headless", "--no-sandbox", "--dump-dom", file.as_uri()],
                                  check=True, capture_output=True, text=True, timeout=35)
        match = re.search(r"<pre>(.*?)</pre>", proc.stdout, re.S)
        self.assertTrue(match and match[1], proc.stderr)
        allow, stop, hold = [True, "/lobby"], [None, None], [False, None]
        self.assertEqual(json.loads(match[1]), [
            allow, allow, allow, stop, hold, stop, stop, stop, stop, hold, stop, stop, stop, stop, stop, stop, allow, hold, stop, stop, hold,
        ])
