"""Process deadlines and durable fail-closed attempt handling."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from unittest.mock import patch

from claim_worker import AttemptLedger, MAX_PAYLOAD_BYTES, run_evaluation


class WorkerTests(unittest.TestCase):
    def test_evaluator_child_round_trip(self):
        observation = {
            "url": "https://example.test/reward",
            "blocked": False,
            "elements": [
                {
                    "id": "daily", "role": "region", "label": "Daily Bonus",
                    "visible": True, "enabled": True,
                },
                {
                    "id": "action", "role": "button", "label": "Collect",
                    "scope": "Daily Bonus", "visible": True, "enabled": True,
                },
            ],
        }
        profile = {
            "url": observation["url"],
            "rules": {
                "reward": [{"role": "region", "label": "Daily Bonus"}],
                "claim": [{"role": "button", "label": "Collect", "scope": "Daily Bonus"}],
            },
        }
        result = run_evaluation(profile, observation)
        self.assertEqual(result["status"], "ok", result)
        self.assertEqual(result["decision"]["state"], "ready", result)
        self.assertEqual(result["decision"]["claim_id"], "action", result)

    def test_real_child_is_killed_and_reaped_at_deadline(self):
        processes = []
        real_popen = subprocess.Popen

        def track(*args, **kwargs):
            # Use a real subprocess that deliberately sleeps beyond deadline,
            # without making this test depend on normal interpreter speed.
            child = real_popen([args[0][0], "-c", "import time; time.sleep(10)"],
                               *args[1:], **kwargs)
            processes.append(child)
            return child

        with patch("claim_worker.subprocess.Popen", side_effect=track):
            result = run_evaluation({}, {}, timeout=0.04)
        self.assertEqual(result["status"], "timeout")
        self.assertIsNone(result["decision"])
        self.assertEqual(len(processes), 1)
        self.assertIsNotNone(processes[0].returncode)

    def test_oversize_nonfinite_and_malformed_input_fail_closed(self):
        for payload in ("x" * MAX_PAYLOAD_BYTES, float("nan"), object()):
            self.assertEqual(run_evaluation(payload, {})["status"], "error")
        for value in (False, 0, -1, 40, "5", float("nan")):
            with self.assertRaises(ValueError):
                run_evaluation({}, {}, timeout=value)

    def test_child_errors_do_not_include_input_or_stderr(self):
        run_result = subprocess.CompletedProcess(
            ["evaluator"], 1, stdout=b"private fail secret",
        )
        with patch("claim_worker.subprocess.run", return_value=run_result):
            result = run_evaluation({}, {"ignored": "private fail secret"})
        self.assertEqual(result["status"], "error")
        self.assertNotIn("secret", str(result))
        self.assertIsNone(result["decision"])


class LedgerTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "state" / "attempts.sqlite3"
        self.time = 1000

    def ledger(self):
        return AttemptLedger(
            self.path, clock=lambda: self.time, initial_backoff=5, max_backoff=12,
        )

    def test_restart_after_reserve_or_uncertainty_does_not_retry(self):
        token = self.ledger().reserve("site", "known-window")
        after_restart = self.ledger()
        self.assertEqual(after_restart.pending("site")["token"], token)
        self.assertIsNone(after_restart.reserve("site", "known-window"))
        self.assertIsNone(after_restart.reserve("site", "different-window"))
        self.assertTrue(after_restart.finish("site", token, "uncertain"))
        self.time += 365 * 86400
        after_another_restart = self.ledger()
        self.assertEqual(after_another_restart.pending("site")["outcome"], "uncertain")
        self.assertIsNone(after_another_restart.reserve("site", "different-window"))
        self.assertTrue(after_another_restart.finish("site", token, "verified_claimed"))
        self.assertIsNone(after_another_restart.pending("site"))
        self.assertIsNone(after_another_restart.reserve("site", "known-window"))
        self.assertTrue(after_another_restart.reserve("site", "different-window"))

    def test_only_explicit_not_sent_allows_new_token_in_same_window(self):
        ledger = self.ledger()
        token = ledger.reserve("site", "one")
        with self.assertRaises(ValueError):
            ledger.finish("site", token, "no_receipt")
        self.assertFalse(ledger.finish("other", token, "verified_not_sent"))
        self.assertTrue(ledger.finish("site", token, "verified_not_sent"))
        replacement = ledger.reserve("site", "one")
        self.assertNotEqual(token, replacement)
        self.assertFalse(ledger.finish("site", token, "verified_claimed"))
        self.assertTrue(ledger.finish("site", replacement, "verified_unavailable"))
        self.assertFalse(ledger.finish("site", replacement, "verified_not_sent"))
        self.assertIsNone(ledger.reserve("site", "one"))

    def test_concurrent_different_windows_only_reserve_once(self):
        a, b = self.ledger(), self.ledger()
        gate = Barrier(2)

        def attempt(ledger, name):
            gate.wait(timeout=5)
            return ledger.reserve("site", name)

        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(attempt, a, "one"), pool.submit(attempt, b, "two")]
            tokens = [f.result(timeout=6) for f in jobs]
        self.assertEqual(sum(t is not None for t in tokens), 1)
        self.assertTrue(a.reserve("other", "one"))

    def test_backoff_is_capped_persistent_and_independent(self):
        ledger = self.ledger()
        self.assertEqual(ledger.record_failure("site"), 5)
        self.assertEqual(ledger.record_failure("site"), 10)
        self.assertEqual(ledger.record_failure("site"), 12)
        self.time += 3
        restarted = self.ledger()
        self.assertEqual(restarted.backoff_remaining("site"), 9)
        self.assertIsNone(restarted.reserve("site", "one"))
        self.assertTrue(restarted.reserve("other", "one"))
        restarted.record_success("site")
        self.assertEqual(restarted.backoff_remaining("site"), 0)
        token = restarted.reserve("site", "one")
        restarted.record_success("site")
        self.assertEqual(restarted.pending("site")["token"], token)

    def test_invalid_keys_rejected(self):
        ledger = self.ledger()
        for key in ("", "a\n", " a", "x" * 129, None):
            with self.assertRaises(ValueError):
                ledger.reserve("site", key)


if __name__ == "__main__":
    unittest.main()
