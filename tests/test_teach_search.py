"""No live browsing: one-time future popup search composes with the guarded dispatcher."""
import time
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from dashboard.teach import TeachStore
from teach_popup_runner import inspect_popup


SITE = "fortunecoins"
URL = "https://fortunewins.com/public-lobby/lobby"
OBS = {"url":URL,"blocked":False,"dialog_count":1,"elements":[
    {"id":"e1","role":"dialog","label":"Gift Trail","scope":"","visible":True,"enabled":True},
]}
POP = {"url":URL,"title":"Santa’s Gift Trail","close_label":"Close","kind":"promo"}


def run_id(char="a"):
    return f"{time.time_ns()}-{char*32}"


@pytest.fixture
def setup(tmp_path):
    store=TeachStore(tmp_path/"teach-mode.json")
    store.apply({"action":"capture","enabled":True})
    store.apply({"action":"set_adapter_policy","scope":"global","mode":"adapter_with_teach"})
    store.record(SITE,"popup",OBS,run=run_id("b"))
    state=store.snapshot()
    capture=state["observations"][SITE][0]
    assert capture["can_search_close"] and capture["dialog_title"]=="Gift Trail"
    base={"action":"save_annotation","site":SITE,"capture_id":capture["id"],"category":"popup_noise",
          "note":"Offer, not my daily reward","future_action":"search_close"}
    return store,base


def _scan(target, **extra):
    return {**POP,"panel":SimpleNamespace(id="panel"),"target":target,"document_key":"doc",**extra}


def test_explicit_search_no_same_run_and_exact_verified_close_once(setup):
    store,base=setup
    old=run_id("b")
    with pytest.raises(ValueError,match="Confirm"):
        store.apply(base)
    assert store.snapshot()["annotations"] == {}
    row=store.apply({**base,"confirm":True})["state"]["close_searches"][0]
    assert not store.has_close_search(SITE,old)
    run=run_id()
    assert store.has_close_search(SITE,run)
    target=Mock(id="native")
    def click():
        assert store.snapshot()["close_searches"][0]["status"]=="reserved"
    target.click.side_effect=click
    with patch("teach_popup_runner.teach_popup.scan_popup",return_value=_scan(target)),          patch("teach_popup_runner.teach_popup.popup_closed",return_value=True):
        assert inspect_popup(object(),SITE,old,store,search_observation=OBS) == "candidate"
        target.click.assert_not_called()
        assert inspect_popup(object(),SITE,run,store,search_observation=OBS) == "closed"
        assert inspect_popup(object(),SITE,run_id("c"),store,search_observation=OBS) == "candidate"
    target.click.assert_called_once()
    assert store.snapshot()["close_searches"][0]["id"]==row["id"]
    assert store.snapshot()["close_searches"][0]["status"]=="closed"
    assert not store.snapshot()["popup_decisions"]


def test_waits_for_exact_matching_popup_and_holds_when_no_verified_close(setup):
    store,base=setup
    store.apply({**base,"confirm":True})
    run=run_id()
    with patch("teach_popup_runner.teach_popup.scan_popup",return_value=None):
        assert inspect_popup(object(),SITE,run,store,
            search_observation={**OBS,"elements":[{**OBS["elements"][0],"label":"Another Deal"}]})=="none"
        store.finish_close_search_run(SITE,run)
        assert store.snapshot()["close_searches"][0]["status"]=="active"
        assert inspect_popup(object(),SITE,run,store,search_observation=OBS)=="none"
        store.finish_close_search_run(SITE,run)
    state=store.snapshot()
    assert state["close_searches"][0]["last_result"]=="no_verified_close"
    assert state["close_searches"][0]["status"]=="held"
    assert any(r["kind"]=="close_search" and not r["acknowledged"] for r in state["review"])


def test_existing_keep_wins_and_ambiguous_source_cannot_authorize(setup):
    store,base=setup
    for sample in ({**OBS,"dialog_count":2},
                   {**OBS,"blocked":True,"elements":[],"review_code":"paid"},
                   {**OBS,"elements":[{**OBS["elements"][0],"label":"Daily Reward Offer"}]}):
        store.record(SITE,"popup",sample,run=run_id())
        cap=store.snapshot()["observations"][SITE][0]
        assert not cap["can_search_close"]
        with pytest.raises(ValueError,match="clearly named"):
            store.apply({**base,"capture_id":cap["id"],"confirm":True})
    store.apply({**base,"confirm":True})
    run=run_id("b")
    store.record(SITE,"popup_candidate",POP,run=run)
    flag=next(r for r in store.snapshot()["review"] if r["kind"]=="popup_candidate")
    store.apply({"action":"judge_popup","site":SITE,"review_id":flag["id"],"decision":"keep"})
    target=Mock(id="native")
    with patch("teach_popup_runner.teach_popup.scan_popup",return_value=_scan(target)):
        assert inspect_popup(object(),SITE,run,store,search_observation=OBS)=="keep"
    target.click.assert_not_called()
    store.finish_close_search_run(SITE,run)
    assert store.snapshot()["close_searches"][0]["last_result"]=="existing_decision"


def test_revoke_or_remove_mark_prevents_search_and_restart_holds_reserved(setup):
    store,base=setup
    data=store.apply({**base,"confirm":True})["state"]
    row=data["close_searches"][0]
    run=run_id()
    assert store.has_close_search(SITE,run)
    store.apply({"action":"revoke_close_search","site":SITE,"decision_id":row["id"]})
    assert not store.has_close_search(SITE,run)
    data=store.apply({**base,"confirm":True})["state"]
    row=next(r for r in data["close_searches"] if r["status"]=="active")
    run=run_id()
    matched=store.match_close_search(SITE,OBS,POP,run)
    from teach_popup import popup_key
    assert store.reserve_close_search(SITE,popup_key(POP),matched["id"],run)
    with pytest.raises(ValueError,match="in flight"):
        store.apply({"action":"delete_annotation","site":SITE,"annotation_id":row["annotation_id"]})
    restored=TeachStore(store.path)
    assert next(r for r in restored.snapshot()["close_searches"] if r["id"]==row["id"])["last_result"]=="unverified"
    assert not restored.has_close_search(SITE,run_id())
