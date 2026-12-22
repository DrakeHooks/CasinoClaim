"""Coverage contract for every catalog casino with an existing browser run."""
import ast
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import balance_gatherer as wallet
from dashboard.catalog import CATALOG


ROOT = Path(__file__).resolve().parent.parent
ACTIVE = {row["id"]: row for row in CATALOG if row["mode"] in {"auto", "command"}}
INACTIVE = {row["id"] for row in CATALOG if row["mode"] not in {"auto", "command"}}
MAIN = ast.parse((ROOT / "main.py").read_text())


def command_name(node):
    for d in node.decorator_list:
        if isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr == "command":
            for keyword in d.keywords:
                if keyword.arg == "name":
                    return ast.literal_eval(keyword.value)
    return None


class WalletSiteCoverageTests(unittest.TestCase):
    def setUp(self):
        self.sink = Mock()
        wallet.configure_balance_gatherer(CATALOG, self.sink)
        self.addCleanup(wallet.configure_balance_gatherer, [], None)

    def test_each_active_catalog_site_has_a_run_and_wallet_coverage(self):
        configured_loop = next(node.value for node in MAIN.body if isinstance(node, ast.AnnAssign)
                               and isinstance(node.target, ast.Name) and node.target.id == "casino_loop_entries")
        self.assertEqual({ast.literal_eval(item.args[0]) for item in configured_loop.elts},
                         {key for key, row in ACTIVE.items() if row["mode"] == "auto"})
        manual = set()
        for node in MAIN.body:
            if isinstance(node, ast.AsyncFunctionDef):
                name = command_name(node)
                if name and any(isinstance(call, ast.Call) and
                                isinstance(call.func, ast.Name) and call.func.id == "_run_manual_casino_command"
                                for call in ast.walk(node)):
                    manual.add(wallet.manual_balance_site(SimpleNamespace(name=name)))
        self.assertFalse(set(ACTIVE) - manual)
        self.assertEqual(set(wallet._sources), set(ACTIVE))
        for key in ACTIVE:
            with self.subTest(key=key):
                module = ast.parse((ROOT / (key + "API.py")).read_text())
                checkpoint = [c for c in ast.walk(module) if isinstance(c, ast.Call)
                              and isinstance(c.func, ast.Name) and c.func.id == "checkpoint_wallet"
                              and isinstance(c.args[0], ast.Constant) and c.args[0].value == key]
                # Private drivers need an explicit session checkpoint. Shared
                # drivers also have the central navigation and post-run hooks.
                if key in wallet._PRIVATE_BROWSERS:
                    # Reel Zappy's stronger pre-store reader also checkpoints
                    # the session (tested via its dedicated wallet fixture).
                    specialized = key == "reelzappy" and any(
                        isinstance(c, ast.Call) and isinstance(c.func, ast.Name)
                        and c.func.id == "capture_reelzappy_header" for c in ast.walk(module)
                    )
                    self.assertTrue(checkpoint or specialized)
                wrapper = [c for c in ast.walk(module) if isinstance(c, ast.Call)
                           and isinstance(c.func, ast.Name) and c.func.id == "balance_browser"
                           and isinstance(c.args[1], ast.Constant) and c.args[1].value == key]
                self.assertEqual(bool(wrapper), key in wallet._PRIVATE_BROWSERS)

    def test_active_sites_capture_once_in_correct_browser_and_tracker_does_not(self):
        shared = Mock()
        private = SimpleNamespace(driver=Mock())
        with patch.object(wallet, "capture_balance") as scan:
            for key in [*ACTIVE, *INACTIVE, "custom-example", "auth"]:
                scan.reset_mock()
                with self.subTest(site=key), wallet.shared_balance_run(key, shared):
                    if key in wallet._PRIVATE_BROWSERS:
                        with wallet.balance_browser(nullcontext(private), key):
                            self.assertEqual(scan.call_count, 0)
                        self.assertEqual(scan.call_args.args, (key, private.driver))
                    else:
                        self.assertEqual(scan.call_count, 0)
                self.assertEqual(scan.call_count, int(key in ACTIVE))
                if key in ACTIVE and key not in wallet._PRIVATE_BROWSERS:
                    self.assertEqual(scan.call_args.args, (key, shared))

    def test_shared_navigation_records_only_bounded_same_host_markers(self):
        driver = Mock()
        lobby = ACTIVE["spinpals"]["url"]

        def execute(script, host, *args):
            self.assertEqual(host, "spinpals.com")
            if script == wallet._POST_CLAIM_VIEW:
                return {"account": True}
            if script == wallet._VISIBLE_BALANCES:
                return {"balance": 6.0}
            return None

        driver.execute_script.side_effect = execute
        with wallet.shared_balance_run("spinpals", driver):
            wallet.shared_wallet_navigation(driver, lobby)
            wallet.shared_wallet_navigation(driver, lobby, completed=True)
            wallet.shared_wallet_navigation(driver, "https://example.invalid/")
            self.assertEqual(driver.execute_script.call_count, 0)
            for _ in range(5):
                wallet.shared_wallet_navigation(driver, lobby)
            self.assertEqual(driver.execute_script.call_count, 2)
            self.assertTrue(all(c.args[0] == wallet._POST_CLAIM_VIEW for c in driver.execute_script.call_args_list))
            self.sink.assert_not_called()
        self.sink.assert_called_once_with("spinpals", balance=6.0)

    def test_debug_routes_wallet_reads_to_the_resolved_casino_not_debug(self):
        debug = next(n for n in MAIN.body if isinstance(n, ast.AsyncFunctionDef) and command_name(n) == "debug")
        call = next(c for c in ast.walk(debug) if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)
                    and c.func.id == "_run_manual_casino_command")
        key = next(kw.value for kw in call.keywords if kw.arg == "dashboard_site")
        self.assertEqual(key.id, "key")
