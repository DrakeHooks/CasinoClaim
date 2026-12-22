"""Owner notes are bounded and observational; they never become action rules."""
import json
import unittest

from teach_annotations import (MAX_SITE_FLAGS, PRESETS, delete, learn, save, screen_key, snapshot)

SITE = "reelzappy"
URL = "https://reelzappy.com/lobby"


def row(label, role, available=True, scope=""):
    return {"id": "e1", "role": role, "label": label, "scope": scope,
            "visible": True, "enabled": available}


def capture(id_="c1", run="run1", observed_at=10, *, blocked=False, **changes):
    return {"id": id_, "url": URL, "run": run, "observed_at": observed_at,
            "blocked": blocked, "elements": [] if blocked else [
                row("Daily bonus", "heading"), row("Collect", "button", scope="Daily bonus")
            ], **changes}


class TeachAnnotationTest(unittest.TestCase):
    def test_arbitrary_category_notes_and_normalized_pin_persist_after_json_reload(self):
        data = {}
        note = save(data, SITE, capture(), category="My arbitrary label",
                    note="  Keep my\ncontext. <button>Close</button>  ", pin={"x": .7191559, "y": 1}, now=10)
        values = snapshot(json.loads(json.dumps(data)))
        self.assertEqual(values[SITE], [note])
        self.assertEqual(note["category"], "My arbitrary label")
        self.assertEqual(note["note"], "Keep my\ncontext. <button>Close</button>")
        self.assertEqual(note["pin"], {"x": .71916, "y": 1.0})
        self.assertTrue(note["learnable"])
        self.assertFalse(any(key.startswith("_") for key in note))
        self.assertNotIn("run1", json.dumps(note))
        self.assertNotIn("Collect", json.dumps(data))
        self.assertEqual(set(data), {"annotations"})
        for category in PRESETS:
            saved = save(data, SITE, capture(), category=category, note="", now=10)
            self.assertEqual(saved["category"], category)

    def test_flags_on_blocked_captures_may_have_pin_but_never_recur(self):
        data = {}
        old = capture(blocked=True, review_code="protected")
        note = save(data, SITE, old, category="blocked", note=None, now=10)
        self.assertFalse(note["learnable"])
        self.assertEqual(learn(data, SITE, capture("c2", "run2", 11, blocked=True,
                                                  review_code="protected")), [])
        self.assertIsNone(screen_key(old))
        # The caller verifies an image exists, e.g. on a safe marketing-ad
        # stop. Supplying a pin never makes a blocked capture learnable.
        pinned = save(data, SITE, old, category="blocked", note=None, pin={"x": .2, "y": .3})
        self.assertEqual(pinned["pin"], {"x": .2, "y": .3})
        self.assertFalse(pinned["learnable"])
        blocked_with_elements = {**old, "elements": capture()["elements"]}
        self.assertIsNone(screen_key(blocked_with_elements))

    def test_recurrence_uses_later_runs_only_and_deduplicates_multiple_captures(self):
        data = {}
        saved = save(data, SITE, capture(), category="noise", note="Not useful here.", now=10)
        self.assertEqual(learn(data, SITE, capture("another", "run1", 11)), [])
        self.assertEqual(learn(data, SITE, capture("another", None, 11)), [])
        self.assertEqual(learn(data, SITE, capture("older", "r-old", 9)), [])
        self.assertEqual(learn(data, SITE, capture("c1", "run2", 12)), [])
        for i in range(3):
            current = capture(f"c{i+2}", "run2", 12)
            matched = learn(data, SITE, current)
            self.assertEqual(matched[0]["id"], saved["id"])
            self.assertEqual(matched[0]["match_count"], 1)
            self.assertEqual(matched[0]["last_observation_id"], "c2")
        matched = learn(data, SITE, capture("c5", "run3", 13))
        self.assertEqual(matched[0]["match_count"], 2)
        self.assertEqual(matched[0]["last_seen_at"], 13)
        self.assertEqual(matched[0]["last_observation_id"], "c5")
        self.assertEqual(learn(data, SITE, capture("duplicate", "run2", 14))[0]["match_count"], 2)
        self.assertEqual(snapshot(data)[SITE], matched)

    def test_queued_old_capture_does_not_count_as_later_learning(self):
        data = {}
        save(data, SITE, capture(observed_at=10), category=None, note="I reviewed this yesterday.", now=20)
        self.assertEqual(learn(data, SITE, capture("c2", "run2", 19)), [])
        self.assertEqual(learn(data, SITE, capture("c3", "run3", 21))[0]["last_seen_at"], 21)

    def test_timestamped_run_started_before_annotation_is_not_a_later_run(self):
        data = {}
        origin = "1780000000000000000-" + "a" * 32
        previous = "1780000000999999999-" + "b" * 32
        later = "1780000001000000001-" + "c" * 32
        save(data, SITE, capture("c1", origin, 1780000000), category="other", note="Owner note.",
             now=1780000001)
        self.assertEqual(learn(data, SITE, capture("c2", previous, 1780000002)), [])
        self.assertEqual(learn(data, SITE, capture("c3", later, 1780000002))[0]["match_count"], 1)

    def test_exact_multiset_route_and_accessible_state_are_identity(self):
        source = capture()
        original_key = screen_key(source, site=SITE)
        self.assertIsNotNone(original_key)
        changed_ids = [{**e, "id": f"changed{i}"} for i, e in enumerate(reversed(source["elements"]))]
        self.assertEqual(screen_key({**source, "elements": changed_ids}, site=SITE), original_key)
        for changed in (
            {**source, "url": "https://reelzappy.com/promotions"},
            {**source, "url": "https://www.reelzappy.com/lobby"},
            {**source, "elements": [*source["elements"], source["elements"][1]]},
            {**source, "elements": [row("Daily bonus", "heading"), row("Collect", "button", available=False)]},
            {**source, "elements": [row("Daily bonus", "heading"), row("Collect", "button", scope="Weekly")]},
        ):
            self.assertNotEqual(screen_key(changed, site=SITE), original_key)
        self.assertIsNone(screen_key({**source, "url": URL + "?private=token"}))
        self.assertIsNone(screen_key({**source, "elements": [row("Wallet", "status"),
                                                            row("Collect", "button")]}))

    def test_no_cross_site_or_incomplete_or_wrong_page_fingerprints(self):
        data = {}
        save(data, SITE, capture(), category="useful", note="", now=10)
        site = "sportzino"
        other = {**capture("c2", "run2", 11), "url": "https://sportzino.com/"}
        self.assertIsNone(screen_key(other, site=SITE))
        self.assertEqual(learn(data, site, other), [])
        for current in (
            {**capture("c2", "run2", 11), "url": "https://reelzappy.com/checkout"},
            {**capture("c2", "run2", 11), "review_code": "paid"},
            {**capture("c2", "run2", 11), "elements": capture()["elements"][:1]},
        ):
            self.assertEqual(learn(data, SITE, current), [])

    def test_edit_original_or_expired_capture_and_delete_do_not_clear_memory_early(self):
        data = {}
        source = capture()
        saved = save(data, SITE, source, category="page_state", note="old", now=10)
        learn(data, SITE, capture("c2", "run2", 15))
        updated = save(data, SITE, source, category="wrong_page", note="new",
                       pin={"x": .3, "y": .9}, annotation_id=saved["id"], now=20)
        self.assertEqual(updated["match_count"], 1)
        self.assertEqual(updated["created_at"], 10)
        self.assertEqual(updated["updated_at"], 20)
        with self.assertRaises(ValueError):
            save(data, SITE, capture("different"), category="other", note="move",
                 annotation_id=saved["id"], now=21)
        with self.assertRaises(ValueError):
            save(data, SITE, None, category="other", note="move",
                 pin={"x": 0, "y": 0}, annotation_id=saved["id"], now=21)
        save(data, SITE, None, category=None, note="after capture expired",
             pin=updated["pin"], annotation_id=saved["id"], now=22)
        self.assertEqual(snapshot(data)[SITE][0]["pin"], updated["pin"])
        delete(data, SITE, saved["id"])
        self.assertEqual(snapshot(data), {})
        self.assertEqual(learn(data, SITE, capture("c3", "run3", 30)), [])
        with self.assertRaises(ValueError):
            delete(data, SITE, saved["id"])

    def test_validation_rejects_empty_unsafe_metadata_and_storage_overflow(self):
        for bad in (
            {"category": None, "note": "\n\t "}, {"category": None, "note": "..."},
            {"category": "x" * 65}, {"note": "x" * 1001}, {"note": "hide\u202emethod"},
            {"pin": {"x": True, "y": 0}}, {"pin": {"x": .2, "y": float("nan")}},
            {"pin": {"x": .2, "y": 1.001}}, {"pin": {"x": .2, "y": .2, "x2": .4}},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                save({}, SITE, capture(), **{"category": "other", "note": "", **bad})
        data = {}
        for i in range(MAX_SITE_FLAGS):
            save(data, SITE, capture(f"c{i}"), category="useful", note="")
        with self.assertRaises(ValueError):
            save(data, SITE, capture("too-many"), category="useful", note="")
        self.assertEqual(len(snapshot(data)[SITE]), MAX_SITE_FLAGS)


if __name__ == "__main__":
    unittest.main()
