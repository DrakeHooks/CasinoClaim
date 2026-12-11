"""StormRush Daily Charger snapshots and Discord/dashboard integration, offline."""

import asyncio
import json
import os
import re
import shutil
import subprocess
from unittest.mock import AsyncMock, Mock, patch

import pytest
from selenium.common.exceptions import TimeoutException

import stormrushAPI as api
from balance_gatherer import configure_claim_countdown_sink, record_claim_countdown
from stormrush_countdown import DAILY_CHARGER_COUNTDOWN

CHROMIUM = os.getenv("BALANCE_CHROMIUM") or shutil.which("chromium")


@pytest.mark.skipif(not CHROMIUM, reason="Rendered fixtures require Chromium")
def test_daily_charger_countdown_reads_visible_split_spans_and_ignores_other_promos(tmp_path):
    fixture = r"""
const root=document.querySelector('#fixture');
const modal='<div role="dialog"><h2>Daily Charger</h2><div class="body-rewards">'+
  '<div>Claimed</div><div>Day 6</div><div class="foot-rewards">'+
  '<button data-tid="dailyRewards_modal_play_back">Back to the game</button>'+
  '<div><span>Next prize in:</span><span class="timer">'+
  '<span>1</span><span>2</span><span>h</span><span>0</span><span>7</span><span>m</span><span>4</span><span>8</span><span>s</span>'+
  '</span></div></div></div></div>';
const card='<main><section><h3>Daily Charger (5/7)</h3><p>Come back tomorrow for the next prize!</p>'+
  '<button disabled data-tid="promotion-card-dailyrewards-btn">Next in 07:12:54</button></section>'+
  '<section><h3>Weekly Reward</h3><button disabled>Next in 23:03:00</button></section></main>';
const run=(html, path='/lobby', host='stormrush.com')=>{
  root.innerHTML=html;
  const scan=new Function('location','return function(){'+SCRIPT+'};')({protocol:'https:',port:'',hostname:host,pathname:path});
  return scan(XPATH);
};
// Recreate the supplied path without relying on classes, ARIA or a data-tid.
for(let i=0;i<3;i++) document.body.append(document.createElement('div'));
document.body.lastElementChild.innerHTML='<div><div><div></div><div><div></div><div>'+
    '<div>Daily Charger</div><div><button>Back to the game</button></div>'+
    '<div><span>Next prize in:</span><span>12h07m48s</span></div></div></div></div></div>';
const pathOnly=run('');
document.body.lastElementChild.remove();
const rows={
  pathOnly,
  modal:run(modal),
  priority:run(modal+card,'/promotions'),
  moved:run(modal.replace('class="foot-rewards"','class="new-footer"')),
  semantic:run(modal.replace('data-tid="dailyRewards_modal_play_back"','').replace('class="foot-rewards"','')),
  card:run(card,'/promotions'),
  cardMoved:run(card.replace('data-tid="promotion-card-dailyrewards-btn"',''),'/promotions'),
  active:run(card.replace('<button disabled data-tid','<button data-tid'),'/promotions'),
  unrelated:run(card.slice(card.indexOf('<section><h3>Weekly Reward')),'/promotions'),
  fake:run(modal.replace('Daily Charger','Thunder Wheel').replace('data-tid="dailyRewards_modal_play_back"','')),
  expire:run(modal.replace('Next prize in:','Expires in:')),
  hidden:run(modal.replace('class="foot-rewards"','class="foot-rewards" hidden')),
  hiddenTick:run(modal.replace('class="timer"','class="timer" hidden')),
  malformed:run(modal.replace('<span>0</span><span>7</span>','<span>6</span><span>9</span>')),
  zero:run(modal.replace(/<span class="timer">.*?<\/span><\/div>/,'<span class="timer">00h00m00s</span></div>')),
  conflicting:run(modal.replace('</span></div></div>','</span></div><p>Next prize in: 13:00:00</p></div>')),
  offsite:run(modal,'/lobby','stormrush.com.example.org'),
  gate:run(modal+'<form id="challenge-form"></form>'),
};
document.querySelector('#result').textContent=JSON.stringify(rows);
"""
    page = tmp_path / "stormrush.html"
    page.write_text(
        '<!doctype html><meta charset=utf-8><div id=fixture></div><pre id=result></pre>'
        '<script>const SCRIPT=' + json.dumps(DAILY_CHARGER_COUNTDOWN)
        + '; const XPATH=' + json.dumps(api.COUNTDOWN_XPATH) + ';' + fixture + '</script>',
        encoding="utf-8",
    )
    proc = subprocess.run([CHROMIUM, "--headless", "--no-sandbox", "--dump-dom", page.as_uri()],
                          check=True, text=True, capture_output=True, timeout=30)
    rows = json.loads(re.search(r'<pre id="result">(.*?)</pre>', proc.stdout, re.S)[1])
    assert rows == {
        "modal": "12:07:48", "pathOnly": "12:07:48", "priority": "12:07:48", "moved": "12:07:48", "semantic": "12:07:48",
        "card": "07:12:54", "cardMoved": "07:12:54", "active": None, "unrelated": None,
        "fake": None, "expire": None, "hidden": None, "hiddenTick": None, "malformed": None,
        "zero": None, "conflicting": None, "offsite": None, "gate": None,
    }


