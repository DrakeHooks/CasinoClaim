"""Offline fixtures for Reel Zappy's authenticated Sportzino-style header."""
from contextlib import nullcontext
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

import pytest

import balance_gatherer as gather
from sportzino_wallet import REELZAPPY_WALLET_DOM, read_reelzappy_wallet


CHROMIUM = os.environ.get("BALANCE_CHROMIUM") or shutil.which("chromium")
CATALOG = [{"id": "reelzappy", "url": "https://reelzappy.com/lobby", "mode": "auto"}]


@pytest.mark.skipif(not CHROMIUM, reason="Chromium required for rendered wallet fixtures")
def test_reel_zappy_sc_switchers_not_offers_or_cross_site(tmp_path):
    js = r"""
const root=document.querySelector('main');
const probe=(html,path='/lobby',hostname='reelzappy.com')=>{
    root.innerHTML=html;
    const scan=new Function('location','return function(){'+FORM+'};')({hostname,protocol:'https:',port:'',pathname:path});
    const row=scan();
    return [row.state,row.active??null,row.amount??null,row.switchable?.id??null];
};
const auth='<button class="coin-store-button">Get Coins</button>';
const sc='<button id="sc" class="balance-switcher-button balance-switcher-button-fc balance-switcher-button-can-grow"><span>SC</span>'+
    '<span class="balance-switcher-button-number-placeholder">99.99</span>'+
    '<span class="balance-switcher-button-number-count-up">1.25</span></button>';
const gc='<button id="gc" class="balance-switcher-button balance-switcher-button-gc"><span>GC</span>'+
    '<span class="balance-switcher-button-numbers">266,978,650</span></button>';
const page='<header><div>'+gc+sc+'</div>'+auth+'</header>'+
    '<article><button aria-label="SC">42.00 Buy now</button></article>';
const gold=page.replace('button-gc"', 'button-gc balance-switcher-button-can-grow"')
    .replace('button-fc balance-switcher-button-can-grow"', 'button-fc"');
const changed='<nav><div role="tablist">'+
    '<button id="alt-gc" role="tab" aria-selected="false" aria-label="Gold Coins">5000</button>'+
    '<button id="alt-sc" role="tab" aria-selected="true" aria-label="Sweeps Coins">'+
    '<div class="new-number"><span>0.00</span><span hidden>12.34</span></div></button>'+
    '</div>'+auth+'</nav>';
const modal='<div class="app-dialog" style="position:fixed;inset:0">Daily Bonus</div>';
const checkout='<div class="app-dialog" style="position:fixed;inset:0">Order summary</div>';
const hidden='<span class="balance-switcher-button-number-count-up" hidden>1.25</span>';
document.querySelector('pre').textContent=JSON.stringify([
    probe(page),probe(gold),probe(gold+modal),probe(changed),probe(changed.replace(auth,'')),
    probe(page.replace('<header>','<article>').replace('</header>','</article>')),probe(page+checkout),
    probe(page+'<h2>Verify that you are human</h2>'),probe(page+'<header><a href="/login">Log in</a></header>'),
    probe(page,'/login'),probe(page,'/checkout'),probe(page,'/lobby','sportzino.com'),
    probe(page,'/lobby','www.reelzappy.com'),
    probe(page.replace('<span class="balance-switcher-button-number-count-up">1.25</span>',hidden)),
    probe(page.replace('</button></div>','<span class="balance-switcher-button-number-count-up">2.00</span></button></div>')),
]);
"""
    path = tmp_path / "wallet.html"
    path.write_text("<!doctype html><meta charset=utf-8><main></main><pre></pre><script>"
                    + "const FORM=" + json.dumps(REELZAPPY_WALLET_DOM) + ";\n" + js + "</script>", encoding="utf-8")
    proc = subprocess.run([CHROMIUM, "--headless", "--no-sandbox", "--dump-dom", path.as_uri()],
                          check=True, capture_output=True, text=True, timeout=30)
    matches = re.search(r"<pre>(.*?)</pre>", proc.stdout, re.S)
    assert matches and matches[1], proc.stderr
    assert json.loads(matches[1]) == [
        ["ready", "sc", 1.25, "gc"], ["ready", "gc", None, "sc"],
        ["fallback", None, None, None], ["ready", "sc", 0, "alt-gc"],
        ["fallback", None, None, None], ["fallback", None, None, None],
        *[["protected", None, None, None]] * 6,
        ["ready", "sc", 1.25, "gc"], ["ready", "sc", None, "gc"],
        ["conflict", None, None, None],
    ]


def test_waits_for_stable_sc_and_restores_display_only():
    driver, sc, gc = Mock(), Mock(), Mock()
    driver.execute_script.side_effect = [
        {"state": "ready", "active": "gc", "switchable": sc},
        {"state": "ready", "active": "sc", "amount": 2.09, "switchable": gc},
        # Five stable readings and a final guard before restoring the display.
        *[{"state": "ready", "active": "sc", "amount": 0.0, "switchable": gc}] * 6,
    ]
    assert read_reelzappy_wallet(driver, allow_display_switch=True, pause=lambda _: None) == (0.0, "ready")
    assert driver.execute_script.call_args_list == [call(REELZAPPY_WALLET_DOM)] * 8
    sc.click.assert_called_once_with()
    gc.click.assert_called_once_with()


