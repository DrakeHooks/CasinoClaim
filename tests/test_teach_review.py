"""Control plane and observation boundaries; no live browser/site calls."""
from contextlib import contextmanager
import json
from unittest.mock import Mock, patch

import pytest


def test_review_only_paid_and_protected_flags_dedupe_and_do_not_authorize(tmp_path):
    from dashboard.teach import TeachStore
    store = TeachStore(tmp_path / "teach-mode.json")
    store.apply({"action":"capture","enabled": True})
    url = "https://daracasino.com/"
    paid = {"url":url, "blocked":True, "elements":[], "review_code":"paid"}
    security = {**paid,"review_code":"protected"}
    for snapshot in (paid, paid, security):
        store.record("dara","sample",snapshot)
    store.record("dara","gap",None)
    data = store.snapshot()
    assert data["mode"] == "shadow" and data["review_count"] == 3
    assert [item["kind"] for item in data["review"]] == ["paid_or_play","protected","no_capture"]
    assert data["review"][0]["count"] == 2
    assert not any(s["elements"] or s["decision"].get("claim_id") for s in data["observations"]["dara"])
    paid_id = data["review"][0]["id"]
    resp = store.apply({"action":"ack_review","site":"dara","review_id":paid_id})
    assert "does not authorize" in resp["message"]
    store.record("dara","sample",paid)
    assert store.snapshot()["review_count"] == 1  # the later capture also resolved the gap
    old = next(item for item in store.snapshot()["review"] if item["id"]==paid_id)
    assert old["acknowledged"] and old["count"]==3
    store = TeachStore(tmp_path / "teach-mode.json")
    assert store.snapshot()["review_count"] == 1
    with pytest.raises(ValueError):
        store.apply({"action":"ack_review","site":"zula","review_id":paid_id})
    assert store.snapshot()["profiles"] == {}


def test_phase_changes_do_not_duplicate_the_same_candidate():
    from teach_review import record_notice, snapshot_notices
    data = {}
    capture = {"id":"first","url":"https://daracasino.com/", "stage":"sample",
               "elements":[{"role":"button","label":"Collect","scope":"Daily Bonus","id":"a"}],
               "decision":{"state":"ready","claim_id":"a"}}
    record_notice(data,"dara","action_candidate",now=1,observation=capture,state="ready")
    again = {**capture,"id":"second","stage":"before",
             "elements":[{**capture["elements"][0],"id":"b"}],"decision":{"state":"ready","claim_id":"b"}}
    record_notice(data,"dara","action_candidate",now=2,observation=again,state="ready")
    rows = snapshot_notices(data)
    assert len(rows)==1 and rows[0]["observation_id"]=="second" and rows[0]["count"]==2
    changed = {**again,"elements":[{**again["elements"][0],"label":"Claim reward"}]}
    record_notice(data,"dara","action_candidate",now=3,observation=changed,state="ready")
    assert len(snapshot_notices(data))==2


def test_store_loads_prior_version_without_losing_profiles(tmp_path):
    from dashboard.teach import TeachStore
    path = tmp_path / "teach-mode.json"
    old = {"version":1,"capture_enabled":False,"profiles":{"dara":{"url":"https://daracasino.com/","rules":{}}},
           "observations":{},"fixtures":{},"suggestions":{},"reports":{},"history":{}}
    path.write_text(json.dumps(old),encoding="utf-8")
    data = TeachStore(path).snapshot()
    assert data["profiles"] == old["profiles"] and not data["storage_error"]


def test_passive_hooks_are_bounded_and_cannot_mask_an_adapter_exception():
    from teach_hooks import passive_teach_run, shared_browser_boundary
    driver = Mock()
    with patch("teach_hooks.capture_enabled",return_value=True),          patch("teach_hooks.observe",return_value=False) as observe,          patch("teach_hooks.monotonic",side_effect=range(0,40,2)),          patch("teach_hooks.note_gap",side_effect=OSError("fixture error")) as note:
        with pytest.raises(RuntimeError, match="legacy"):
            with passive_teach_run("cashoomo",driver,shared=True):
                for _ in range(7):
                    shared_browser_boundary(driver,"clickElement")
                shared_browser_boundary(driver,"executeScript")
                shared_browser_boundary(Mock(),"get")
                raise RuntimeError("legacy")
        assert observe.call_count == 5  # four intermediate plus one final
        note.assert_called_once()
        assert len({call.kwargs["run"] for call in observe.call_args_list}) == 1
    with patch("teach_hooks.observe") as observer:
        shared_browser_boundary(driver,"get")
        observer.assert_not_called()


def test_final_teach_observation_precedes_legacy_wallet_and_browser_close():
    import balance_gatherer as balances
    events = []
    browser = Mock()
    @contextmanager
    def own_window():
        yield browser
        events.append("close")

    with patch("teach_hooks.capture_enabled",return_value=True),          patch("teach_hooks.observe",side_effect=lambda *_a,**_k: events.append("observe") or True),          patch("balance_gatherer.capture_browser_balance",side_effect=lambda *_a,**_k: events.append("wallet")):
        with balances.balance_browser(own_window(),"dara") as existing:
            assert existing is browser
            events.append("legacy")
    assert events == ["legacy","observe","wallet","close"]


def test_capture_enqueue_drops_instead_of_waiting_on_dashboard_lock(tmp_path):
    from threading import Event, Thread
    from dashboard.teach import TeachStore
    store = TeachStore(tmp_path / "teach-mode.json")
    store.apply({"action":"capture","enabled":True})
    locked, release, finished = Event(), Event(), Event()

    def hold_state():
        with store._lock:
            locked.set()
            release.wait(3)

    result = []

    def incoming_sample():
        result.append(store.enqueue("dara","gap",None))
        finished.set()

    writer = Thread(target=hold_state)
    sample = Thread(target=incoming_sample)
    writer.start()
    assert locked.wait(2)
    try:
        sample.start()
        assert finished.wait(1)
        assert result == [False]
    finally:
        release.set()
        writer.join(3)
        sample.join(3)
