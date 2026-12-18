"""Exercise Yay’s currently shipped Daily Bonus DOM scan in local Chromium."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

import yaycasinoAPI as api


CHROMIUM = os.getenv("REALPRIZE_CHROMIUM") or shutil.which("chromium") or shutil.which("google-chrome")


@unittest.skipUnless(CHROMIUM, "Chromium is required for Yay login DOM fixtures")
class YayCountdownDOMTests(unittest.TestCase):
    def test_countdown_is_scoped_to_the_locked_daily_card(self):
        with TemporaryDirectory() as folder:
            page = Path(folder) / "fixture.html"
            page.write_text("""<!doctype html><meta charset="utf-8">
<div id="surface"></div><pre id="result"></pre><script>
function scan(xpath) {
""" + api._DAILY_TIMER_SCAN + """
}
const surface = document.getElementById('surface');
const readings = [];
const timer = '<div class="daily-bonus-rolling-timers"><div class="countdown-timer default-theme">Unlocks in <span>21h</span> <span>26m</span> <span>58s</span></div></div>';
const card = '<div class="coinsItem coin-store-serial-daily-bonus-box"><div>Daily Bonus</div><div>15,000 + 1.50</div><button disabled>Collect</button><button>More Coins</button></div>';
const gift = '<article><h3>Google Connect</h3><div class="countdown-timer">Unlocks in 1h</div><button disabled>Collect</button></article>';
const wrapper = (t, c) => '<section class="daily-bonus-box-wrap" data-sentry-component="DailyBonusBox">' + t + c + '</section>';
function check(value) {
    surface.innerHTML = value;
    readings.push(scan('//*[@id="legacy-clock"]'));
}
check(wrapper(timer, card) + gift);
check(wrapper(timer, card.replace(' disabled', '')) + gift);
check(wrapper(timer, card.replace(' disabled', ' aria-disabled="true"')) + gift);
check(gift);
check(wrapper(timer.replace('default-theme"', 'default-theme" hidden'), card));
check(wrapper('<span id="legacy-clock">Unlocks in 4h 2m 1s</span>', card));
check('<section><h3>Weekly Reward</h3><span id="legacy-clock">Unlocks in 4h</span><button disabled>Collect</button></section>');
check(wrapper(timer + timer.replace('21h', '20h'), card));
check(wrapper(timer + '<div class="countdown-timer">Unlocks in 3h</div>', card));
document.getElementById('result').textContent = JSON.stringify(readings);
</script>""")
            output = subprocess.run(
                [CHROMIUM, "--headless", "--no-sandbox", "--disable-gpu",
                 "--disable-dev-shm-usage", "--disable-background-networking",
                 f"--user-data-dir={folder}/profile", "--dump-dom", page.as_uri()],
                check=True, capture_output=True, text=True, timeout=30,
            ).stdout
        result = json.loads(re.search(r'<pre id="result">(.*?)</pre>', output, re.S).group(1))
        self.assertEqual(result, [
            ["Unlocks in 21h 26m 58s"],
            [],
            ["Unlocks in 21h 26m 58s"],
            [],
            [],
            ["Unlocks in 4h 2m 1s"],
            [],
            ["Unlocks in 21h 26m 58s", "Unlocks in 20h 26m 58s"],
            ["Unlocks in 21h 26m 58s"],
        ])