@pytest.fixture()
def wallet_run():
    browser, sink, events = SimpleNamespace(driver=Mock()), Mock(), Mock()
    gather.configure_balance_gatherer(CATALOG, sink, events)
    yield browser, sink, events
    gather.configure_balance_gatherer([], None)


def test_same_private_run_saves_before_and_after_claim(wallet_run):
    browser, sink, events = wallet_run
    with patch("sportzino_wallet.read_reelzappy_wallet", side_effect=[(1.25, "ready"), (2.25, "ready")]) as read:
        with gather.balance_browser(nullcontext(browser), "reelzappy"):
            gather.capture_reelzappy_header(browser)
            sink.assert_called_once_with("reelzappy", balance=1.25)
        assert read.call_args_list == [call(browser.driver, allow_display_switch=True)] * 2
    assert sink.call_args_list == [
        call("reelzappy", balance=1.25), call("reelzappy", balance=2.25),
    ]
    events.assert_any_call("wallet_reelzappy_before", "reelzappy")
    events.assert_any_call("wallet_reelzappy_after", "reelzappy")


@pytest.mark.parametrize("state,event", [
    ("protected", "wallet_protected"), ("conflict", "wallet_conflicting"),
    ("ready", "wallet_reelzappy_unchanged"),
])
def test_no_unnecessary_overwrite_after_claim(wallet_run, state, event):
    browser, sink, events = wallet_run
    with (
        patch("sportzino_wallet.read_reelzappy_wallet", side_effect=[
            (1.25, "ready"), (1.25 if state == "ready" else None, state),
        ]),
        patch.object(gather, "_prepare_post_claim_wallet") as recover,
    ):
        with gather.balance_browser(nullcontext(browser), "reelzappy"):
            gather.capture_reelzappy_header(browser)
    sink.assert_called_once_with("reelzappy", balance=1.25)
    events.assert_any_call(event, "reelzappy")
    recover.assert_not_called()


def test_recovers_from_daily_view_and_reads_header_again(wallet_run):
    browser, sink, _ = wallet_run
    with (
        patch("sportzino_wallet.read_reelzappy_wallet",
              side_effect=[(1.25, "ready"), (None, "fallback"), (2.25, "ready")]),
        patch.object(gather, "_prepare_post_claim_wallet", return_value=True) as recover,
    ):
        with gather.balance_browser(nullcontext(browser), "reelzappy"):
            gather.capture_reelzappy_header(browser)
    recover.assert_called_once()
    sink.assert_called_with("reelzappy", balance=2.25)


@pytest.mark.skipif(not CHROMIUM, reason="Chromium required for rendered wallet fixtures")
def test_reel_zappy_returns_to_lobby_only_from_verified_daily_surface(tmp_path):
    js = r"""
const root=document.querySelector('main');
const auth='<header><button class="coin-store-button">Get Coins</button></header>';
const daily='<div role="dialog" class="app-dialog"><h2>Daily Bonus</h2><button>Collect</button></div>';
const probe=(html,path='/lobby',hostname='reelzappy.com',prior=false)=>{
    root.innerHTML=html;
    const loc={hostname,protocol:'https:',port:'',pathname:path};
    const scan=new Function('location','return function(){'+FORM+'};')(loc);
    const row=scan('reelzappy.com','/lobby','read',prior);
    return row ? [row.account,row.move] : null;
};
document.querySelector('pre').textContent=JSON.stringify([
    probe(auth),probe(auth+daily),probe(daily,'/lobby','reelzappy.com',true),
    probe(daily),probe(auth+daily.replace('Daily Bonus','Limited time promotion')),
    probe(auth+daily.replace('Daily Bonus','Order summary')),probe(auth+daily,'/login'),
    probe(auth+daily,'/lobby','sportzino.com'),probe(auth+daily+'<div role="dialog">Verify your identity</div>')
]);
"""
    path = tmp_path / "post-claim.html"
    path.write_text("<!doctype html><meta charset=utf-8><main></main><pre></pre><script>"
                    + "const FORM=" + json.dumps(gather._POST_CLAIM_VIEW) + ";\n" + js + "</script>", encoding="utf-8")
    proc = subprocess.run([CHROMIUM, "--headless", "--no-sandbox", "--dump-dom", path.as_uri()],
                          check=True, capture_output=True, text=True, timeout=30)
    matches = re.search(r"<pre>(.*?)</pre>", proc.stdout, re.S)
    assert matches and matches[1], proc.stderr
    assert json.loads(matches[1]) == [
        [True, False], [True, True], [False, True], [False, False],
        [True, False], None, None, None, None,
    ]
