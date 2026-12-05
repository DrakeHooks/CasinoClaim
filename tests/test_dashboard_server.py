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
from pathlib import Path
from unittest.mock import patch

from dotenv.parser import parse_stream

from dashboard import Dashboard


CATALOG = [
    {"id": "zula", "name": "Zula", "url": "https://www.zulacasino.com/lobby", "credential_key": "ZULA"},
    {"id": "chanced", "name": "Chanced", "url": "https://chanced.com/", "credential_keys": ["CHANCED_USERNAME", "CHANCED_PASSWORD"]},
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

    def test_overrides_are_not_records_and_telemetry_is_partial(self):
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
        self.assertEqual(first["balance_override"], 0)
        self.assertIsNone(first["redeemable_override"])
        self.assertEqual(first["recorded_balance"], 4.5)
        self.assertEqual(first["recorded_redeemable"], 2)
        self.assertEqual(first["available_at"], 1800000000)
        self.assertEqual(state["history"][-1]["total_balance"], 4.5)
        self.assertEqual(state["history"][-1]["total_redeemable"], 3)
        self.assertEqual(self.new_dashboard().snapshot()["sites"], state["sites"])
        self.assertEqual(stat.S_IMODE(self.state_file.stat().st_mode), 0o600)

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

    def test_absent_password_disables_server(self):
        with patch.dict(os.environ, {"DASHBOARD_PASSWORD": ""}):
            self.assertFalse(self.new_dashboard().start())


if __name__ == "__main__":
    unittest.main()
