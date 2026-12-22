import asyncio
import base64
import copy
import http.client
import io
import json
import os
import re
import socket
import stat
import tempfile
import unittest
from contextlib import nullcontext
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from dotenv.parser import parse_stream

from casino_credentials import read_login, read_login_pair
from dashboard import Dashboard


CATALOG = [
    {"id": "zula", "name": "Zula", "url": "https://www.zulacasino.com/lobby", "credential_key": "ZULA"},
    {"id": "chanced", "name": "Chanced", "url": "https://chanced.com/", "credential_keys": ["CHANCED_USERNAME", "CHANCED_PASSWORD"]},
    {"id": "dara", "name": "Dara Casino", "url": "https://daracasino.com/", "credential_key": "DARA"},
    {"id": "old", "name": "Historical entry", "url": None, "mode": "legacy"},
]
CONFIG = {
    "bot": {"loop_stagger_seconds": 30, "per_casino_timeout_seconds": 500, "main_tick_sleep_seconds": 5},
    "autoauth": {"enabled": False, "interval_minutes": 720, "run_on_start": False},
    "autodataclear": {"enabled": False, "interval_minutes": 1440, "run_on_start": False},
    "casinos": [{"key": "zula", "display_name": "Zula", "enabled": True, "interval_minutes": 1440}],
}


class DashboardTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        with socket.socket() as reserve:
            reserve.bind(("127.0.0.1", 0))
            self.port = reserve.getsockname()[1]
        self.origin = f"http://127.0.0.1:{self.port}"
        self.env_file = self.root / ".env"
        self.state_file = self.root / "dashboard-state.json"
        self.env_file.write_text("# retain me\nDISCORD_TOKEN=server-only\n\nZULA=old\nZULA=\nOTHER=unchanged")
        vars = patch.dict(os.environ, {
            "DASHBOARD_USERNAME": "admin",
            "DASHBOARD_PASSWORD": "long-test-password",
            "DASHBOARD_HOST": "127.0.0.1",
            "DASHBOARD_PORT": str(self.port),
            "DASHBOARD_ORIGIN": self.origin,
            "DASHBOARD_ENV_PATH": str(self.env_file),
            "DASHBOARD_STATE_PATH": str(self.state_file),
            "DASHBOARD_NAME": "Drake",
            "DASHBOARD_DISCORD_INVITE": "https://discord.gg/example",
            "DASHBOARD_TIMEZONE": "UTC",
        })
        vars.start()
        self.addCleanup(vars.stop)
        self.config = copy.deepcopy(CONFIG)
        self.actions = []
        self.dashboard = self.new_dashboard()
        self.assertTrue(self.dashboard.start())
        self.addCleanup(self.dashboard.stop)

    def new_dashboard(self):
        return Dashboard(lambda: self.config, self.save_config, self.control, catalog=CATALOG)

    def save_config(self, config):
        self.config = config

    def control(self, action):
        self.actions.append(action)
        self.dashboard.publish(state={"start": "running", "pause": "paused", "stop": "stopped"}[action])

    def request(self, method, path, value=None, *, header=True, extra=None):
        headers = {}
        if header:
            token = base64.b64encode(b"admin:long-test-password").decode()
            headers["Authorization"] = "Basic " + token
        if method == "POST":
            headers.update({"Origin": self.origin, "X-Dashboard-Request": "1", "Content-Type": "application/json"})
        headers.update(extra or {})
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        try:
            conn.request(method, path, json.dumps(value) if value is not None else None, headers)
            response = conn.getresponse()
            body = response.read()
            if response.getheader("Content-Type").startswith("application/json") and body:
                body = json.loads(body)
            return response.status, dict(response.getheaders()), body
        finally:
            conn.close()

    def state(self):
        return self.request("GET", "/api/state")[2]

    def test_appearance_assets_are_self_hosted_and_authenticated(self):
        for route in ("/", "/redemptions", "/settings"):
            with self.subTest(route=route):
                status, headers, body = self.request("GET", route)
                self.assertEqual(status, 200)
                self.assertIn(b'/appearance.js', body)
                self.assertIn(b'/appearance.css', body)
                self.assertIn(b'/cupertino.css', body)
                self.assertIn("font-src 'self'", headers["Content-Security-Policy"])
        status, _, stylesheet = self.request("GET", "/appearance.css")
        self.assertEqual(status, 200)
        fonts = re.findall(rb'url\("(/fonts/[^"]+)"\)', stylesheet)
        self.assertEqual(len(fonts), 6)
        for relative in fonts:
            with self.subTest(font=relative):
                status, headers, binary = self.request("GET", relative.decode())
                self.assertEqual(status, 200)
                self.assertEqual(headers["Content-Type"], "font/woff2")
                self.assertEqual(binary[:4], b"wOF2")
        self.assertEqual(self.request("GET", "/appearance.js", header=False)[0], 401)

    def test_font_library_is_opt_in_authenticated_and_cached(self):
        route = "/api/font-library"
        self.assertEqual(self.request("GET", route, header=False)[0], 401)
        raw = self.request("GET", route)[2]
        self.assertGreaterEqual(len(raw["fonts"]), 200)
        self.assertEqual(len({item["id"] for item in raw["fonts"]}), len(raw["fonts"]))
        self.assertTrue(all(set(item) == {"id", "name", "category", "weight"} for item in raw["fonts"]))
        font = raw["fonts"][0]["id"]
        path = "/fonts/library/" + font + ".woff2"
        payload = (Path(__file__).parents[1] / "dashboard/static/fonts/inter-latin-wght-normal.woff2").read_bytes()
        with patch("dashboard.font_library._download", return_value=payload) as get:
            self.assertEqual(self.request("GET", route)[0], 200)
            self.assertEqual(self.request("GET", path)[0], 404)
            self.assertEqual(self.request("POST", route, {"id":font}, header=False)[0], 401)
            self.assertEqual(self.request("POST", route, {"id":font}, extra={"Origin": "https://elsewhere.test"})[0], 403)
            self.assertEqual(self.request("POST", route, {"id":"https://elsewhere.test/font.woff2"})[0], 400)
            self.assertEqual(self.request("POST", route, {"id":font, "url":"https://elsewhere.test/font.woff2"})[0], 400)
            get.assert_not_called()
            self.assertEqual(self.request("POST", route, {"id":font})[2], {"installed":font})
            get.assert_called_once()
            self.assertRegex(get.call_args.args[0], r"^https://fonts\.gstatic\.com/s/.+\.woff2$")
            self.assertEqual(self.request("GET", path, header=False)[0], 401)
            status, headers, body = self.request("GET", path)
            self.assertEqual((status, body), (200, payload))
            self.assertEqual(headers["Content-Type"], "font/woff2")
            self.assertIn("font-src 'self'", headers["Content-Security-Policy"])
            self.assertNotIn("fonts.gstatic.com", headers["Content-Security-Policy"])
            self.assertEqual(self.request("POST", route, {"id":font})[0], 200)
            self.assertEqual(self.request("HEAD", path)[0], 200)
            get.assert_called_once()

    def test_cupertino_uses_the_system_font_without_packaged_apple_assets(self):
        self.assertEqual(self.request("GET", "/cupertino.css", header=False)[0], 401)
        status, headers, css = self.request("GET", "/cupertino.css")
        self.assertEqual(status, 200)
        self.assertTrue(headers["Content-Type"].startswith("text/css"))
        self.assertIn(b"-apple-system", css)
        self.assertNotIn(b"@font-face", css)
        self.assertNotIn(b"url(", css)
        self.assertIn(b'prefers-reduced-transparency:reduce', css)

    def test_rain_glass_assets_are_local_and_authenticated(self):
        for resource, mime in (("/rain-glass.js", "text/javascript"), ("/rain-glass.css", "text/css")):
            with self.subTest(resource=resource):
                self.assertEqual(self.request("GET", resource, header=False)[0], 401)
                status, headers, body = self.request("GET", resource)
                self.assertEqual(status, 200)
                self.assertTrue(headers["Content-Type"].startswith(mime))
                self.assertTrue(body)
        for route in ("/", "/settings", "/redemptions"):
            html = self.request("GET", route)[2]
            self.assertIn(b'/rain-glass.js', html)
            self.assertIn(b'/rain-glass.css', html)

    def test_public_feeds_require_dashboard_auth_and_origin(self):
        fixture = {"updated_at": None, "refreshing": True, "news": [], "freebies": [], "sources": []}
        with patch("dashboard.server.public_feed_state", return_value=fixture) as snapshot:
            self.assertEqual(self.request("GET", "/api/public-feeds", header=False)[0], 401)
            self.assertEqual(self.request(
                "GET", "/api/public-feeds", extra={"Sec-Fetch-Site": "cross-site"}
            )[0], 403)
            self.assertEqual(self.request(
                "GET", "/api/public-feeds", extra={"Origin": "https://not-your-dashboard.test"}
            )[0], 403)
            snapshot.assert_not_called()
            status, headers, payload = self.request(
                "GET", "/api/public-feeds", extra={"Sec-Fetch-Site": "same-origin"}
            )
            self.assertEqual(status, 200)
            self.assertEqual(payload, fixture)
            self.assertIn("no-store", headers["Cache-Control"])
            snapshot.assert_called_once()

    def test_dara_uses_dashboard_credentials_on_next_run_and_clear_wins(self):
        import daraAPI
        channel = SimpleNamespace(send=AsyncMock())
        driver = Mock()
        sign_in = AsyncMock(return_value=daraAPI.UNVERIFIED)
        saved = {"id": "dara", "username": "fresh@example.test", "password": "p:${SHELL}word"}
        with (
            patch.dict(os.environ, {"DARA": "startup:password", "DARACASINO": "legacy:password"}),
            patch.object(daraAPI, "SB", return_value=nullcontext(SimpleNamespace(driver=driver))) as browser,
            patch.object(daraAPI, "_sign_in", sign_in),
            patch.object(daraAPI, "_report", AsyncMock()),
        ):
            code, _, body = self.request("POST", "/api/credentials", saved)
            self.assertEqual(code, 200)
            self.assertNotIn(saved["username"], json.dumps(body))
            self.assertNotIn(saved["password"], json.dumps(body))
            asyncio.run(daraAPI.dara_uc(None, channel))
            sign_in.assert_awaited_once_with(driver, saved["username"], saved["password"])
            self.assertEqual(os.getenv("DARA"), "startup:password")
            self.assertEqual(self.request("POST", "/api/credentials", {"id": "dara", "action": "clear"})[0], 200)
            asyncio.run(daraAPI.dara_uc(None, channel))
            browser.assert_called_once()
            self.assertEqual(read_login("DARA", "DARACASINO"), "")

    def test_split_site_uses_atomic_pair_and_clears_without_restart(self):
        keys = ("CHANCED_USERNAME", "CHANCED_PASSWORD")
        saved = {"id": "chanced", "username": "fresh@example.test", "password": "p:a:ss"}
        with patch.dict(os.environ, dict(zip(keys, ("startup", "old")))):
            self.assertEqual(self.request("POST", "/api/credentials", saved)[0], 200)
            self.assertEqual(read_login_pair(keys), (saved["username"], saved["password"]))
            self.assertEqual(read_login("CHANCED", split=(keys,)), "fresh@example.test:p:a:ss")
            self.assertEqual(self.request("POST", "/api/credentials", {"id": "chanced", "action": "clear"})[0], 200)
            self.assertEqual(read_login_pair(keys), ("", ""))
            self.assertEqual(read_login("CHANCED", split=(keys,)), "")

    def test_catalog_only_credentials_are_reference_only(self):
        payload = {"id": "old", "username": "reference@example.test", "password": "reference-only"}
        self.assertEqual(self.request("POST", "/api/credentials", payload)[0], 200)
        site = next(site for site in self.state()["sites"] if site["id"] == "old")
        self.assertFalse(site["credentials_used_by_bot"])
        self.assertTrue(site["credentials_configured"])
        self.assertEqual(read_login(site["credential_key"]), "reference@example.test:reference-only")
        self.assertNotIn(payload["password"], json.dumps(site))

    def test_auth_and_origin_are_required(self):
        for path in ("/", "/app.js", "/api/state"):
            code, headers, _ = self.request("GET", path, header=False)
            self.assertEqual(code, 401)
            self.assertIn("Basic", headers["WWW-Authenticate"])
        code, headers, _ = self.request("GET", "/api/state", extra={"Host": "other.test"})
        self.assertEqual(code, 403)
        self.assertNotIn("Access-Control-Allow-Origin", headers)
        for headers in ({"Origin": "https://other.test"}, {"X-Dashboard-Request": ""}):
            self.assertEqual(self.request("POST", "/api/control", {"action": "start"}, extra=headers)[0], 403)
        self.assertEqual(self.actions, [])

    def test_basic_auth_requires_the_exact_utf8_credentials_on_every_request(self):
        self.dashboard.stop()
        user, password = "café", "a-long-pass:with-🔑"
        with patch.dict(os.environ, DASHBOARD_USERNAME=user, DASHBOARD_PASSWORD=password):
            self.dashboard = self.new_dashboard()
            self.assertTrue(self.dashboard.start())
            self.addCleanup(self.dashboard.stop)

        def basic(value):
            return "Basic " + base64.b64encode(value.encode()).decode()

        valid = basic(f"{user}:{password}")
        for token in (basic(f"admin:{password}"), basic(f"{user}:{password}x"),
                      basic(f"{user}:{password[:-1]}"), "Basic !!!", "Basic " + "A" * 4100,
                      "Bearer " + valid.split()[1]):
            for method in ("GET", "POST", "HEAD"):
                code, headers, _ = self.request(method, "/api/control", {"action": "start"},
                                                extra={"Authorization": token})
                self.assertEqual(code, 401)
                self.assertIn("Basic", headers["WWW-Authenticate"])
        self.assertEqual(self.actions, [])
        self.assertEqual(self.request("GET", "/api/state", extra={"Authorization": valid})[0], 200)
        self.assertEqual(self.request("GET", "/api/state", header=False)[0], 401)

    def test_local_webfont_is_served_with_the_dashboard_auth_policy(self):
        path = "/fonts/ibm-plex-mono-latin.woff2"
        self.assertEqual(self.request("GET", path, header=False)[0], 401)
        code, headers, body = self.request("GET", path)
        self.assertEqual(code, 200)
        self.assertEqual(headers["Content-Type"], "font/woff2")
        self.assertTrue(body.startswith(b"wOF2"))
        self.assertIn("font-src 'self'", headers["Content-Security-Policy"])
        self.assertEqual(self.request("GET", "/fonts/OFL.txt")[0], 404)

    def test_no_files_or_secrets_are_served(self):
        self.config["discord_token"] = "must-not-leak"
        self.config["bot"]["api_key"] = "must-not-leak-either"
        code, headers, body = self.request("GET", "/api/state")
        self.assertEqual(code, 200)
        self.assertIn("no-store", headers["Cache-Control"])
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        self.assertNotIn("must-not-leak", json.dumps(body))
        for path in ("/.env", "/dashboard-state.json", "/server.py", "/%2e%2e/.env"):
            self.assertEqual(self.request("GET", path)[0], 404)

    def test_credentials_are_write_only_and_preserve_other_settings(self):
        self.assertFalse(self.state()["sites"][0]["credentials_configured"])  # last duplicate wins
        password = "complex' #$word:with\\slashes"
        payload = {"id": "zula", "username": "owner@example.test", "password": password, "credential_key": "DISCORD_TOKEN"}
        code, _, body = self.request("POST", "/api/credentials", payload)
        self.assertEqual(code, 200)
        self.assertTrue(body["sites"][0]["credentials_configured"])
        self.assertNotIn("owner@example.test", json.dumps(body))
        self.assertNotIn("complex", json.dumps(body))
        values = {item.key: item.value for item in parse_stream(io.StringIO(self.env_file.read_text()))}
        self.assertEqual(values["ZULA"], f"owner@example.test:{password}")
        self.assertIn("# retain me\nDISCORD_TOKEN=server-only", self.env_file.read_text())
        self.assertIn("OTHER=unchanged", self.env_file.read_text())
        self.assertEqual(len(re.findall(r"^ZULA=", self.env_file.read_text(), re.M)), 1)
        self.assertEqual(stat.S_IMODE(self.env_file.stat().st_mode), 0o600)
        self.assertEqual(self.request("POST", "/api/credentials", {"id": "zula", "action": "clear"})[0], 200)
        self.assertFalse(self.state()["sites"][0]["credentials_configured"])

    def test_split_credentials_use_exact_catalog_keys(self):
        code, _, body = self.request("POST", "/api/credentials", {
            "id": "chanced", "username": "manager", "password": "pass\\"
        })
        self.assertEqual(code, 200)
        self.assertTrue(body["sites"][1]["credentials_configured"])
        parsed = {item.key: item.value for item in parse_stream(io.StringIO(self.env_file.read_text()))}
        self.assertEqual(parsed["CHANCED_USERNAME"], "manager")
        self.assertEqual(parsed["CHANCED_PASSWORD"], "pass\\")
        self.assertNotIn("CHANCED", parsed)

    def test_rejects_injected_env_lines_and_unsafe_links(self):
        original = self.env_file.read_bytes()
        code, _, _ = self.request("POST", "/api/credentials", {
            "id": "zula", "username": "ok", "password": "secret\nDISCORD_TOKEN=changed"
        })
        self.assertEqual(code, 400)
        self.assertEqual(self.env_file.read_bytes(), original)
        for url in ("javascript:alert(1)", "http://example.test", "https://u:p@remote.test", "https://safe.test\\@evil.test"):
            self.assertEqual(self.request("POST", "/api/sites", {"action":"add", "name":"Other", "url":url})[0], 400)

    def test_sites_reorder_custom_credentials_and_legacy(self):
        code, _, state = self.request("POST", "/api/sites", {
            "action":"add", "name":"My tracker", "url":"https://example.test/lobby",
        })
        self.assertEqual(code, 200)
        legacy, item = state["sites"][-2:]
        self.assertIsNone(legacy["url"])
        self.assertEqual(legacy["mode"], "legacy")
        self.assertFalse(item["supported"])
        self.assertRegex(item["credential_key"], r"^CC_CUSTOM_[A-F0-9]{16}_LOGIN$")
        key = item["id"]
        code, _, state = self.request("POST", "/api/sites", {"action":"move", "id":key, "direction":"up"})
        self.assertEqual(code, 200)
        self.assertEqual(state["sites"][-2]["id"], key)
        self.assertEqual(self.request("POST", "/api/sites", {"action":"remove", "id":"zula"})[0], 200)
        self.assertEqual(self.request("POST", "/api/sites", {"action":"add", "id":"zula"})[0], 200)

    def test_manual_alias_saves_zero_and_clears_exactly_the_requested_field(self):
        self.dashboard.record_countdown("zula", 1800000000)
        self.dashboard.record_balance("zula", balance=2.25, redeemable=2)
        self.dashboard.record_balance("zula", balance=4.5)
        self.assertEqual(self.request("POST", "/api/balance", {
            "id":"chanced", "action":"record", "balance":0, "redeemable":1,
        })[0], 200)
        code, _, state = self.request("POST", "/api/balance", {
            "id":"zula", "action":"override", "balance":0, "redeemable":None,
        })
        self.assertEqual(code, 200)
        first = state["sites"][0]
        self.assertNotIn("balance_override", first)
        self.assertNotIn("redeemable_override", first)
        self.assertEqual(first["recorded_balance"], 0)
        self.assertEqual(first["balance_source"], "manual")
        self.assertIsNone(first["recorded_redeemable"])
        self.assertIsNone(first["redeemable_source"])
        self.assertIsNone(first["redeemable_recorded_at"])
        self.assertEqual(first["available_at"], 1800000000)
        self.assertEqual(state["history"][-1]["total_balance"], 0)
        self.assertEqual(state["history"][-1]["total_redeemable"], 1)
        self.assertEqual(self.new_dashboard().snapshot()["sites"], state["sites"])
        self.assertEqual(stat.S_IMODE(self.state_file.stat().st_mode), 0o600)

    def test_legacy_overrides_become_manual_observations_without_rewriting_history(self):
        old_history = [{"date":"2020-01-01","total_balance":17,"total_redeemable":11}]
        self.state_file.write_text(json.dumps({
            "sites": [{"id":"zula", "recorded_balance":3, "recorded_redeemable":4,
                       "balance_override":0, "redeemable_override":8,
                       "balance_source":"auto", "balance_recorded_at":1234567890,
                       "redeemable_source":"auto", "redeemable_recorded_at":1234567890}],
            "layout": [], "history": old_history, "countdowns_chart_seeded": True,
        }))
        migrated = self.new_dashboard()
        state = migrated.snapshot()
        self.assertEqual(state["history"], old_history)
        row = state["sites"][0]
        self.assertEqual((row["recorded_balance"], row["recorded_redeemable"]), (0, 8))
        self.assertEqual((row["balance_source"], row["redeemable_source"]), ("manual", "manual"))
        self.assertIsNone(row["balance_recorded_at"])
        self.assertIsNone(row["redeemable_recorded_at"])
        self.assertTrue(migrated.record_balance("zula", balance=5))
        after = self.new_dashboard().snapshot()
        self.assertEqual((after["sites"][0]["recorded_balance"], after["sites"][0]["recorded_redeemable"]), (5, 8))
        self.assertEqual((after["sites"][0]["balance_source"], after["sites"][0]["redeemable_source"]), ("auto", "manual"))
        self.assertEqual(after["history"][0:1], old_history)
        self.assertNotIn("balance_override", json.loads(self.state_file.read_text())["sites"][0])
        # An equally valued auto reading still becomes the latest source.
        self.assertTrue(migrated.record_balance("zula", redeemable=8))
        self.assertEqual(migrated.snapshot()["sites"][0]["redeemable_source"], "auto")
        # A later explicit clear persists, with no sticky value to recover.
        migrated._balances({"action":"record", "id":"zula", "redeemable":None})
        cleared = self.new_dashboard().snapshot()["sites"][0]
        self.assertIsNone(cleared["recorded_redeemable"])
        self.assertIsNone(cleared["redeemable_source"])
        self.assertNotIn("redeemable_override", cleared)
        self.assertFalse(migrated.record_balance("untracked", balance=100))
        self.assertFalse(migrated.record_balance("zula"))

    def test_explicitly_clearing_last_measure_retains_history(self):
        self.dashboard.record_balance("zula", balance=3)
        before = self.state()["history"]
        code, _, after = self.request("POST", "/api/balance", {"id":"zula", "action":"record", "balance":None})
        self.assertEqual(code, 200)
        self.assertIsNone(after["sites"][0]["recorded_balance"])
        self.assertEqual(after["history"], before)

    def test_layout_status_and_config_callbacks(self):
        self.dashboard.publish(connected=True)
        code, _, state = self.request("POST", "/api/control", {"action": "pause"})
        self.assertEqual(code, 200)
        self.assertEqual(state["bot"]["state"], "paused")
        self.assertTrue(state["discord"]["connected"])
        self.assertEqual(self.actions, ["pause"])
        layout = [{"id":"one", "type":"trend", "pinned":True, "zone":"top", "include_overrides":True}]
        self.assertEqual(self.request("POST", "/api/layout", {"layout": layout})[2]["layout"], layout)
        config = copy.deepcopy(CONFIG)
        config["casinos"][0]["interval_minutes"] = 0.5
        self.assertEqual(self.request("POST", "/api/config", {"config": config})[0], 200)
        self.assertEqual(self.config["casinos"][0]["interval_minutes"], 0.5)
        config["bot"]["DISCORD_TOKEN"] = "not-allowed"
        self.assertEqual(self.request("POST", "/api/config", {"config": config})[0], 400)

    def test_callback_user_errors_do_not_expose_exception_values(self):
        def offline(_):
            raise ValueError("Discord is offline. Wait for the bot to reconnect.")
        self.dashboard._request_control = offline
        code, _, body = self.request("POST", "/api/control", {"action": "start"})
        self.assertEqual(code, 409)
        self.assertIn("Discord is offline", body["error"])
        def invalid(_):
            raise ValueError("secret must not be sent")
        self.dashboard._config_write = invalid
        code, _, body = self.request("POST", "/api/config", {"config": CONFIG})
        self.assertEqual(code, 400)
        self.assertNotIn("secret", body["error"])

    def test_redemptions_private_editable_and_independent_of_sites(self):
        for path in ("/redemptions", "/redemptions.js", "/redemptions.css", "/api/redemptions"):
            self.assertEqual(self.request("GET", path, header=False)[0], 401)
        path = "/api/redemptions"
        draft = {"action": "add", "site": "Zula", "kind": "redemption", "date": "2026-12-05",
                 "amount": "123.45", "status": "pending", "note": "owner-only note"}
        self.assertEqual(self.request("POST", path, draft, extra={"Origin": "https://outside.test"})[0], 403)
        code, _, ledger = self.request("POST", path, draft)
        self.assertEqual(code, 200)
        entry = ledger["entries"][0]
        self.assertEqual(entry["amount_cents"], 12345)
        self.assertEqual(entry["status"], "pending")
        self.assertNotIn("owner-only note", json.dumps(self.state()))
        self.assertEqual(self.request("POST", "/api/sites", {"action": "remove", "id": "zula"})[0], 200)
        self.assertEqual(self.new_dashboard().redemption_snapshot()["entries"], [entry])
        edited = dict(draft, action="update", id=entry["id"], amount="120.01", status="cleared")
        code, _, ledger = self.request("POST", path, edited)
        self.assertEqual(code, 200)
        self.assertEqual((ledger["entries"][0]["amount_cents"], ledger["entries"][0]["status"]), (12001, "cleared"))
        code, _, ledger = self.request("POST", path, {"action": "remove", "id": entry["id"]})
        self.assertEqual(code, 200)
        self.assertEqual(ledger["entries"], [])
        self.assertEqual(stat.S_IMODE(self.state_file.stat().st_mode), 0o600)

    def test_home_redemptions_summary_shows_payouts_and_realized_profit_only(self):
        self.assertEqual(self.state()["redemption_summary"],
                         {"pending_cents": 0, "cleared_cents": 0, "net_cents": 0})
        draft = {"action": "add", "site": "Private ledger casino", "date": "2026-12-05",
                 "note": "Private ledger note"}
        path = "/api/redemptions"
        pending_id = None
        for kind, status, amount in (
                ("redemption", "pending", "123.45"), ("redemption", "cleared", "90.10"),
                ("purchase", "cleared", "75.12"), ("fee", "cleared", "3.28"),
                ("refund", "cleared", "2.25"), ("purchase", "pending", "46.01"),
                ("refund", "pending", "5.00")):
            code, _, reply = self.request("POST", path, dict(draft, kind=kind, status=status, amount=amount))
            self.assertEqual(code, 200)
            if kind == "redemption" and status == "pending":
                pending_id = reply["entries"][0]["id"]
        snapshot = self.state()
        self.assertEqual(snapshot["redemption_summary"],
                         {"pending_cents": 12345, "cleared_cents": 9010, "net_cents": 1395})
        self.assertNotIn("Private ledger", json.dumps(snapshot))
        code, _, _ = self.request("POST", path, dict(draft, action="update", id=pending_id,
                                    kind="redemption", status="cleared", amount="123.45"))
        self.assertEqual(code, 200)
        self.assertEqual(self.state()["redemption_summary"],
                         {"pending_cents": 0, "cleared_cents": 21355, "net_cents": 13740})
        panel = {"id": "redemptions-summary", "width": 5, "height": 2}
        code, _, snapshot = self.request("POST", "/api/workspace", {"page": "home", "widgets": [panel]})
        self.assertEqual(code, 200)
        self.assertEqual(snapshot["workspace"]["home"], [panel])

    def test_projection_only_returns_daily_cleared_net(self):
        path = "/api/projection?month=2028-02"
        self.assertEqual(self.request("GET", path, header=False)[0], 401)
        self.assertEqual(self.request("GET", path, extra={"Host": "other.test"})[0], 403)
        for month in ("2028-13", "0000-02", "2028-2", "2028-02&month=2028-03"):
            self.assertEqual(self.request("GET", "/api/projection?month=" + month)[0], 400)
        draft = {"action": "add", "site": "Private casino", "date": "2028-02-03",
                 "status": "cleared", "note": "Private note"}
        for kind, amount, changes in (
                ("redemption", "120.01", {}), ("purchase", "25", {}), ("fee", "1.01", {}),
                ("refund", "3", {}), ("redemption", "1000", {"status": "pending"}),
                ("redemption", "1000", {"date": "2028-03-01"}),
                ("redemption", "5", {"date": "2028-02-29"}),
                ("purchase", "5", {"date": "2028-02-29"})):
            row = dict(draft, kind=kind, amount=amount)
            row.update(changes)
            self.assertEqual(self.request("POST", "/api/redemptions", row)[0], 200)
        totals = [None] * 29
        totals[2] = 9700
        totals[28] = 0
        self.assertEqual(self.request("GET", path)[2], {"month": "2028-02", "net_cents_by_day": totals})
        panel = {"id": "projection", "width": 7, "height": 4}
        body = {"page": "home", "widgets": [panel]}
        code, _, state = self.request("POST", "/api/workspace", body)
        self.assertEqual(code, 200)
        self.assertEqual(state["workspace"]["home"], [panel])

    def test_ledger_rejects_imprecise_usd_and_invalid_dates(self):
        draft = {"action": "add", "site": "Any casino", "kind": "fee", "date": "2026-12-05",
                 "amount": "10", "status": "cleared"}
        for changes in ({"amount": "1.234"}, {"amount": "0"}, {"amount": 10}, {"amount": "1e2"},
                        {"date": "2026-02-29"}, {"date": "20261205"}, {"kind": "other"}, {"site": ""}):
            self.assertEqual(self.request("POST", "/api/redemptions", dict(draft, **changes))[0], 400)
        self.assertEqual(self.request("GET", "/api/redemptions")[2]["entries"], [])

    def test_site_reorder_requires_exact_unique_permutation(self):
        path = "/api/sites"
        for wrong in (["zula", "zula", "old"], ["zula"], ["zula", "chanced", {}], ["old", "zula", "unknown"]):
            self.assertEqual(self.request("POST", path, {"action": "reorder", "ids": wrong})[0], 400)
        self.assertEqual([s["id"] for s in self.state()["sites"]], ["zula", "chanced", "dara", "old"])
        order = ["old", "zula", "dara", "chanced"]
        code, _, state = self.request("POST", path, {"action": "reorder", "ids": order})
        self.assertEqual(code, 200)
        self.assertEqual([s["id"] for s in state["sites"]], order)
        self.assertEqual([s["id"] for s in self.new_dashboard().snapshot()["sites"]], order)

    def test_countdowns_chart_seed_migrates_only_once(self):
        self.assertTrue(any(row["type"] == "countdowns" for row in self.state()["layout"]))
        self.state_file.write_text(json.dumps({"sites": [], "history": [], "layout": []}))
        migrated = self.new_dashboard()
        self.assertEqual(migrated.snapshot()["layout"][0]["type"], "countdowns")
        migrated._layout({"layout": []})
        self.assertEqual(self.new_dashboard().snapshot()["layout"], [])
        chart = {"id": "custom-countdown", "type": "countdowns", "zone": "main", "pinned": True,
                 "include_overrides": False}
        self.assertEqual(self.request("POST", "/api/layout", {"layout": [chart]})[2]["layout"], [chart])

    def test_latest_successful_writer_wins_independently_per_measure(self):
        self.dashboard.record_balance("zula", balance=5, redeemable=2)
        self.dashboard.record_balance("zula", balance=7)
        self.dashboard.record_balance("chanced", balance=3)
        state = self.state()
        zula = next(site for site in state["sites"] if site["id"] == "zula")
        self.assertEqual((zula["recorded_balance"], zula["recorded_redeemable"]), (7, 2))
        self.assertEqual((zula["balance_source"], zula["redeemable_source"]), ("auto", "auto"))
        self.assertGreater(zula["balance_recorded_at"], 0)
        self.assertEqual(len(state["history"]), 1)
        self.assertEqual(state["history"][-1]["total_balance"], 10)
        _, _, manual = self.request("POST", "/api/balance", {
            "action":"record", "id":"zula", "balance":55, "redeemable":1,
        })
        self.assertEqual((manual["sites"][0]["recorded_balance"], manual["sites"][0]["recorded_redeemable"]), (55, 1))
        self.assertEqual((manual["sites"][0]["balance_source"], manual["sites"][0]["redeemable_source"]), ("manual", "manual"))
        self.assertTrue(self.dashboard.record_balance("zula", balance=9))
        self.request("POST", "/api/balance", {"action": "record", "id": "chanced", "balance": 4})
        state = self.state()
        zula = next(site for site in state["sites"] if site["id"] == "zula")
        chanced = next(site for site in state["sites"] if site["id"] == "chanced")
        self.assertEqual((zula["recorded_balance"], zula["recorded_redeemable"]), (9, 1))
        self.assertEqual((zula["balance_source"], zula["redeemable_source"]), ("auto", "manual"))
        self.assertEqual(chanced["balance_source"], "manual")
        self.assertEqual(state["history"][-1]["total_balance"], 13)
        self.assertEqual(self.request("POST", "/api/balance", {"action":"record", "id":"zula", "redeemable":-1})[0], 400)
        self.assertEqual(self.state()["sites"][0], zula)
        self.assertTrue(self.dashboard.record_balance("zula", redeemable=0))
        state = self.state()
        self.assertEqual((state["sites"][0]["recorded_balance"], state["sites"][0]["recorded_redeemable"]), (9, 0))

    def test_updater_is_private_and_host_commands_cannot_be_submitted(self):
        path = "/api/update"
        self.assertEqual(self.request("GET", path, header=False)[0], 401)
        self.assertEqual(self.request("GET", "/updater.js", header=False)[0], 401)
        self.assertEqual(self.request("GET", path)[2], {"enabled": False, "phase": "offline"})
        self.assertEqual(self.request("POST", path, {"action": "check"}, extra={"Origin": "https://outside.test"})[0], 403)
        self.assertEqual(self.request("POST", path, {"action": "check"})[0], 400)
        import time
        status = self.root / ".casinoclaim-update-status.json"
        status.write_text(json.dumps({"phase": "idle", "heartbeat": int(time.time())}))
        self.assertEqual(self.request("POST", path, {"action": "check", "image": "evil:latest"})[0], 400)
        self.assertEqual(self.request("POST", path, {"action": "check"})[2]["phase"], "queued")
        self.assertEqual(self.request("POST", path, {"action": "check"})[0], 400)
        self.assertEqual(self.request("GET", path)[2]["phase"], "queued")

    def test_workspace_retains_order_and_size_for_each_page(self):
        self.assertEqual(self.state()["workspace"], {})
        self.assertFalse(self.state_file.exists())
        layout = self.state()["layout"]
        chart_id = f"chart:{layout[0]['id']}"
        home = [
            {"id": chart_id, "width": 7, "height": 5},
            {"id": "summary", "width": 12, "height": 1},
            {"id": "sites", "width": 8, "height": 2},
        ]
        ledger = [
            {"id": "entries", "width": 9, "height": 5},
            {"id": "metrics", "width": 3, "height": 2},
        ]
        path = "/api/workspace"
        code, _, state = self.request("POST", path, {"page": "home", "widgets": home})
        self.assertEqual(code, 200)
        self.assertEqual(state["workspace"], {"home": home})
        self.assertEqual(state["layout"], layout)
        code, _, state = self.request("POST", path, {"page": "redemptions", "widgets": ledger})
        self.assertEqual(code, 200)
        self.assertEqual(state["workspace"], {"home": home, "redemptions": ledger})
        self.assertEqual(self.new_dashboard().snapshot()["workspace"], state["workspace"])
        self.assertEqual(stat.S_IMODE(self.state_file.stat().st_mode), 0o600)
        code, _, state = self.request("POST", "/api/layout", {"layout": layout[1:]})
        self.assertEqual(code, 200)
        self.assertEqual(state["workspace"], {"home": home[1:], "redemptions": ledger})

    def test_workspace_auth_and_strict_page_widget_schema(self):
        for path in ("/workspace.js", "/visuals.js", "/workbench.css"):
            self.assertEqual(self.request("GET", path, header=False)[0], 401)
        valid = {"id": "summary", "width": 12, "height": 2}
        body = {"page": "home", "widgets": [valid]}
        path = "/api/workspace"
        self.assertEqual(self.request("POST", path, body, header=False)[0], 401)
        self.assertEqual(self.request("POST", path, body, extra={"Origin": "https://outside.test"})[0], 403)
        for candidate in (
            dict(body, page=[]), dict(body, page="elsewhere"), dict(body, extra="not allowed"),
            dict(body, page="redemptions"), dict(body, widgets=[valid, valid]),
            dict(body, widgets=[dict(valid, width=True)]),
            dict(body, widgets=[dict(valid, width=3.5)]),
            dict(body, widgets=[dict(valid, width=13)]),
            dict(body, widgets=[dict(valid, height=0)]),
            dict(body, widgets=[dict(valid, height=9)]),
            dict(body, widgets=[dict(valid, extra=1)]),
            dict(body, widgets=[dict(valid, id="chart:missing")]),
            dict(body, widgets=[valid] * 33),
        ):
            with self.subTest(candidate=candidate):
                self.assertEqual(self.request("POST", path, candidate)[0], 400)
        self.assertEqual(self.state()["workspace"], {})

    def test_workspace_keeps_existing_store_read_only_until_a_change(self):
        previous = json.dumps({"sites": [], "history": [], "layout": [], "countdowns_chart_seeded": True})
        self.state_file.write_text(previous)
        reopened = self.new_dashboard()
        self.assertEqual(reopened.snapshot()["workspace"], {})
        self.assertEqual(self.state_file.read_text(), previous)

    def test_absent_password_disables_server(self):
        with patch.dict(os.environ, {"DASHBOARD_PASSWORD": ""}):
            self.assertFalse(self.new_dashboard().start())


if __name__ == "__main__":
    unittest.main()
