import ast
import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import tomlkit

from dashboard.bot_bridge import (
    countdown_event, read_dashboard_config, read_visible_balances,
    validate_config, write_dashboard_config,
)


def config():
    return {
        "bot": {"loop_stagger_seconds": 30, "per_casino_timeout_seconds": 500, "main_tick_sleep_seconds": 10},
        "autoauth": {"enabled": False, "run_on_start": False, "interval_minutes": 720},
        "autodataclear": {"enabled": False, "run_on_start": False, "interval_minutes": 1440},
        "casinos": [{"key": "yaycasino", "display_name": "Yay", "enabled": True, "interval_minutes": 1440}],
    }


def load_main_function(name, ns):
    """Exercise main's policy without importing network/browser startup code."""
    main = Path(__file__).resolve().parents[1] / "main.py"
    tree = ast.parse(main.read_text())
    node = next(node for node in tree.body if isinstance(node, ast.AsyncFunctionDef) and node.name == name)
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(main), "exec"), ns)
    return ns[name]


class DashboardBridgeTests(unittest.TestCase):
    def test_only_known_countdown_statuses_count(self):
        self.assertEqual(countdown_event("Next Yay Casino Bonus Available in: 21:26:58", 1), ("yaycasino", 77219))
        self.assertEqual(countdown_event("Next LuckyBird Bonus Available in: 2 days, 01:02:03", 10),
                         ("luckybird", 176533))
        self.assertEqual(countdown_event("Next SpinPals bonus Available in: 0:00:59", 1), ("spinpals", 60))
        self.assertIsNone(countdown_event("Next Another Casino Bonus Available in: 00:30:00", 1))
        self.assertIsNone(countdown_event("Next Zula Bonus Available in: 99:99:99", 1))
        self.assertIsNone(countdown_event("A user says Next Yay Casino Bonus Available in: 21:26:58", 1))

    def test_safe_balance_scan_trusts_only_finite_sweep_amounts(self):
        driver = Mock()
        driver.execute_script.return_value = {"balance": 15.45, "redeemable": 0, "secret": "not consumed"}
        self.assertEqual(read_visible_balances(driver, "https://www.sportzino.com/lobby"),
                         {"balance": 15.45, "redeemable": 0})
        self.assertEqual(driver.execute_script.call_args.args[1], "sportzino.com")
        driver.execute_script.return_value = {"balance": float("nan"), "redeemable": False}
        self.assertEqual(read_visible_balances(driver, "https://www.sportzino.com/lobby"), {})
        self.assertEqual(read_visible_balances(driver, "http://not-allowed.example"), {})

    def test_config_updates_preserve_notes_and_unknown_keys(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "config.toml"
            path.write_text("""
# Keep this comment
[bot]
unrelated = "not returned by the web API"
loop_stagger_seconds = 30

[additional]
valid = true

[[casinos]]
key = "yaycasino"
enabled = true
notes = "keep this too"
""")
            data = config()
            data["bot"]["loop_stagger_seconds"] = 45
            data["casinos"][0]["enabled"] = False
            write_dashboard_config(path, data, config())
            raw = path.read_text()
            self.assertIn("# Keep this comment", raw)
            self.assertEqual(tomlkit.parse(raw)["casinos"][0]["notes"], "keep this too")
            self.assertTrue(tomlkit.parse(raw)["additional"]["valid"])
            projected = read_dashboard_config(path, config())
            self.assertNotIn("unrelated", projected["bot"])
            self.assertEqual(projected["bot"]["loop_stagger_seconds"], 45)
            self.assertFalse(projected["casinos"][0]["enabled"])
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_config_rejects_duplicate_or_unsafe_settings(self):
        data = config()
        data["bot"]["per_casino_timeout_seconds"] = True
        with self.assertRaises(ValueError):
            validate_config(data, config())
        data = config()
        data["casinos"][0]["key"] = "arbitrary"
        with self.assertRaises(ValueError):
            validate_config(data, config())

    def test_invalid_toml_is_not_replaced(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "config.toml"
            path.write_text("[bot\n")
            self.assertEqual(read_dashboard_config(path, config()), config())
            with self.assertRaises(Exception):
                write_dashboard_config(path, config(), config())
            self.assertEqual(path.read_text(), "[bot\n")


class DashboardControlTests(unittest.IsolatedAsyncioTestCase):
    async def test_pause_and_resume_keep_schedule_then_stop(self):
        ns = dict(
            asyncio=asyncio, _dashboard_control_lock=None, _dashboard_controls_ready=lambda: True,
            _dashboard_paused=False, _dashboard_stop_requested=False,
            is_main_loop_running=Mock(return_value=True), start_main_loop=AsyncMock(),
            stop_main_loop=AsyncMock(), _publish_dashboard_state=Mock(),
            _dashboard_restart=Mock(pending=False), _dashboard_event=Mock(),
        )
        control = load_main_function("_apply_dashboard_control", ns)
        await control("pause")
        self.assertTrue(ns["_dashboard_paused"])
        await control("start")
        self.assertFalse(ns["_dashboard_paused"])
        ns["start_main_loop"].assert_not_awaited()
        await control("stop")
        self.assertTrue(ns["_dashboard_stop_requested"])
        ns["stop_main_loop"].assert_awaited_once()

    async def test_restart_preserves_scheduler_until_response_callback(self):
        receipt = Mock()
        ns = dict(
            asyncio=asyncio, _dashboard_control_lock=None, _dashboard_controls_ready=lambda: True,
            _dashboard_restart=Mock(pending=False, **{"reserve.return_value": receipt}),
            stop_main_loop=AsyncMock(),
        )
        control = load_main_function("_apply_dashboard_control", ns)
        self.assertIs(await control("restart"), receipt)
        ns["_dashboard_restart"].reserve.assert_called_once_with("dashboard")
        ns["stop_main_loop"].assert_not_awaited()
        receipt.assert_not_called()

    async def test_offline_control_fails_without_schedule_mutation(self):
        ns = dict(asyncio=asyncio, _dashboard_control_lock=None, _dashboard_controls_ready=lambda: False, _dashboard_control_error=lambda: "Discord is offline.",
                  start_main_loop=AsyncMock())
        control = load_main_function("_apply_dashboard_control", ns)
        with self.assertRaisesRegex(ValueError, "offline"):
            await control("start")
        ns["start_main_loop"].assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
