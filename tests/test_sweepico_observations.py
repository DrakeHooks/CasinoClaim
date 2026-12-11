"""Offline Sweepico snapshots and integration with Discord and the dashboard."""

import asyncio
import json
import os
import re
import shutil
import subprocess
from unittest.mock import AsyncMock, Mock, patch

import pytest
from selenium.common.exceptions import TimeoutException

import balance_gatherer as balances
import sweepicoAPI as api
from sweepico_surfaces import DAILY_LOGIN_XPATH, SWEEPICO_OBSERVATION, read_entries_wallet

CHROMIUM = os.getenv("BALANCE_CHROMIUM") or shutil.which("chromium")


@pytest.mark.skipif(not CHROMIUM, reason="Rendered fixtures require Chromium")
def test_sweepico_dom_observations(tmp_path):
    fixture = r"""
const root = document.querySelector('#fixture');
const next = '<div><span>Next in:</span> <span class="p3-bold timer-value-fixed">11H 05M 45s</span></div>';
const card = '<article><div><h3>Daily Login</h3><p>Claim Rewards Every Day!</p></div>'+
    '<div><button disabled data-tid="promo-btn-daily-login">Claimed</button><button aria-label="Info">?</button></div>'+
    next+'</article>';
const other = '<article><h3>Daily Playback</h3><button>Play games</button>'+
    '<div>Available: <span class="timer-value-fixed">16H 05M 45s</span></div></article>';
const tile = '<article><h3>Seasonal Event</h3><div>Next in: <span>15H 00M 00S</span></div></article>';
const sc = '<div id="entries-container"><div class="prize entries">'+
    '<img src="/nuxt-img/balance/entries.svg" alt="entries">'+
    '<div class="number" data-tid="show-balance-entries"><span>3.15</span></div></div>'+
    '<span data-tid="open-balances-list">⌄</span></div>';
const gc = '<div class="prize gold"><img alt="gold coins"><div class="number">737,678</div></div>';
const wallet = '<header><div class="balance-switcher">'+sc+gc+'</div></header>';
const run = (html, task='timer', path='/promotions', host='sweepico.com') => {
    root.innerHTML = html;
    const scan = new Function('location','return function(){'+SCRIPT+'};')({protocol:'https:',port:'',hostname:host,pathname:path});
    return scan(task, XPATH);
};
const test = (content) => run('<main>'+content+'</main>');
const rows = {
    daily: test(card+other+tile), reordered: test(other+tile+card),
    moved: test(card.replaceAll('timer-value-fixed','new-class').replace('<h3>Daily Login</h3>','<strong>Daily Login</strong>')),
    nested: test(card.replace('11H 05M 45s','<span>11</span><span>H</span> <span>05M</span> <span>45s</span>')),
    hidden: test(card.replace('timer-value-fixed"','timer-value-fixed" hidden')),
    differentPromo: test(other+tile), neighborOnly: test(card.replace(next,'')+tile),
    differentLabel: test(card.replace('Next in:', 'Expires in:')),
    active: test(card.replace('disabled data-tid','data-tid').replace('>Claimed<','>Claim<')),
    invalid: test(card.replace('05M','65M')), zero: test(card.replace('11H 05M 45s','0H 0M 0s')),
    conflicting: test(card+card.replace('11H 05M 45s','13H 00M 00s')),
    wrongRoute: run('<main>'+card+'</main>', 'timer', '/lobby'),
    wrongSite: run('<main>'+card+'</main>', 'timer', '/promotions', 'sweepico.com.other.test'),
    wallet: run(wallet+'<main>Buy 31.50 SC</main>', 'wallet', '/lobby'),
    menu: run(wallet.replace(sc, sc.replace('<div id="entries-container">','<div>').
        replace(' data-tid="show-balance-entries"','')), 'wallet', '/'),
    noClick: run(wallet.replace(sc, gc), 'wallet'),
    promoAmount: run('<main><div data-tid="show-balance-entries">31.50</div></main>', 'wallet'),
    walletHidden: run(wallet.replace('<div id="entries-container">','<div id="entries-container" hidden>'), 'wallet'),
    walletConflict: run(wallet.replace(gc,sc.replace('3.15','15.00')), 'wallet'),
    walletZero: run(wallet.replace('3.15','0.00'), 'wallet'),
    signedOut: run(wallet+'<button data-tid="header-login-btn">Log In</button>', 'wallet'),
    gate: run(wallet+'<h1>Security verification</h1>', 'wallet'),
    checkout: run(wallet+'<input autocomplete="cc-number">', 'wallet'),
};
document.querySelector('#result').textContent=JSON.stringify(rows);
"""
    page = tmp_path / "sweepico.html"
    page.write_text(
        '<!doctype html><meta charset=utf-8><div id=fixture></div><pre id=result></pre>'
        '<script>const SCRIPT=' + json.dumps(SWEEPICO_OBSERVATION)
        + '; const XPATH=' + json.dumps(DAILY_LOGIN_XPATH) + ';' + fixture + '</script>',
        encoding="utf-8",
    )
    result = subprocess.run([CHROMIUM, "--headless", "--no-sandbox", "--dump-dom", page.as_uri()],
                            check=True, text=True, capture_output=True, timeout=30)
    rows = json.loads(re.search(r'<pre id="result">(.*?)</pre>', result.stdout, re.S)[1])
    for key in ("daily", "reordered", "moved", "nested"):
        assert rows[key] == {"state": "ready", "value": "11:05:45"}, key
    for key in ("hidden", "differentPromo", "neighborOnly", "differentLabel", "active",
                "invalid", "zero", "wrongRoute", "noClick", "promoAmount", "walletHidden"):
        assert rows[key] == {"state": "missing"}, key
    for key in ("wrongSite", "signedOut", "gate", "checkout"):
        assert rows[key] == {"state": "protected"}, key
    for key in ("conflicting", "walletConflict"):
        assert rows[key] == {"state": "conflict"}, key
    assert rows["wallet"] == rows["menu"] == {"state": "ready", "value": 3.15}
    assert rows["walletZero"] == {"state": "ready", "value": 0}


