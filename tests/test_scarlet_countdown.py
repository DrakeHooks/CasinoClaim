"""Offline regression for Scarlet Sands' Daily Blaze countdown."""
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

import balance_gatherer as wallets
from dashboard.bot_bridge import countdown_event
import scarletsandsAPI as scarlet
from scarlet_countdown import DAILY_BLAZE_COUNTDOWN

CHROMIUM = os.getenv("BALANCE_CHROMIUM") or shutil.which("chromium")


class ScarletHandoffTests(unittest.IsolatedAsyncioTestCase):
    async def test_uses_locked_timer_before_click_or_refresh_and_updates_dashboard(self):
        driver, channel, sink = Mock(), Mock(send=AsyncMock()), Mock()
        wallets.configure_claim_countdown_sink(sink)
        self.addCleanup(wallets.configure_claim_countdown_sink, None)
        with (patch.object(scarlet, "observe_site_access", return_value=None),
              patch.object(scarlet, "countdown_observation", side_effect=[("empty", None), ("timer", "21:52:05")]),
              patch.object(scarlet.asyncio, "sleep", new_callable=AsyncMock),
              patch.object(wallets.time, "time", return_value=100)):
            await scarlet.claim_scarletsands_bonus(None, driver, channel)
        driver.refresh.assert_not_called()
        driver.find_element.assert_not_called()
        messages = [args[0] for args, _ in channel.send.await_args_list]
        self.assertEqual(messages, [
            "Scarlet Sands Daily Bonus Unavailable.", "Next Scarlet Sands Bonus Available in: 21:52:05"])
        sink.assert_called_once_with("scarletsands", 78825)
        self.assertEqual(countdown_event(messages[1], 100), ("scarletsands", 78825))


@unittest.skipUnless(CHROMIUM, "Chromium not installed")
class ScarletDOMTests(unittest.TestCase):
    def test_locked_next_in_and_semantic_fallback_ignore_offers_and_gates(self):
        checks = r"""
const loc = {protocol:'https:', port:'', hostname:'scarletsands.com', pathname:'/promotions'};
const read = new Function('location', DOM).bind(null, loc);
const target = document.querySelector('#target');
const outputs = [];
target.innerHTML = '<article><h3>Special Offer</h3><button>Next in 00:10:00</button></article>'+
    '<div class="card daily-login" data-tid="promo-daily-login-card"><h3>The Daily Blaze</h3>'+
    '<button class="a-button primary size-md disabled btn" data-tid="promo-daily-login-button">Next in 21:52:05</button></div>';
outputs.push(read());
target.innerHTML = '<div><h3>Daily Blaze</h3><div><button disabled><span>Next in</span> <strong>9:52:06</strong></button></div></div>'+
    '<article><h3>Scarlet Wheel</h3><p>Next in 00:10:00</p></article>';
outputs.push(read());
target.innerHTML += '<div><h3>Daily Blaze</h3><time>Available again in 10:00:00</time></div>';
outputs.push(read());
target.innerHTML = '<div><h3>Desert Dice</h3><button>Next in 05:02:03</button></div>';
outputs.push(read());
target.innerHTML = '<h1>Security verification</h1><button data-tid="promo-daily-login-button">Next in 00:02:03</button>';
outputs.push(read());
loc.hostname = 'other.example';
outputs.push(read());
document.querySelector('#out').textContent = JSON.stringify(outputs);
"""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "scarlet.html"
            path.write_text('<!doctype html><meta charset="utf-8"><div id=target></div><pre id=out></pre>'
                            '<script>const DOM=' + json.dumps(DAILY_BLAZE_COUNTDOWN) + ';' + checks + '</script>')
            proc = subprocess.run([CHROMIUM, "--headless", "--no-sandbox", "--dump-dom", str(path)],
                                  check=True, capture_output=True, text=True, timeout=30)
        match = re.search(r'<pre id="out">(.*?)</pre>', proc.stdout, re.S)
        self.assertTrue(match and match[1], proc.stderr)
        self.assertEqual(json.loads(match[1]), [
            {"state":"timer","value":"21:52:05"}, {"state":"timer","value":"09:52:06"},
            {"state":"conflict"}, {"state":"empty"}, {"state":"protected"}, {"state":"other"},
        ])
