"""Offline tests for exact, durable, single-popup Close replay."""
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from teach_popup_runner import inspect_popup


SITE = "example"
URL = "https://example.test/rewards"
RUN = "legacy-run-a"
SAMPLE = {"url": URL, "title": "Weekend Bonus", "close_label": "Close", "kind": "promo"}


class Store:
    def __init__(self, decision="close_always", result=True):
        self.rule = None if decision is None else {"id": "approved", "decision": decision}
        self.result = result
        self.events = []
        self.allowed = True
        self.open_tokens = set()

    def note_popup(self, site, sample, run):
        self.events.append(("candidate", site, sample, run))

    def get_popup_rule(self, site, key):
        self.events.append(("get", site, key))
        return self.rule

    def reserve_popup_action(self, site, key, decision_id, run):
        self.events.append(("reserve", site, key, decision_id, run))
        if not self.allowed or self.open_tokens:
            return None
        self.open_tokens.add("token")
        return "token"

    def finish_popup_action(self, site, decision_id, token, result):
        self.events.append(("finish", site, decision_id, token, result))
        if not self.result:
            return False
        self.open_tokens.remove(token)
        if result != "closed" or self.rule["decision"] == "close_once":
            self.allowed = False
        return True

    def note_popup_outcome(self, site, sample, result):
        self.events.append(("outcome", site, sample, result))
        if result == "stale":
            self.allowed = False


class CloseElement:
    def __init__(self, store, native_id="native-bound-element", raises=None):
        self.store = store
        self.id = native_id
        self.raises = raises
        self.clicked = 0

    def click(self):
        assert self.store.open_tokens == {"token"}, "dispatch before durable reservation"
        self.clicked += 1
        self.store.events.append(("native_click", self.id))
        if self.raises:
            raise self.raises


def _popup(element, **changes):
    return {
        **SAMPLE, "target": element,
        "panel": SimpleNamespace(id="promo-dialog"), "document_key": "origin:nav-key",
        "unexpected_private": "never forward this", **changes,
    }


