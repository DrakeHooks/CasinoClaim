"""Run the actual candidacy script against local HTML (no casino session)."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest

import realprizeAPI as api


CHROMIUM = os.getenv("REALPRIZE_CHROMIUM") or shutil.which("chromium") or shutil.which("google-chrome")


@unittest.skipUnless(CHROMIUM, "Chromium is required for RealPrize DOM fixtures")
class RealPrizePopupDOMTests(unittest.TestCase):
    def test_post_login_dom_states(self):
        # Fixtures are loaded from disk and scanned synchronously while parsing.
        scan = (api._DAILY_SCAN.replace("if (!sameSite)", "if (false)", 1)
                .replace("location.pathname", "'/'").replace("document.readyState === 'complete'", "true"))
        with TemporaryDirectory() as folder:
            page = Path(folder) / "fixture.html"
            page.write_text("""<!doctype html><meta charset="utf-8">
<style>
[role=dialog], [role=alertdialog], .modal {
  position: fixed; top: 80px; left: 80px; width: 460px; height: 245px;
  padding: 20px; background: white;
}
#promo, #next { z-index: 2; }
#banner { position: fixed; left: 100px; top: 150px; background: white; z-index: 3; }
</style>
<div id="surface"></div><pre id="result"></pre><script>
const scan = () => {
""" + scan + """
};
const surface = document.getElementById('surface');
const result = [];
const daily = '<div role="dialog" aria-label="Daily Prize"><button id="collect">Collect</button></div>';
const promo = '<div id="promo" role="dialog"><h2>Special Offer</h2><button id="buy">Buy Now</button><button id="close" aria-label="Close dialog">×</button></div>';
const banner = '<aside id="banner">We use cookies <button id="accept">Accept All</button><button id="reject">Reject All</button></aside>';
function check(markup) {
  surface.innerHTML = markup;
  result.push(JSON.parse(JSON.stringify(scan(), (_, value) => value instanceof Element ? value.id : value)));
}
check(daily + promo + banner);
check(daily + promo);
check(daily);
check('<div role="dialog"><h2>Daily Prize</h2><button disabled>Collected</button></div>');
check(daily + '<div id="next" class="modal"><h2>What is new</h2><button id="x" title="Close">×</button></div>');
check(daily + '<div id="next" role="dialog"><h2>Message of the day</h2><button id="unrelated">Continue</button></div>');
check(daily + '<div id="next" role="dialog"><h2>New notice</h2><button id="later">Not now</button></div>');
check(daily + '<div id="next" role="alertdialog"><h2>Verify your location</h2><button aria-label="Close">×</button></div>');
check(daily + '<div id="next" role="dialog"><h2>Cookie preferences</h2><button>Accept All</button></div>');
check(daily + '<div id="next" role="dialog"><h2>Special Offer</h2><button aria-label="Close">×</button><button aria-label="Close">×</button></div>');
check(daily + '<div id="next" role="dialog" hidden><h2>Special Offer</h2><button aria-label="Close">×</button></div>');
check(daily + '<div id="next" role="dialog"><h2>Updated terms of use</h2><button aria-label="Close">×</button></div>');
check(daily + '<div id="next" role="dialog"><h2>Checkout</h2><button aria-label="Close">×</button></div>');
check(daily + '<div id="next" role="dialog"><h2>Anyone there?</h2><iframe title="Security Challenge" srcdoc="local" style="height:80px"></iframe><button aria-label="Close">×</button></div>');
check(daily + '<div id="next" role="dialog"><h2>New notice</h2><a href="https://example.test/" aria-label="Close">×</a></div>');
check('<div role="dialog"><h2>Success</h2><p>Daily Prize was collected</p></div>');
check('<header><button data-test="top-bar-menu-button">Account</button></header><main>Lobby</main>');
check('<header><button data-test="top-bar-menu-button">Account</button><a href="#!login">Log In</a></header>');
check('<header><button data-test="top-bar-menu-button">Account</button></header><main aria-busy="true">Loading</main>');
check('<main>Loading</main>');
check('<div role="dialog" aria-label="Day 7 Reward"><p>No purchase necessary</p><button id="seventh">Collect</button></div>');
check('<div role="dialog"><h2>Day Seven Bonus</h2><button id="spin">Spin wheel</button><button id="seventh">Collect</button></div>');
check('<div role="dialog"><h2>Day 7 Prize</h2><p>Prize was successfully collected</p></div>');
check('<div role="dialog"><h2>Day 7 Reward</h2><p>Free reward</p><button>Collect</button><button>Claim</button></div>');
check('<div role="dialog"><h2>Day 7 Reward</h2><p>Free reward</p><form><button>Collect</button></form></div>');
check('<div role="dialog"><h2>Day 7 Reward</h2><button>Collect</button></div>');
document.getElementById('result').textContent = JSON.stringify(result);
</script>""")
            output = subprocess.run(
                [CHROMIUM, "--headless", "--no-sandbox", "--disable-gpu",
                 "--disable-dev-shm-usage", "--disable-background-networking",
                 f"--user-data-dir={folder}/profile", "--dump-dom", page.as_uri()],
                check=True, capture_output=True, text=True, timeout=30,
            ).stdout
        data = json.loads(re.search(r'<pre id="result">(.*?)</pre>', output, re.S).group(1))
        expected = [
            ("popup", {"kind": "cookie consent", "element": "reject"}),
            ("popup", {"kind": "promotion", "element": "close"}),
            ("candidate", {"phase": "daily", "element": "collect"}),
            ("collected", True),
            ("popup", {"kind": "unrecognized dialog", "element": "x"}),
            ("popup", {"kind": "unrecognized dialog", "element": None}),
            ("popup", {"kind": "unrecognized dialog", "element": "later"}),
            ("manual", "verification or account prompt"),
            ("popup", {"kind": "cookie consent", "element": None}),
            ("popup", {"kind": "promotion", "element": None}),
            ("candidate", {"phase": "daily", "element": "collect"}),
            ("manual", "verification or account prompt"),
            ("manual", "payment or redemption prompt"),
            ("manual", "verification or account prompt"),
            ("popup", {"kind": "unrecognized dialog", "element": None}),
            ("receipts", ["success daily prize was collected"]),
            ("lobbyReady", True),
            ("lobbyReady", False),
            ("lobbyReady", False),
            ("lobbyReady", False),
            ("followUp", {"element": "seventh", "ambiguous": False, "confirmed": False}),
            ("followUp", {"blocked": True}),
            ("followUp", {"element": None, "ambiguous": False, "confirmed": True}),
            ("followUp", {"element": None, "ambiguous": True, "confirmed": False}),
            ("followUp", {"element": None, "ambiguous": False, "confirmed": False}),
            ("followUp", {"element": None, "ambiguous": False, "confirmed": False}),
        ]
        self.assertEqual(len(data), len(expected))
        for i, (state, (key, value)) in enumerate(zip(data, expected)):
            with self.subTest(fixture=i):
                actual = state[key]
                if key == "popup":
                    actual = {k: actual.get(k) for k in value}
                self.assertEqual(actual, value)
                if key in ("popup", "manual"):
                    self.assertNotIn("candidate", state)
