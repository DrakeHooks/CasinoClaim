"""Verify the optional pure coordinator without a site connection or credentials."""
from copy import deepcopy
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from claim_attempt import ClaimCoordinator, ClaimSnapshot
from claim_worker import AttemptLedger


URL = "https://example.test/daily"
WINDOW = "verified-claim-id-482"
PROFILE_ID = "example-profile"
PROFILE = {
    "url": URL,
    "rules": {
        "reward": [{"role": "region", "label": "Daily Bonus"}],
        "claim": [{"role": "button", "label": "Collect Free Bonus", "scope": "Daily Bonus"}],
        "success": [{"role": "status", "label": "Daily Bonus Claimed", "scope": "Daily Bonus"}],
        "locked": [{"role": "status", "label": "Already Claimed", "scope": "Daily Bonus"}],
        "wallet": [{"role": "status", "label": "Bonus Balance Changed"}],
    },
}
REWARD = {
    "id": "reward-123", "role": "region", "label": "Daily Bonus", "visible": True, "enabled": True,
}
BUTTON = {
    "id": "bound-button-1", "role": "button", "label": "Collect Free Bonus", "scope": "Daily Bonus",
    "scope_id": REWARD["id"], "visible": True, "enabled": True,
}
RECEIPT = {
    "id": "receipt-1", "role": "status", "label": "Daily Bonus Claimed", "scope": "Daily Bonus",
    "scope_id": REWARD["id"], "visible": True, "enabled": True,
}
LOCKED = {
    **RECEIPT, "id": "locked-1", "label": "Already Claimed",
}


def snapshot(*elements, url=URL, window=WINDOW, doc="live-document-1", blocked=False):
    return ClaimSnapshot(
        {"url": url, "elements": deepcopy(list(elements)), "blocked": blocked},
        window, doc,
    )


class ClaimAttemptTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "attempts.sqlite3"
        self.ledger = AttemptLedger(self.path)
        self.coordinator = ClaimCoordinator(self.ledger)
        self.configuration = {
            "profile_id": PROFILE_ID, "window_key": WINDOW,
            "trusted_url": URL, "profile": PROFILE,
        }
        self.clicks = []

    def click(self, snap, node_id):
        # An independent connection can see the durable reservation before click.
        pending = AttemptLedger(self.path).pending(PROFILE_ID)
        self.assertEqual(pending["outcome"], "reserved")
        self.assertTrue(pending["witness"])
        self.assertNotIn(node_id, pending["witness"])
        self.clicks.append((snap.document_key, node_id))

    def attempt(self, *snapshots, click=None, **overrides):
        captures = iter(snapshots)
        config = {
            **self.configuration,
            "enabled": True,
            "read": lambda: next(captures),
            "click_once": click or self.click,
            **overrides,
        }
        return self.coordinator.attempt(**config)

    def reconcile(self, current, **overrides):
        return self.coordinator.reconcile(**{
            **self.configuration, "read": lambda: current, **overrides,
        })

    def test_explicit_opt_in_precedes_ui_or_ledger_access(self):
        def read():
            self.fail("read called while disabled")
        for disabled in (False, None, "true", 1):
            result = self.attempt(click=self.click, enabled=disabled, read=read)
            self.assertEqual(result["state"], "disabled")
        self.assertIsNone(self.ledger.pending(PROFILE_ID))

    def test_exact_receipt_prevents_repeat_in_same_window(self):
        ready = snapshot(REWARD, BUTTON)
        result = self.attempt(ready, ready, ready, snapshot(REWARD, RECEIPT))
        self.assertEqual(result["state"], "claimed", result)
        self.assertEqual(self.clicks, [("live-document-1", BUTTON["id"])])
        self.assertEqual(self.attempt(ready, ready, ready)["state"], "held")
        self.assertEqual(len(self.clicks), 1)

    def test_never_dispatch_wrong_page_challenge_ambiguity_or_stale_receipt(self):
        for first in (
            snapshot(REWARD, BUTTON, url="https://other.test/daily"),
            snapshot(REWARD, BUTTON, url=URL + "?checkout=1"),
            snapshot(REWARD, BUTTON, url="http://example.test/daily"),
            snapshot(REWARD, BUTTON, blocked=True),
            snapshot(REWARD, BUTTON, {**BUTTON, "id": "second"}),
            snapshot(REWARD, BUTTON, RECEIPT),
            snapshot(REWARD, {k: v for k, v in BUTTON.items() if k != "scope_id"}),
            snapshot(REWARD, BUTTON, window="another-window"),
            snapshot(REWARD, {**BUTTON, "enabled": False}),
        ):
            self.assertEqual(self.attempt(first)["state"], "not_ready")
        self.assertEqual(self.clicks, [])
        self.assertIsNone(self.ledger.pending(PROFILE_ID))

    def test_require_safe_configuration_before_read(self):
        def read():
            self.fail("bad configuration must be rejected before reading")
        for profile, trusted in (
            (PROFILE, "https://elsewhere.test/daily"),
            ({**PROFILE, "url": URL + "#elsewhere"}, URL),
            ({**PROFILE, "rules": {**PROFILE["rules"], "claim": [
                {"role": "button", "label": "Continue", "scope": "Daily Bonus"},
            ]}}, URL),
            ({**PROFILE, "rules": {k: v for k, v in PROFILE["rules"].items() if k != "success"}}, URL),
        ):
            self.assertEqual(self.attempt(profile=profile, trusted_url=trusted, read=read)["state"], "not_ready")

    def test_disallow_element_or_document_swap(self):
        ready = snapshot(REWARD, BUTTON)
        for wrong in (
            snapshot(REWARD, {**BUTTON, "id": "new-node"}),
            snapshot(REWARD, BUTTON, doc="replacement-document"),
        ):
            self.assertEqual(self.attempt(ready, wrong)["state"], "not_ready")
            self.assertEqual(self.attempt(ready, ready, wrong)["state"], "not_ready")
            self.assertIsNone(self.ledger.pending(PROFILE_ID))
        self.assertEqual(self.clicks, [])

    def test_browser_failure_preserves_witness_across_restart(self):
        ready = snapshot(REWARD, BUTTON)
        def dispatch_then_lost(snap, node):
            self.click(snap, node)
            raise TimeoutError("unknown dispatch status")
        result = self.attempt(ready, ready, ready, click=dispatch_then_lost)
        self.assertEqual(result["state"], "uncertain")
        self.assertEqual(len(self.clicks), 1)
        self.coordinator = ClaimCoordinator(AttemptLedger(self.path))
        self.assertEqual(self.attempt(ready, ready, ready)["state"], "held")
        self.assertEqual(self.reconcile(snapshot(REWARD, LOCKED))["state"], "uncertain")
        self.assertEqual(self.reconcile(snapshot(REWARD, {**RECEIPT, "scope": "Other Bonus"}))["state"],
                         "uncertain")
        self.assertEqual(self.reconcile(snapshot(REWARD, RECEIPT, window="new-window"))["state"],
                         "held")
        self.assertEqual(self.reconcile(snapshot(REWARD, RECEIPT, doc="after-restart"))["state"],
                         "claimed")
        self.assertIsNone(self.ledger.pending(PROFILE_ID))
        self.assertEqual(len(self.clicks), 1)

    def test_click_return_balance_and_timer_are_not_proof(self):
        ready = snapshot(REWARD, BUTTON)
        wallet = {**RECEIPT, "id": "new-wallet", "label": "Bonus Balance Changed"}
        self.assertEqual(self.attempt(ready, ready, ready, snapshot(REWARD, LOCKED, wallet))["state"],
                         "uncertain")
        self.assertIsNotNone(self.ledger.pending(PROFILE_ID))

    def test_reservation_crash_needs_explicit_recovery_and_original_profile(self):
        ready = snapshot(REWARD, BUTTON)
        def lost_process(snap, node):
            self.click(snap, node)
            raise SystemExit(1)
        with self.assertRaises(SystemExit):
            self.attempt(ready, ready, ready, click=lost_process)
        observed = snapshot(REWARD, RECEIPT)
        self.assertEqual(self.ledger.pending(PROFILE_ID)["outcome"], "reserved")
        self.assertEqual(self.reconcile(observed)["state"], "held")
        changed = {**PROFILE, "rules": {**PROFILE["rules"], "wallet": []}}
        self.assertEqual(self.reconcile(observed, recover_reserved=True, profile=changed)["state"], "held")
        self.assertEqual(self.reconcile(observed, recover_reserved=True)["state"], "claimed")

    def test_migrate_legacy_db_schema_without_dropping_pending(self):
        path = self.path.with_name("legacy.sqlite3")
        with sqlite3.connect(path) as db:
            db.execute("""CREATE TABLE attempts(profile_id TEXT NOT NULL, window_key TEXT NOT NULL,
                token TEXT NOT NULL, outcome TEXT NOT NULL, reserved_at REAL NOT NULL,
                updated_at REAL NOT NULL, PRIMARY KEY(profile_id, window_key))""")
            db.execute("INSERT INTO attempts VALUES ('legacy', 'known', 'token', 'uncertain', 10, 12)")
        ledger = AttemptLedger(path)
        self.assertEqual(ledger.pending("legacy")["token"], "token")
        self.assertIsNone(ledger.reserve("legacy", "next", witness=json.dumps({"safe": True})))


if __name__ == "__main__":
    unittest.main()
