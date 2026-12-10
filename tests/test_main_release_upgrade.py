"""Exercise the first dashboard boot against a copy of a legacy main config."""
import ast
import copy
import os
from pathlib import Path
import re
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import tomlkit

from dashboard.bot_bridge import read_dashboard_config, write_dashboard_config
from dashboard.server import Dashboard


LEGACY_CONFIG = """# Retain operator comments and unknown local settings
[bot]
loop_stagger_seconds = 12
per_casino_timeout_seconds = 601
main_tick_sleep_seconds = 9
operator_note = "keep"

[autoauth]
enabled = false
run_on_start = false
interval_minutes = 555

[autodataclear]
enabled = false
run_on_start = false
interval_minutes = 900

[[casinos]]
key = "sportzino"
display_name = "Sportzino (local label)"
enabled = false
interval_minutes = 777
operator_note = "keep this too"

[[casinos]]
key = "cashoomo"
display_name = "Cashoomo"
enabled = true
interval_minutes = 555
"""

DEFAULT_CONFIG = {
    "bot": {"loop_stagger_seconds": 30, "per_casino_timeout_seconds": 500, "main_tick_sleep_seconds": 5},
    "autoauth": {"enabled": True, "run_on_start": True, "interval_minutes": 720},
    "autodataclear": {"enabled": True, "run_on_start": True, "interval_minutes": 1440},
    "casinos": [
        {"key": key, "display_name": key.title(), "enabled": True, "interval_minutes": 1440}
        for key in ["sportzino", "cashoomo", "realprize"]
    ],
}
CATALOG = [
    {"id": key, "name": key.title(), "url": f"https://{key}.example/", "credential_key": key.upper()}
    for key in ["sportzino", "cashoomo", "realprize"]
]


class MainReleaseUpgradeTests(unittest.TestCase):
    def test_legacy_toml_applies_without_importing_discord_or_starting_chrome(self):
        file = Path(__file__).resolve().parents[1] / "main.py"
        names = {"normalize_config_key", "_bool_from_config", "_float_from_config",
                 "_int_from_config", "apply_config_to_runtime", "_config_dict_from_runtime"}
        tree = ast.parse(file.read_text())
        nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
        self.assertEqual({n.name for n in nodes}, names)
        scope = {
            "re": re, "CASINO_ALIAS_MAP": {}, "_sync_auto_schedules": lambda **kw: None,
            "LOOP_STAGGER_SECONDS": 30, "PER_CASINO_TIMEOUT_SEC": 500, "MAIN_TICK_SLEEP": 5,
            "AUTOAUTH_ENABLED": True, "AUTOAUTH_INTERVAL_MINUTES": 720, "AUTOAUTH_RUN_ON_START": True,
            "AUTODATACLEAR_ENABLED": True, "AUTODATACLEAR_INTERVAL_MINUTES": 1440,
            "AUTODATACLEAR_RUN_ON_START": True,
            "casino_loop_entries": [SimpleNamespace(**entry) for entry in copy.deepcopy(DEFAULT_CONFIG["casinos"])],
        }
        exec(compile(ast.Module(body=nodes, type_ignores=[]), str(file), "exec"), scope)
        existing = tomlkit.parse(LEGACY_CONFIG).unwrap()
        scope["apply_config_to_runtime"](existing)
        result = scope["_config_dict_from_runtime"]()
        for section in ("bot", "autoauth", "autodataclear"):
            self.assertEqual(result[section], {k: existing[section][k] for k in result[section]})
        self.assertEqual([r["key"] for r in result["casinos"]], ["sportzino", "cashoomo", "realprize"])
        self.assertEqual(result["casinos"][0]["interval_minutes"], 777)
        self.assertFalse(result["casinos"][0]["enabled"])
        self.assertEqual(result["casinos"][0]["display_name"], "Sportzino (local label)")

    def test_dashboard_boot_and_restart_preserve_legacy_config_and_secrets(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            config, env, state = (root / name for name in ("config.toml", ".env", "dashboard-state.json"))
            config.write_text(LEGACY_CONFIG)
            env.write_text("# fixture only\nDISCORD_TOKEN=not-a-real-token\nSPORTZINO=test@example.invalid:placeholder\n")
            original_secrets = env.read_bytes()
            vars = {"DASHBOARD_PASSWORD": "test-only-password-1234", "DASHBOARD_STATE_PATH": str(state),
                    "DASHBOARD_ENV_PATH": str(env), "DASHBOARD_TIMEZONE": "UTC"}
            with patch.dict(os.environ, vars):
                def create():
                    return Dashboard(
                        lambda: read_dashboard_config(config, DEFAULT_CONFIG),
                        lambda value: write_dashboard_config(config, value, DEFAULT_CONFIG),
                        lambda action: None,
                        catalog=CATALOG,
                    )

                dashboard = create()
                before = dashboard.snapshot()
                self.assertEqual(config.read_text(), LEGACY_CONFIG)
                self.assertEqual(env.read_bytes(), original_secrets)
                self.assertNotIn("not-a-real-token", str(before))
                sport = next(row for row in before["config"]["casinos"] if row["key"] == "sportzino")
                self.assertEqual(sport["interval_minutes"], 777)
                self.assertFalse(sport["enabled"])
                dashboard.record_balance("sportzino", balance=1.65)
                dashboard.record_countdown("sportzino", 1999999999)
                after = create().snapshot()
                sport_state = next(row for row in after["sites"] if row["id"] == "sportzino")
                self.assertEqual(sport_state["recorded_balance"], 1.65)
                self.assertEqual(sport_state["available_at"], 1999999999)
                self.assertEqual(after["config"], before["config"])
                self.assertEqual(config.read_text(), LEGACY_CONFIG)
                self.assertEqual(env.read_bytes(), original_secrets)
