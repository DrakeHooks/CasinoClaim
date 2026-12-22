"""Adapter finish review, independently from live actions or reported success."""
from pathlib import Path
from unittest.mock import Mock, patch

import pytest

from dashboard.teach import TeachStore
from teach_hooks import passive_teach_run, remember_legacy_outcome, teach_run_id


SITE="dara"
URL="https://daracasino.com/"


def test_finish_carries_exact_same_site_caption_and_active_run_id():
    browser = Mock()
    with patch("teach_hooks.capture_enabled",return_value=True), \
         patch("teach_hooks._capture_store",return_value=None), \
         patch("teach_hooks.observe",return_value=True) as sample:
        with passive_teach_run(SITE,browser,shared=True):
            run = teach_run_id(SITE,browser)
            remember_legacy_outcome("Sportzino Daily Bonus Claimed!")
            remember_legacy_outcome("Dara Daily Bonus Claimed! and visit sales")
            remember_legacy_outcome("Dara Daily Bonus Unavailable.")
            remember_legacy_outcome("Dara Daily Bonus Unavailable.")
        sample.assert_called_once_with(browser,SITE,"finish",legacy_outcome="unavailable",run=run)

    with patch("teach_hooks.capture_enabled",return_value=True), \
         patch("teach_hooks._capture_store",return_value=None), \
         patch("teach_hooks.observe",return_value=True) as sample:
        with passive_teach_run(SITE,browser,shared=True):
            remember_legacy_outcome("Dara Daily Bonus Claimed!")
            remember_legacy_outcome("Dara Daily Bonus Unavailable.")
        assert sample.call_args.kwargs["legacy_outcome"] is None


def test_owner_finish_annotation_does_not_become_a_report_or_profile(tmp_path):
    store=TeachStore(tmp_path/"teach-mode.json")
    store.apply({"action":"capture","enabled":True})
    base={"url":URL,"blocked":False,"elements":[
        {"id":"receipt","role":"status","scope":"Daily Bonus","label":"Reward received","visible":True,"enabled":False},
        {"id":"buy","role":"button","scope":"","label":"Paid action","visible":True,"enabled":False,"unsafe":True}]}
    run="1234567890123456789-"+"a"*32
    store.record(SITE,"sample",{**base,"elements":base["elements"][:0]},run=run)
    store.record(SITE,"finish",base,"unverified",run)
    row=store.snapshot()["observations"][SITE][0]
    msg={"action":"label_finish","site":SITE,"observation_id":row["id"],"state":"claimed","element_id":"receipt"}
    result=store.apply(msg)["state"]
    saved=result["observations"][SITE][0]
    assert saved["legacy_outcome"]=="unverified" and not saved["decision"]
    assert saved["owner_finish"]=={"state":"claimed","element_id":"receipt","label":"Reward received"}
    assert not result["profiles"] and not result["popup_decisions"]
    with pytest.raises(ValueError):
        store.apply({**msg,"element_id":"buy"})
    with pytest.raises(ValueError):
        store.apply({**msg,"observation_id":result["observations"][SITE][1]["id"]})
    with pytest.raises(ValueError):
        store.apply({**msg,"state":"ready"})


def test_detailed_before_and_report_link_to_final_for_replay(tmp_path):
    store=TeachStore(tmp_path/"teach-mode.json")
    store.apply({"action":"capture","enabled":True})
    run="1234567890123456789-"+"b"*32
    base={"url":URL,"blocked":False,"elements":[]}
    store.record(SITE,"before",base,"ready",run)
    store.record(SITE,"after",base,"unavailable",run)
    store.record(SITE,"finish",base,run=run)
    row=store.snapshot()["observations"][SITE][0]
    assert row["has_previous"] and row["legacy_outcome"]=="unavailable"


def test_close_runtime_modules_stay_explicit_in_the_docker_build():
    root=Path(__file__).resolve().parents[1]
    ignores=set((root/".dockerignore").read_text().splitlines())
    df=(root/"Dockerfile").read_text()
    for module in ("teach_popup","teach_popup_rules","teach_popup_runner"):
        assert f"!{module}.py" in ignores
        assert module in next(line for line in df.splitlines() if 'RUN /venv/bin/python -c "import' in line)
    assert "!*.py" not in ignores and "**/*.sqlite*" in ignores


def test_shared_popup_checks_use_current_bound_run_and_never_replay_at_finish():
    from teach_hooks import shared_popup_checkpoint
    driver=Mock()
    store=Mock()
    with (patch("teach_hooks.capture_enabled",return_value=True),
          patch("teach_hooks._capture_store",return_value=store),
          patch("teach_hooks.monotonic",side_effect=range(0,50,2)),
          patch("teach_popup_runner.inspect_popup",return_value="none") as runner,
          patch("teach_hooks.observe",return_value=True)):
        with passive_teach_run("dara",driver,shared=True):
            run=teach_run_id("dara",driver)
            shared_popup_checkpoint(Mock(),"findElement")
            shared_popup_checkpoint(driver,"clickElement")
            shared_popup_checkpoint(driver,"get")
            runner.assert_not_called()
            shared_popup_checkpoint(driver,"get",completed=True)
            runner.assert_called_once_with(driver,"dara",run,store,allow_close=True)
        assert runner.call_args_list[1].kwargs == {"allow_close":False}
        assert len(runner.call_args_list)==2
        shared_popup_checkpoint(driver,"findElement")
        assert runner.call_count==2