def test_visible_lobby_timer_reports_unlock_without_leaving_or_clicking():
    driver = Mock()
    channel = Mock(send=AsyncMock())
    with (patch.object(api, "checkpoint_wallet"),
          patch.object(api, "read_daily_charger_countdown", return_value="12:07:48") as read,
          patch.object(api, "WebDriverWait") as wait,
          patch.object(api, "record_claim_countdown") as record):
        asyncio.run(api.claim_stormrush_bonus(None, driver, channel))
    read.assert_called_once_with(driver, api.COUNTDOWN_XPATH)
    record.assert_called_once_with("stormrush", "12:07:48")
    wait.assert_not_called()
    driver.get.assert_not_called()
    assert [c.args[0] for c in channel.send.await_args_list] == [
        "Stormrush Daily Bonus Unavailable.", "Next StormRush Bonus Available in: 12:07:48"]


def test_timer_that_appears_after_opening_reward_does_not_click_collect():
    driver = Mock()
    channel = Mock(send=AsyncMock())
    reward = Mock()
    with (patch.object(api, "checkpoint_wallet"),
          patch.object(api, "read_daily_charger_countdown", side_effect=lambda *_: "07:12:54" if reward.click.called else None),
          patch.object(api, "WebDriverWait") as wait,
          patch.object(api, "record_claim_countdown") as record,
          patch.object(api.asyncio, "sleep", new_callable=AsyncMock)):
        wait.return_value.until.return_value = reward
        asyncio.run(api.claim_stormrush_bonus(None, driver, channel))
    reward.click.assert_called_once()
    wait.assert_called_once()
    record.assert_called_once_with("stormrush", "07:12:54")


@pytest.mark.parametrize("claim_error", [False, True])
def test_countdown_after_the_existing_claim_result_is_reported_once(claim_error):
    driver = Mock()
    channel = Mock(send=AsyncMock())
    reward, claim = Mock(), Mock()
    with (patch.object(api, "checkpoint_wallet"),
          patch.object(api, "read_daily_charger_countdown",
                       side_effect=lambda *_: "23:59:58" if channel.send.await_count else None),
          patch.object(api, "WebDriverWait") as wait,
          patch.object(api, "record_claim_countdown") as record,
          patch.object(api.asyncio, "sleep", new_callable=AsyncMock),
          patch.object(api.discord, "File"),
          patch.object(api.os, "remove")):
        wait.return_value.until.side_effect = [reward, TimeoutException() if claim_error else claim]
        asyncio.run(api.claim_stormrush_bonus(None, driver, channel))
    record.assert_called_once_with("stormrush", "23:59:58")
    assert [c.args[0] for c in channel.send.await_args_list] == [
        "Stormrush Daily Bonus Unavailable." if claim_error else "Stormrush Daily Bonus Claimed!",
        "Next StormRush Bonus Available in: 23:59:58"]


def test_stormrush_countdown_is_saved_as_an_unlock():
    sink = Mock()
    configure_claim_countdown_sink(sink)
    try:
        with patch("balance_gatherer.time.time", return_value=100):
            record_claim_countdown("stormrush", "12:07:48")
            record_claim_countdown("stormrush", "12:07:48", kind="expiry")
        sink.assert_called_once_with("stormrush", 43768)
    finally:
        configure_claim_countdown_sink(None)