class TeachPopupRunnerTests(unittest.TestCase):
    def setUp(self):
        # Runner treats the scanner as trusted. Tests nevertheless exercise
        # raw sample stripping, unavailable observations, and replacement IDs.
        self.browser = object()
        patcher = patch(
            "teach_popup_runner.teach_popup.popup_key",
            side_effect=lambda sample: "|".join(sample[k] for k in ("url", "title", "close_label", "kind")),
        )
        self.key = patcher.start()
        self.addCleanup(patcher.stop)

    def inspect(self, store, scans, *, allow_close=True, proof=False, run=RUN):
        with (
            patch("teach_popup_runner.teach_popup.scan_popup", side_effect=scans) as scan,
            patch("teach_popup_runner.teach_popup.popup_closed", return_value=proof) as confirm,
        ):
            state = inspect_popup(self.browser, SITE, run, store, allow_close=allow_close)
        return state, scan, confirm

    def test_candidate_contains_only_four_read_only_fields(self):
        store = Store(decision=None)
        target = CloseElement(store)
        state, scan, confirm = self.inspect(store, [_popup(target)])
        self.assertEqual(state, "candidate")
        self.assertEqual(scan.call_count, 1)
        self.assertEqual(store.events[0], ("candidate", SITE, SAMPLE, RUN))
        self.assertEqual(self.key.call_args.args, (SAMPLE,))
        self.assertEqual(target.clicked, 0)
        confirm.assert_not_called()

    def test_keep_review_and_explicit_no_close_are_never_reserved(self):
        for decision, allow, expected in (
            ("keep", True, "keep"), ("review", True, "review"),
            ("close_always", False, "review"), ("close_once", "true", "review"),
            ("click_some_other_target", True, "review"),
        ):
            with self.subTest(decision=decision, allow=allow):
                store = Store(decision)
                target = CloseElement(store)
                state, scan, confirm = self.inspect(store, [_popup(target)], allow_close=allow)
                self.assertEqual(state, expected)
                self.assertEqual(scan.call_count, 1)
                self.assertEqual(target.clicked, 0)
                self.assertEqual([e[0] for e in store.events], ["candidate", "get"])
                confirm.assert_not_called()

    def test_nonactive_choices_do_not_replay_or_tell_legacy_to_keep(self):
        for status, decision, expected in (
            ("reserved", "close_always", "held"),
            ("held", "close_always", "held"),
            ("revoked", "keep", "review"),
            ("closed", "close_once", "review"),
        ):
            with self.subTest(status=status):
                store = Store(decision)
                store.rule["status"] = status
                target = CloseElement(store)
                state, scan, _ = self.inspect(store, [_popup(target)])
                self.assertEqual(state, expected)
                self.assertEqual(scan.call_count, 1)
                self.assertEqual(target.clicked, 0)

    def test_long_canonical_popup_key_does_not_expand_native_id_limit(self):
        store = Store(decision=None)
        self.key.side_effect = None
        self.key.return_value = "x" * 300
        state, _, _ = self.inspect(store, [_popup(CloseElement(store))])
        self.assertEqual(state, "candidate")
        self.assertEqual(store.events[-1], ("get", SITE, "x" * 300))

        store = Store()
        state, _, _ = self.inspect(store, [_popup(CloseElement(store, "x" * 300))])
        self.assertEqual(state, "none")
        self.assertFalse(store.events)

    def test_no_native_target_never_reaches_policy(self):
        store = Store()
        state, scan, _ = self.inspect(store, [_popup(object())])
        self.assertEqual(state, "none")
        self.assertEqual(scan.call_count, 1)
        self.assertEqual(store.events, [])

    def test_pre_reservation_mismatch_sends_stale_review_but_never_clicks(self):
        for changes, new_native_id in (
            ({"url": "https://example.test/other"}, "native-bound-element"),
            ({"title": "Different Bonus"}, "native-bound-element"),
            ({"close_label": "Dismiss"}, "native-bound-element"),
            ({"document_key": "updated-document"}, "native-bound-element"),
            ({"panel": SimpleNamespace(id="other-dialog")}, "native-bound-element"),
            ({}, "swapped-native-id"),
        ):
            store = Store()
            original = CloseElement(store)
            replacement = CloseElement(store, new_native_id)
            state, scan, _ = self.inspect(store, [_popup(original), _popup(replacement, **changes)])
            self.assertEqual(state, "stale")
            self.assertEqual(scan.call_count, 2)
            self.assertEqual(store.events[-1], ("outcome", SITE, SAMPLE, "stale"))
            self.assertNotIn("reserve", [e[0] for e in store.events])
            self.assertEqual(original.clicked + replacement.clicked, 0)

    def test_final_scan_change_records_not_sent_and_stops(self):
        store = Store()
        original = CloseElement(store)
        replaced = CloseElement(store, "different-node")
        state, scan, confirm = self.inspect(store, [_popup(original), _popup(original), _popup(replaced)])
        self.assertEqual(state, "not_sent")
        self.assertEqual(scan.call_count, 3)
        self.assertEqual((store.events[-2][0], store.events[-2][-1]), ("finish", "not_sent"))
        self.assertEqual(store.events[-1], ("outcome", SITE, SAMPLE, "stale"))
        self.assertEqual(original.clicked + replaced.clicked, 0)
        confirm.assert_not_called()

    def test_reserve_failure_has_no_native_click(self):
        store = Store()
        store.allowed = False
        target = CloseElement(store)
        state, scan, confirm = self.inspect(store, [_popup(target), _popup(target)])
        self.assertEqual(state, "held")
        self.assertEqual(scan.call_count, 2)
        self.assertEqual(target.clicked, 0)
        confirm.assert_not_called()

    def test_native_click_once_on_final_handle_but_unclear_post_is_not_proof(self):
        store = Store()
        first, second, final = [CloseElement(store) for _ in range(3)]
        state, scan, confirm = self.inspect(store, [_popup(first), _popup(second), _popup(final)])
        self.assertEqual(state, "unverified")
        self.assertEqual(scan.call_count, 3)
        self.assertEqual(first.clicked + second.clicked, 0)
        self.assertEqual(final.clicked, 1)
        self.assertEqual([e[0] for e in store.events], ["candidate", "get", "reserve",
                                                        "native_click", "finish", "outcome"])
        self.assertEqual(store.events[-1], ("outcome", SITE, SAMPLE, "unverified"))
        self.assertEqual(confirm.call_count, 3)
        self.assertEqual(confirm.call_args.args[:2], (self.browser, SITE))
        self.assertEqual(confirm.call_args.args[2]["panel"].id, "promo-dialog")
        self.assertEqual(confirm.call_args.args[2]["document_key"], "origin:nav-key")
        state, _, _ = self.inspect(store, [_popup(final), _popup(final)], run="next-run")
        self.assertEqual(state, "held")
        self.assertEqual(final.clicked, 1)

    def test_proof_required_and_confirmation_is_not_a_click_fallback(self):
        store = Store("close_once")
        target = CloseElement(store)
        state, _, confirm = self.inspect(store, [_popup(target)] * 3, proof=True)
        self.assertEqual(state, "closed")
        confirm.assert_called_once()
        self.assertEqual(confirm.call_args.args[2]["panel"].id, "promo-dialog")
        self.assertEqual(target.clicked, 1)
        self.assertFalse(store.allowed)

        store = Store()
        target = CloseElement(store)
        state, _, confirm = self.inspect(store, [_popup(target)] * 3, proof=None)
        self.assertEqual(state, "unverified")
        self.assertEqual(target.clicked, 1)
        self.assertEqual(confirm.call_count, 3)

    def test_browser_click_error_never_retries_or_claims_success(self):
        store = Store()
        target = CloseElement(store, raises=TimeoutError("unknown side effect"))
        state, scan, confirm = self.inspect(store, [_popup(target)] * 3)
        self.assertEqual(state, "unverified")
        self.assertEqual(scan.call_count, 3)
        self.assertEqual(target.clicked, 1)
        self.assertEqual(store.events[-2][-1], "unverified")
        confirm.assert_not_called()

    def test_restart_after_click_error_with_failed_recording_keeps_token(self):
        store = Store(result=False)
        target = CloseElement(store, raises=ConnectionError("unknown dispatch"))
        state, _, _ = self.inspect(store, [_popup(target)] * 3)
        self.assertEqual(state, "held")
        self.assertEqual(store.open_tokens, {"token"})
        self.assertEqual(target.clicked, 1)


if __name__ == "__main__":
    unittest.main()
