"""Use Chromium to test the real DOM scan on local pages, without an account."""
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
class YayLoginDOMTests(unittest.TestCase):
    def test_form_candidates_and_verification_text(self):
        scan = api._LOGIN_SCAN[api._LOGIN_SCAN.index("const norm"):].replace(
            "location.pathname", "(window.yayFixturePath || '/login')",
        )
        with TemporaryDirectory() as folder:
            page = Path(folder) / "fixture.html"
            page.write_text("""<!doctype html><meta charset="utf-8">
<div id="surface"></div><pre id="result"></pre><script>
const scan = () => {
""" + scan + """
};
const output = [];
function check(markup) {
  document.getElementById('surface').innerHTML = markup;
  output.push(JSON.parse(JSON.stringify(scan(), (_, v) => v instanceof Element ? v.id : v)));
}
const classic = '<form><label>Email<input id="emailAddress"></label><label>Password<input id="password" type="password"></label><button id="submit">Log in</button><button type="button">Log in with Google</button><button type="button">Log In with an Email Link</button></form>';
check(classic);
check('<form><label>Email<input type="email" id="new-email"></label><label>Password<input type="password" autocomplete="current-password" id="new-password"></label><button id="sign-in" type="submit">Sign in</button></form>');
check('<div role="form"><label for="alias">Email address</label><input id="alias"><input type="password" id="secret"><button id="go">Log in</button></div>');
check(classic.replace('<button id="submit">', '<button id="submit" disabled>'));
check(classic + '<p role="alert">Please complete the verification</p>');
check(classic + '<p role="alert" hidden>Please complete the verification</p>');
check(classic + '<iframe title="Cloudflare widget" srcdoc="fixture"></iframe>');
check(classic.replace('<form>', '<form action="https://other.example/">'));
check(classic.replace('id="password" type="password"', 'id="password" type="password" autocomplete="new-password"'));
check(classic.replace('id="emailAddress"', 'id="emailAddress" disabled'));
check(classic + classic);
window.yayFixturePath = '/lobby';
check('<nav><button>Get Coins</button></nav>');
check('<nav><button>Get Coins</button><a>Log in</a></nav>');
check('<main>Loading</main>');
check('<nav><a>Sign out</a></nav><p>Please complete the verification</p>');
check('<nav><a>Sign out</a></nav><input type="password" disabled>');
window.yayFixturePath = '/login';
check('<nav><button>Get Coins</button></nav>');
check(classic + '<p role="alert">Incorrect password</p>');
document.getElementById('result').textContent = JSON.stringify(output);
</script>""")
            output = subprocess.run(
                [CHROMIUM, "--headless", "--no-sandbox", "--disable-gpu",
                 "--disable-dev-shm-usage", "--disable-background-networking",
                 f"--user-data-dir={folder}/profile", "--dump-dom", page.as_uri()],
                check=True, capture_output=True, text=True, timeout=30,
            ).stdout
        values = json.loads(re.search(r'<pre id="result">(.*?)</pre>', output, re.S).group(1))
        classic = {"email": "emailAddress", "password": "password", "submit": "submit", "ready": True}
        self.assertEqual([{k: v for k, v in row.items() if k not in ("signedIn", "rejected")} for row in values[:11]], [
            {"verification": False, "form": classic},
            {"verification": False, "form": {"email": "new-email", "password": "new-password", "submit": "sign-in", "ready": True}},
            {"verification": False, "form": {"email": "alias", "password": "secret", "submit": "go", "ready": True}},
            {"verification": False, "form": {**classic, "ready": False}},
            {"verification": True, "form": classic},
            {"verification": False, "form": classic},
            {"verification": False, "form": classic},
            {"verification": False, "form": None},
            {"verification": False, "form": None},
            {"verification": False, "form": None},
            {"verification": False, "form": None},
        ])
        self.assertEqual([v["signedIn"] for v in values[11:]], [True, False, False, False, False, False, False])
        self.assertEqual([v["rejected"] for v in values[11:]], [False, False, False, False, False, False, True])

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
