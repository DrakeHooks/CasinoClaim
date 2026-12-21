"""Screenshot and owner-element context stay separate from live actions."""
from unittest.mock import Mock

import pytest

import teach_capture
from dashboard.teach import TeachStore

SITE = "reelzappy"
URL = "https://reelzappy.com/lobby"


def page(*labels):
    return {"elements": [
        {"label": name, "role": "button" if name in ("Collect", "Buy") else "heading",
         "scope": "Daily Bonus" if name == "Collect" else "",
         "enabled": True, "visible": True, "bounds": [i, 20, 800, 910]}
        for i, name in enumerate(labels)]}


def test_scoped_element_memory_and_rejection(tmp_path):
    store = TeachStore(tmp_path / "teach.json")
    store.apply({"action": "capture", "enabled": True})

    def record(run, *labels):
        cleaned = teach_capture.sanitize(SITE, URL, page(*labels))
        store.record(SITE, "sample", cleaned, run=run)
        return store.snapshot()["observations"][SITE][0]

    source = record("first", "Daily Bonus", "Collect", "Buy")
    flag = dict(action="save_annotation", site=SITE, capture_id=source["id"],
                element_id="e2", intent="claim")
    for bad in ({"element_id":"e3"}, {"intent":"script"}, {"element_id":"unknown"}):
        with pytest.raises(ValueError):
            store.apply(flag | bad)
    state = store.apply(flag)["state"]
    mark = state["annotations"][SITE][0]
    assert mark["element_label"] == "Collect" and mark["intent"] == "claim"
    assert not state["profiles"] and not state["popup_decisions"]
    moved = record("second", "Promotion", "Daily Bonus", "Collect")
    assert moved["matched_annotations"] == [mark["id"]]
    assert moved["matched_elements"] == {mark["id"]: "e3"}
    assert not record("third", "Daily Bonus", "Collect", "Collect")["matched_annotations"]
    assert not record("fourth", "Daily Bonus", "Close")["matched_annotations"]
    assert store.snapshot()["annotations"][SITE][0]["match_count"] == 1


def test_each_eligible_capture_attempts_screen_and_boxes_are_separate(tmp_path, monkeypatch):
    store = TeachStore(tmp_path / "teach.json")
    store.apply({"action":"capture","enabled":True})
    assert store.visual_ticket() is not None
    browser = Mock()
    browser.get_current_url.return_value = URL
    raw = page("Daily Bonus", "Collect", "Buy")
    browser.execute_script.return_value = raw
    monkeypatch.setattr(teach_capture, "_capture_store", lambda site: store)
    screen = Mock(return_value=b"\xff\xd8\xffsample")
    monkeypatch.setattr("teach_visual.screen", screen)
    monkeypatch.setattr(store, "enqueue", store.record)
    for i in range(5):
        teach_capture.observe(browser, SITE, "sample", run=str(i))
    assert screen.call_count == 5
    assert len(store.snapshot()["observations"][SITE]) == 5
    for row in store.snapshot()["observations"][SITE]:
        assert row["visual"] and row["boxes"] == {"e1":[0,20,800,910],"e2":[1,20,800,910]}
        assert all("bounds" not in el for el in row["elements"])
    store.apply({"action":"set_visual","enabled":False})
    store.apply({"action":"capture","enabled":False})
    store.apply({"action":"capture","enabled":True})
    assert store.visual_ticket() is None
    assert all(not r["boxes"] for r in store.snapshot()["observations"][SITE])
