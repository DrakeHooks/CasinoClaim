"""Adapter-only is a master veto, not a change to legacy behavior or evidence."""
import json
from unittest.mock import patch

import pytest

import teach_adapter_policy as policy
from dashboard.teach import TeachStore
from teach_capture import catalog_rows
from teach_popup_rules import summary
from teach_popup_runner import inspect_popup
from test_teach_popup_store import _Browser, _run_id, POPUP, SITE


def mode(store, mode, site=None):
    return store.apply({"action":"set_adapter_policy","scope":"site" if site else "global","mode":mode,
                        **({"site":site} if site else {})})["state"]


def test_master_and_site_switches_keep_plain_capture_and_catalog(tmp_path):
    store=TeachStore(tmp_path/"teach-mode.json")
    assert store.snapshot()["adapter_policy"]=={"default":policy.ONLY,"sites":{}}
    assert set(store.snapshot()["live_claim_fallback"]["coverage"]) == {s["id"] for s in catalog_rows()}
    assert store.snapshot()["live_claim_fallback"]["coverage"]["stake"]["mode"]=="manual_only"
    store.apply({"action":"capture","enabled":True})
    mode(store,policy.WITH,"sportzino")
    assert not store.teach_actions_allowed("sportzino")
    mode(store,policy.WITH)
    assert store.teach_actions_allowed("sportzino") and store.teach_actions_allowed("reelzappy")
    mode(store,policy.ONLY,"sportzino")
    assert not store.teach_actions_allowed("sportzino") and store.teach_actions_allowed("reelzappy")
    store.record("sportzino","finish",{"url":"https://sportzino.com/","blocked":False,"elements":[]})
    assert store.snapshot()["observations"]["sportzino"]
    mode(store,policy.INHERIT,"sportzino")
    assert store.teach_actions_allowed("sportzino")
    mode(store,policy.ONLY)
    assert not store.teach_actions_allowed("reelzappy") and store.capture_enabled
    with pytest.raises(ValueError):
        mode(store,"anything","sportzino")
    reopened=TeachStore(store.path)
    assert not reopened.teach_actions_allowed("sportzino") and reopened.capture_enabled


def test_existing_live_decision_migrates_and_cannot_click_in_adapter_only(tmp_path):
    store=TeachStore(tmp_path/"teach-mode.json")
    store.apply({"action":"capture","enabled":True})
    store.record(SITE,"popup_candidate",POPUP,run=_run_id())
    flag=next(r for r in store.snapshot()["review"] if r["kind"]=="popup_candidate")
    body={"action":"judge_popup","site":SITE,"review_id":flag["id"],"decision":"close_once"}
    with pytest.raises(ValueError,match="Adapter \\+ Teach"):
        store.apply(body)
    mode(store,policy.WITH)
    store.apply(body)
    raw=json.loads(store.path.read_text())
    raw.pop("adapter_policy")
    store.path.write_text(json.dumps(raw))
    reopened=TeachStore(store.path)
    assert reopened.teach_actions_allowed(SITE)
    mode(reopened,policy.ONLY,SITE)
    b=_Browser(reopened)
    assert inspect_popup(b,SITE,_run_id(),reopened)=="held"
    assert b.popup.clicks==0
    assert not reopened.claim_fallback_profile(SITE,_run_id())
    assert reopened.snapshot()["popup_decisions"][0]["status"]=="active"


def test_in_flight_reservation_rechecks_mode_immediately_before_click(tmp_path):
    store=TeachStore(tmp_path/"teach-mode.json")
    store.apply({"action":"capture","enabled":True})
    mode(store,policy.WITH)
    store.record(SITE,"popup_candidate",POPUP,run=_run_id())
    flag=next(r for r in store.snapshot()["review"] if r["kind"]=="popup_candidate")
    result=store.apply({"action":"judge_popup","site":SITE,"review_id":flag["id"],"decision":"close_once"})
    row=result["state"]["popup_decisions"][0]
    real=store.popup_dispatch_allowed
    def veto(*args,**kwargs):
        mode(store,policy.ONLY)
        return real(*args,**kwargs)
    b=_Browser(store)
    with patch.object(store,"popup_dispatch_allowed",side_effect=veto):
        assert inspect_popup(b,SITE,_run_id(),store)=="not_sent"
    assert b.popup.clicks==0
    assert store.snapshot()["popup_decisions"][0]["id"]==row["id"]


def test_site_mode_cannot_authorize_manual_only_browser(tmp_path):
    store=TeachStore(tmp_path/"teach-mode.json")
    store.apply({"action":"capture","enabled":True})
    mode(store,policy.WITH)
    mode(store,policy.WITH,"stake")
    assert not store.teach_actions_allowed("stake")
