"""Offline integration coverage for persisted Teach popup decisions.

The scanner receives only a fake browser protocol. No real site, credentials,
or browser action is used. The tests exercise the real scanner boundary,
runner, dashboard mutations, disk reservation, and process restart state.
"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from uuid import uuid4

from dashboard.teach import TeachStore
from teach_popup import CLOSED_PROMO, SCAN_PROMO, popup_key
from teach_popup_runner import inspect_popup


SITE = "dara"
URL = "https://daracasino.com/"
POPUP = {"url": URL, "title": "Lucky Wheel Offer", "close_label": "Close", "kind": "paid_wheel_offer"}


def _run_id():
    return f"{time.time_ns():019d}-{uuid4().hex}"


class _Element:
    def __init__(self, element_id, on_click=None):
        self.id = element_id
        self.on_click = on_click
        self.clicks = 0

    def click(self):
        self.clicks += 1
        if self.on_click:
            self.on_click()


class _Browser:
    current_url = URL

    def __init__(self, store, *, changes=(), proof=True):
        self.store = store
        self.reads = 0
        self.proof_reads = 0
        self.proof = proof
        self.closed = False
        self.changes = changes
        self.popup = _Element("only-close", self._close)
        self.panel = _Element("watched-modal")
        self.ordinary = [_Element(name) for name in ("spin", "buy", "continue", "verify", "collect")]

    def _close(self):
        persisted = json.loads(self.store.path.read_text(encoding="utf-8"))
        rule = persisted["popup_rules"][SITE][popup_key(POPUP)]
        if rule["status"] != "reserved" or not rule.get("token"):
            raise AssertionError("An approved close reached its native target before durability.")
        self.closed = True

    def execute_script(self, script, *args):
        if script == SCAN_PROMO:
            if args != (URL,):
                raise AssertionError("Capture is limited to the exact fake page.")
            self.reads += 1
            if self.reads > 1:
                # Avoid an incidental race with optional review-queue record
                # bookkeeping. Production reserves nonblocking and may defer
                # a run if another write holds the lock.
                self.store._jobs.join()
            data = {**POPUP, "target": self.popup, "panel": self.panel, "document_key": "doc-a"}
            return {**data, **self.changes[self.reads - 1]} if self.reads <= len(self.changes) else data
        if script == CLOSED_PROMO:
            self.proof_reads += 1
            return self.proof and self.closed and args == (URL, "doc-a", self.panel)
        raise AssertionError("The runner attempted an undocumented browser command.")


class TeachPopupStoreIntegrationTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "teach-mode.json"
        self.store = TeachStore(self.path)
        self.store.apply({"action": "capture", "enabled": True})
        self.store.apply({"action":"set_adapter_policy","scope":"global","mode":"adapter_with_teach"})

    def _inspect(self, browser=None, *, run=None, allow_close=True):
        browser = browser or _Browser(self.store)
        state = inspect_popup(browser, SITE, run or _run_id(), self.store, allow_close=allow_close)
        self.store._jobs.join()
        self.assertEqual([element.clicks for element in browser.ordinary], [0] * 5)
        self.assertEqual(browser.panel.clicks, 0)
        return state, browser

    def _candidate(self):
        state, browser = self._inspect()
        self.assertEqual(state, "candidate")
        self.assertEqual(browser.popup.clicks, 0)
        review = self.store.snapshot()["review"]
        candidates = [row for row in review if row["kind"] == "popup_candidate"]
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["popup"], POPUP)
        self.assertEqual(candidates[0]["site"], SITE)
        return candidates[0]

    def _judge(self, flag, decision):
        result = self.store.apply({
            "action": "judge_popup", "site": SITE, "review_id": flag["id"], "decision": decision,
        })
        rows = result["state"]["popup_decisions"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["decision"], decision)
        self.assertNotIn("token", rows[0])
        return rows[0]

    def _rule(self):
        return self.store.snapshot()["popup_decisions"][0]

    def test_flag_acknowledgement_and_keep_review_do_not_authorize_close(self):
        flag = self._candidate()
        self.store.apply({"action": "ack_review", "site": SITE, "review_id": flag["id"]})
        self.assertEqual(self.store.snapshot()["popup_decisions"], [])
        self.assertEqual(self._inspect()[0], "candidate")
        for decision in ("keep", "review"):
            self._judge(flag, decision)
            result, browser = self._inspect()
            self.assertEqual(result, decision)
            self.assertEqual(browser.popup.clicks, 0)
            self.assertEqual(browser.reads, 1)
            self.assertEqual(browser.proof_reads, 0)

    def test_close_once_is_not_inflight_on_old_run_and_is_consumed_after_proof(self):
        flag = self._candidate()
        started_before_approval = _run_id()
        self._judge(flag, "close_once")
        result, browser = self._inspect(run=started_before_approval)
        self.assertEqual(result, "held")
        self.assertEqual(browser.popup.clicks, 0)
        self.assertEqual(self._rule()["status"], "active")

        result, browser = self._inspect()
        self.assertEqual(result, "closed")
        self.assertEqual((browser.reads, browser.popup.clicks, browser.proof_reads), (3, 1, 1))
        self.assertEqual((self._rule()["status"], self._rule()["last_result"]), ("closed", "closed"))
        self.store = TeachStore(self.path)
        result, browser = self._inspect()
        self.assertEqual(result, "review")
        self.assertEqual(browser.popup.clicks, 0)

    def test_close_always_once_per_run_persists_and_can_be_revoked(self):
        decision = self._judge(self._candidate(), "close_always")
        run = _run_id()
        result, browser = self._inspect(run=run)
        self.assertEqual((result, browser.popup.clicks), ("closed", 1))
        self.assertEqual(self._rule()["status"], "active")
        self.store = TeachStore(self.path)
        result, browser = self._inspect(run=run)
        self.assertEqual((result, browser.popup.clicks), ("held", 0))
        result, browser = self._inspect()
        self.assertEqual((result, browser.popup.clicks), ("closed", 1))

        self.store.apply({"action": "revoke_popup", "site": SITE, "decision_id": decision["id"]})
        self.store = TeachStore(self.path)
        result, browser = self._inspect()
        self.assertEqual((result, browser.popup.clicks), ("review", 0))
        self.assertEqual(self._rule()["status"], "revoked")

    def test_stale_second_read_holds_without_click_and_survives_restart(self):
        self._judge(self._candidate(), "close_always")
        browser = _Browser(self.store, changes=({}, {"document_key": "other-document"}))
        result, _ = self._inspect(browser)
        self.assertEqual((result, browser.popup.clicks), ("stale", 0))
        self.assertEqual(self._rule()["last_result"], "stale")
        self.store = TeachStore(self.path)
        result, browser = self._inspect()
        self.assertEqual((result, browser.popup.clicks), ("held", 0))

    def test_stale_final_read_keeps_a_durable_not_sent_hold(self):
        self._judge(self._candidate(), "close_once")
        browser = _Browser(self.store, changes=({}, {}, {"target": _Element("new-close")}))
        result, _ = self._inspect(browser)
        self.assertEqual((result, browser.popup.clicks), ("not_sent", 0))
        self.assertEqual(self._rule()["status"], "held")
        self.assertEqual(self._rule()["last_result"], "not_sent")
        self.store = TeachStore(self.path)
        self.assertEqual(self._inspect()[0], "held")

    def test_unverified_press_and_interrupted_reservation_do_not_retry(self):
        flag = self._candidate()
        self._judge(flag, "close_always")
        result, browser = self._inspect(_Browser(self.store, proof=False))
        self.assertEqual((result, browser.popup.clicks), ("unverified", 1))
        self.store = TeachStore(self.path)
        self.assertEqual(self._inspect()[0], "held")
        self.assertEqual(self._rule()["last_result"], "unverified")

        decision = self._judge(flag, "close_always")
        token = self.store.reserve_popup_action(SITE, popup_key(POPUP), decision["id"], _run_id())
        self.assertTrue(token)
        self.store = TeachStore(self.path)
        result, browser = self._inspect()
        self.assertEqual((result, browser.popup.clicks), ("held", 0))
        self.assertEqual(self._rule()["last_result"], "unverified")

    def test_paused_capture_and_unapproved_controls_never_click(self):
        self._judge(self._candidate(), "close_always")
        result, browser = self._inspect(allow_close=False)
        self.assertEqual((result, browser.popup.clicks), ("review", 0))
        for index, label in enumerate(("Spin", "Buy", "Continue", "Verify", "Collect")):
            with self.subTest(label=label):
                browser = _Browser(self.store)
                browser.changes = ({"target": browser.ordinary[index], "close_label": label},)
                result, _ = self._inspect(browser)
                self.assertEqual((result, browser.popup.clicks), ("none", 0))
        self.store.apply({"action": "capture", "enabled": False})
        result, browser = self._inspect()
        self.assertEqual((result, browser.popup.clicks), ("candidate", 0))


if __name__ == "__main__":
    unittest.main()
