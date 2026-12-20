"""Offline, structural audit of where passive Teach observations can come from.

A dashboard row is not capture support. Integration routes must already use
the shared Selenium runner or their own wrapped SeleniumBase window. The
explicit exclusions are not capture inputs, even when an old command exists.
This test parses registration/call structure; it imports no site adapters,
starts no browser, and doesn't look at login/verification implementations.
"""

import ast
from pathlib import Path
import unittest

from dashboard.catalog import CATALOG
from teach_capture import SITES, safe_page

REPO = Path(__file__).resolve().parents[1]
CATALOG_BY_ID = {row["id"]: row for row in CATALOG}

# These entries do not represent an eligible current reward observation.
NO_CAPTURE = {
    "dingdingding": "Legacy, no verified first-party lobby",
    "luckyland": "Legacy, standalone CDP canvas login, no current reward/lobby",
    "gleaming": "Tracker only, no active adapter route",
    "stake": "Catalog explicitly notes that automated claims are prohibited",
}
# Unwrapped SB contexts are deliberately not sampled. The fallback contexts
# exist only to report the failed run; they are not the original site browser.
NO_SAMPLE_CONTEXT = {
    ("luckylandAPI.py", "sb"): "Legacy canvas login only",
    ("yaycasinoAPI.py", "sb_fallback"): "New browser for error screenshot",
    ("zulaAPI.py", "sb_fallback"): "New browser for error screenshot",
}


def _module(name):
    return ast.parse((REPO / name).read_text(encoding="utf-8"), filename=name)


def _named_calls(tree, name):
    return [
        node for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
        and node.func.id == name
    ]


def _assigned(tree, name):
    for assignment in tree.body:
        if isinstance(assignment, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == name for target in assignment.targets
        ):
            return assignment.value
    raise AssertionError(f"Missing assignment: {name}")


def _functions(tree):
    return {
        node.name: node for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }


def _manual_commands(tree):
    result = {}
    for function in _functions(tree).values():
        for decorator in function.decorator_list:
            if not isinstance(decorator, ast.Call) or not isinstance(decorator.func, ast.Attribute):
                continue
            if not isinstance(decorator.func.value, ast.Name):
                continue
            if decorator.func.value.id != "bot" or decorator.func.attr != "command":
                continue
            name = next((kw.value for kw in decorator.keywords if kw.arg == "name"), None)
            if isinstance(name, ast.Constant):
                result[name.value] = function
    return result


class TeachAdapterCoverageTest(unittest.TestCase):
    def test_excluded_catalog_entries_are_not_capture_sources(self):
        for key, reason in NO_CAPTURE.items():
            with self.subTest(site=key, reason=reason):
                site = CATALOG_BY_ID[key]
                self.assertFalse(SITES.get(key, ("", frozenset()))[1])
                if site["url"]:
                    self.assertIsNone(safe_page(key, site["url"]))
                if key in ("dingdingding", "luckyland"):
                    self.assertEqual(site["mode"], "legacy")
                    self.assertIsNone(site["url"])
                elif key == "gleaming":
                    self.assertEqual(site["mode"], "tracker")
                else:
                    self.assertEqual(site["mode"], "command")
                    self.assertIn("prohibits automated claims", site["note"])

    def test_private_adapters_capture_only_in_wrapped_eligible_sessions(self):
        wallet = _module("balance_gatherer.py")
        private = _assigned(wallet, "_PRIVATE_BROWSERS")
        private_sites = ast.literal_eval(private.args[0])
        dedicated_sites = set()
        unwrapped = set()

        for file in REPO.glob("*API.py"):
            tree = _module(file.name)
            contexts = [
                item for node in ast.walk(tree) if isinstance(node, (ast.With, ast.AsyncWith))
                for item in node.items
            ]
            for item in contexts:
                call = item.context_expr
                if not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name):
                    continue
                if call.func.id == "balance_browser":
                    dedicated_sites.add(ast.literal_eval(call.args[1]))
                elif call.func.id == "SB":
                    self.assertIsInstance(item.optional_vars, ast.Name)
                    unwrapped.add((file.name, item.optional_vars.id))

        self.assertEqual(private_sites, dedicated_sites)
        self.assertEqual(unwrapped, set(NO_SAMPLE_CONTEXT))
        self.assertLessEqual(dedicated_sites, CATALOG_BY_ID.keys())

    def test_eligible_catalog_sites_route_through_existing_wrappers(self):
        main = _module("main.py")
        wallet = _module("balance_gatherer.py")
        aliases = ast.literal_eval(_assigned(wallet, "_COMMAND_KEYS"))
        manual = {
            aliases.get(key, key): function
            for key, function in _manual_commands(main).items()
        }
        scheduled = {
            ast.literal_eval(call.args[0]): call.args[2].id
            for call in _named_calls(main, "CasinoLoopEntry")
            if len(call.args) >= 3 and isinstance(call.args[2], ast.Name)
        }

        eligible = {
            key for key, row in CATALOG_BY_ID.items()
            if row["mode"] in ("auto", "command") and row["url"] and key not in NO_CAPTURE
        }
        capturable = {key for key, (_, hosts) in SITES.items() if hosts}
        self.assertLessEqual(capturable, eligible)
        for key in eligible:
            with self.subTest(site=key):
                # The dashboard catalog identifies what can run. SITES is an
                # independent allowlist for what may actually emit Teach data.
                self.assertIn(key, scheduled if CATALOG_BY_ID[key]["mode"] == "auto" else manual)
                self.assertIn(key, manual)
                self.assertTrue(_named_calls(manual[key], "_run_manual_casino_command"))

        functions = _functions(main)
        for name in (
            "_run_runner_in_worker_thread", "_run_entry_without_blocking_discord",
            "_run_manual_action_in_worker_thread", "_run_manual_casino_command_impl",
        ):
            # Both worker-thread and inline fallback paths must preserve the
            # wrapper; private adapter handling is audited independently above.
            self.assertTrue(_named_calls(functions[name], "shared_balance_run"), name)
        fortune_exceptions = [
            node for node in ast.walk(functions["_run_entry_without_blocking_discord"])
            if isinstance(node, ast.Compare)
            and isinstance(node.left, ast.Attribute) and node.left.attr == "key"
            and isinstance(node.left.value, ast.Name) and node.left.value.id == "entry"
            and len(node.comparators) == 1 and isinstance(node.comparators[0], ast.Constant)
        ]
        # The sole explicit async schedule exception has a private wrapper,
        # exercised by the blocking executor path.
        self.assertEqual({node.comparators[0].value for node in fortune_exceptions}, {"fortunecoins"})
        self.assertTrue(_named_calls(_module("fortunecoinsAPI.py"), "balance_browser"))


if __name__ == "__main__":
    unittest.main()