def test_locked_daily_login_reports_without_clicking_and_updates_dashboard(monkeypatch):
    cutoff = Mock()
    monkeypatch.setattr(balances, "_claim_countdown_sink", cutoff)
    monkeypatch.setattr(balances.time, "time", lambda: 100000)
    driver = Mock()
    driver.execute_script.return_value = {"state": "ready", "value": "11:05:45"}
    channel = Mock(send=AsyncMock())
    with patch.object(api, "_wait_clickable") as click, patch.object(api.asyncio, "sleep", AsyncMock()):
        asyncio.run(api.claim_sweepico_bonus(None, driver, channel))
    click.assert_not_called()
    assert [x.args[0] for x in channel.send.await_args_list] == [
        "Sweepico Daily Bonus Unavailable.", "Next Sweepico Bonus Available in: 11:05:45"]
    cutoff.assert_called_once_with("sweepico", 100000 + 11*3600 + 5*60 + 45)


@pytest.mark.parametrize("claim_failed", [False, True])
def test_original_claim_flow_reports_timer_that_appears_after_attempt(claim_failed):
    driver = Mock()
    channel = Mock(send=AsyncMock())
    reward, claim = Mock(), Mock()
    with (patch.object(api, "read_daily_login_countdown", side_effect=[None, None, "23:59:58"]),
          patch.object(api, "record_claim_countdown") as countdown,
          patch.object(api, "_wait_clickable", side_effect=[reward, TimeoutException() if claim_failed else claim]),
          patch.object(api, "_safe_click") as click,
          patch.object(api.asyncio, "sleep", AsyncMock()),
          patch.object(api.discord, "File"),
          patch.object(api.os, "remove")):
        asyncio.run(api.claim_sweepico_bonus(None, driver, channel))
    assert click.call_count == (1 if claim_failed else 2)
    countdown.assert_called_once_with("sweepico", "23:59:58")
    assert [x.args[0] for x in channel.send.await_args_list] == [
        "Sweepico Daily Bonus Unavailable." if claim_failed else "Sweepico Daily Bonus Claimed!",
        "Next Sweepico Bonus Available in: 23:59:58"]


def test_entries_wallet_waits_for_stable_value_and_stops_at_gate():
    driver = Mock()
    driver.execute_script.side_effect = [{"state": "ready", "value": n} for n in (0, 3.15, 3.15)]
    assert read_entries_wallet(driver, pause=lambda _: None) == (3.15, "ready")
    driver.execute_script.side_effect = [{"state": "ready", "value": 3.15}, {"state": "protected"}]
    assert read_entries_wallet(driver, pause=lambda _: None) == (None, "protected")


def test_dash_wallet_saves_total_only_and_never_falls_back_to_promo_values(monkeypatch):
    sink = Mock()
    monkeypatch.setattr(balances, "_sink", sink)
    monkeypatch.setattr(balances, "_sources", {"sweepico": "https://sweepico.com/lobby"})
    with (patch.object(balances, "read_entries_wallet", side_effect=[(3.15, "ready"), (None, "conflict")]),
          patch.object(balances, "_read_passive_wallet") as generic):
        balances.capture_balance("sweepico", Mock())
        balances.capture_balance("sweepico", Mock())
    sink.assert_called_once_with("sweepico", balance=3.15)
    generic.assert_not_called()


def test_wallet_can_read_again_after_existing_post_claim_lobby_handoff(monkeypatch):
    sink = Mock()
    monkeypatch.setattr(balances, "_sink", sink)
    monkeypatch.setattr(balances, "_sources", {"sweepico": "https://sweepico.com/lobby"})
    with (patch.object(balances, "read_entries_wallet", side_effect=[(None, "missing"), (3.15, "ready")]),
          patch.object(balances, "_prepare_post_claim_wallet", return_value=True) as prepare):
        balances.capture_balance("sweepico", Mock(), checkpoint=Mock(post_claim=True))
    prepare.assert_called_once()
    sink.assert_called_once_with("sweepico", balance=3.15)
