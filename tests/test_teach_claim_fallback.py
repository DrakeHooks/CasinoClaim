"""Teach-mode fallback against only local fixture pages and mocked browsers."""
import os
import time
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from dashboard.teach import TeachStore
from teach_claim_fallback import BOUND, DOC, fallback_collect
from teach_capture import READ_VISIBLE


SITE="reelzappy"
URL="https://reelzappy.com/lobby"


def element(role,label,scope=""):
    return {"role":role,"label":label,"scope":scope,"visible":True,"enabled":True}


READY={"elements":[element("heading","Daily Bonus"),element("button","Collect","Daily Bonus")]}
EMPTY={"elements":[element("heading","Daily Bonus")]}
RECEIPT={"elements":[element("heading","Daily Bonus"),
                     element("status","Congratulations, reward received","Daily Bonus")]}


def run_id():
    return f"{time.time_ns()}-{'a'*32}"


def action(store,kind,**args):
    return store.apply(dict(action=kind,site=SITE,**args))


def record(store, raw):
    from teach_capture import sanitize
    store.record(SITE,"sample",sanitize(SITE,URL,raw))
    return store.snapshot()["observations"][SITE][0]["id"]


@pytest.fixture
def store(tmp_path):
    s=TeachStore(tmp_path/"teach-mode.json")
    s.apply({"action":"capture","enabled":True})
    s.apply({"action":"set_adapter_policy","scope":"global","mode":"adapter_with_teach"})
    ready=record(s,READY)
    negative=record(s,EMPTY)
    receipt=record(s,RECEIPT)
    action(s,"train_page",observation_id=ready)
    action(s,"label",observation_id=ready,element_id="e1",role="reward")
    action(s,"label",observation_id=ready,element_id="e2",role="claim")
    action(s,"label",observation_id=receipt,element_id="e2",role="success")
    action(s,"fixture",observation_id=ready,expected={"state":"ready","claim_id":"e2"})
    action(s,"fixture",observation_id=negative,expected={"state":"unknown"})
    return s


def enroll(store):
    action(store,"replay")
    action(store,"set_claim_fallback",enabled=True,confirm=True)
    return run_id()


class Browser:
    def __init__(self,store,receipt=RECEIPT,raise_click=False):
        self.current_url=URL
        self.store=store
        self.receipt=receipt
        self.raise_click=raise_click
        self.clicks=0
        self.native=0
        self.changed_at=None
        self.raw=READY
        self.target=SimpleNamespace(id="native-button",click=self.click)

    def click(self):
        assert self.store.snapshot()["live_claim_fallback"]["enrollments"][SITE]["status"]=="reserved"
        self.clicks+=1
        if self.raise_click:
            raise RuntimeError("uncertain transport")

    def execute_script(self,script,*args):
        if script==READ_VISIBLE:
            return self.receipt if self.clicks else self.raw
        if script==BOUND:
            self.native+=1
            return {"button":self.target,"panel":SimpleNamespace(id="card"),"label":"collect",
                    "doc":"changed" if self.native==self.changed_at else "doc"}
        assert script==DOC
        return "doc"


def use(store,browser,run):
    with patch("teach_capture._capture_store",return_value=store), \
         patch("teach_hooks.current_adapter_run",return_value=run), \
         patch("teach_claim_fallback.sleep"):
        return fallback_collect(browser,SITE)


def test_only_armed_after_replay_and_later_run_clicks_once_with_receipt(store):
    earlier=run_id()
    with pytest.raises(ValueError,match="Run replay"):
        action(store,"set_claim_fallback",enabled=True,confirm=True)
    run=enroll(store)
    b=Browser(store)
    assert use(store,b,earlier) is None and b.native==0
    assert use(store,b,run)=="claimed"
    assert use(store,b,run_id()) is None and b.clicks==1
    assert store.snapshot()["live_claim_fallback"]["enrollments"][SITE]["status"]=="used"


@pytest.mark.parametrize("raises",[True,False])
def test_uncertain_hold_blocks_retry_or_rearm_after_restart(store,raises):
    run=enroll(store)
    b=Browser(store,receipt=EMPTY,raise_click=raises)
    assert use(store,b,run)=="unverified"
    assert b.clicks==1
    restarted=TeachStore(store.path)
    for enabled in (False,True):
        with pytest.raises(ValueError,match="may already have been sent"):
            action(restarted,"set_claim_fallback",enabled=enabled,confirm=True)
    assert use(restarted,b,run_id()) is None and b.clicks==1
    assert any(row["kind"]=="live_fallback" for row in restarted.snapshot()["review"])


def test_changed_final_binding_does_not_click_or_release_for_same_run(store):
    run=enroll(store)
    b=Browser(store)
    b.changed_at=3
    assert use(store,b,run) is None and b.clicks==0
    assert use(store,b,run) is None and b.native==3
    assert use(store,b,run_id())=="claimed" and b.clicks==1


def test_durable_pending_reservation_blocks_another_dashboard_process(store):
    run=enroll(store)
    approval=store.claim_fallback_profile(SITE,run)[0]
    peer=TeachStore(store.path)
    assert store.reserve_claim_fallback(SITE,run,approval)
    assert peer.reserve_claim_fallback(SITE,run,approval) is None
    recovered=TeachStore(store.path)
    assert recovered.snapshot()["live_claim_fallback"]["enrollments"][SITE]["status"]=="held"


def test_pause_changed_page_and_unsupported_adapter_do_not_click(store):
    run=enroll(store)
    b=Browser(store)
    store.apply({"action":"capture","enabled":False})
    assert use(store,b,run) is None and b.native==0
    store.apply({"action":"capture","enabled":True})
    b.current_url=URL+"?order=1"
    assert use(store,b,run) is None and b.native==0
    b.current_url=URL
    b.raw={"blocked":True,"review_code":"protected","elements":[]}
    assert use(store,b,run) is None and b.native==0
    action(store,"set_claim_fallback",enabled=False)
    with pytest.raises(ValueError,match="unavailable"):
        store.apply({"action":"set_claim_fallback","site":"dara","enabled":True,"confirm":True})


def test_real_offline_dom_only_action_in_exact_free_card():
    chromium=os.environ.get("CHROMIUM")
    if not chromium or not os.path.isfile(chromium):
        pytest.skip("Set CHROMIUM to exercise the offline bound scanner")
    playwright=pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=chromium,args=["--no-sandbox"])
        p=b.new_page()
        p.route("**/*",lambda route:route.abort())
        p.route(URL,lambda route:route.fulfill(content_type="text/html",body=
            '<section class="daily-reward-card"><h2>Daily Bonus</h2><button type="button">Collect</button></section>'))
        p.goto(URL)
        scan=lambda:p.evaluate("([src,args])=>{const r=new Function(src)(...args);return r ? r.label : null}",[BOUND,[URL,"daily bonus",["collect"]]])
        assert scan()=="collect"
        p.locator("section").evaluate("(el)=>el.insertAdjacentHTML('beforeend','<button>Buy</button>')")
        assert scan() is None
        p.get_by_text("Buy",exact=True).evaluate("(el)=>el.remove()")
        p.locator("section").evaluate("(el)=>el.insertAdjacentHTML('beforeend','<button>Collect</button>')")
        assert scan() is None
        p.locator("button").last.evaluate("(el)=>el.remove()")
        p.locator("button").evaluate("(el)=>el.setAttribute('onclick','window.location.assign(\"/checkout\")')")
        assert scan() is None
        # A site-specific free daily panel with a text-only heading is still
        # recognized; the separate store's Buy control is never scoped to it.
        p.set_content('<div role="dialog"><button>Buy more coins</button><div class="daily-bonus-box-wrap">'
                      '<span>Daily Bonus</span><button type="button">Collect</button></div></div>')
        assert scan()=="collect"
        raw = p.evaluate("([src,args])=>new Function(src)(...args)", [READ_VISIBLE,[URL]])
        assert any(e["label"]=="Collect" and e["scope"]=="Daily Bonus" for e in raw["elements"])
        assert sum(e["role"]=="heading" and e["label"]=="Daily Bonus" for e in raw["elements"])==1
        b.close()


def test_native_explicit_receipt_allows_no_taught_receipt_but_requires_clear_baseline(store):
    # User's reward examples can be ready and non-ready; no receipt label required.
    profile=store._data["profiles"][SITE]
    profile["rules"].pop("success")
    run=enroll(store)
    b=Browser(store,receipt=EMPTY)
    with patch("teach_capture._capture_store",return_value=store), \
         patch("teach_hooks.current_adapter_run",return_value=run), \
         patch("teach_claim_fallback.sleep"):
        assert fallback_collect(b,SITE) is None and b.clicks==0
        for baseline in (None,True):
            assert fallback_collect(b,SITE,verify_receipt=lambda:baseline) is None and b.clicks==0
        assert fallback_collect(b,SITE,verify_receipt=lambda:bool(b.clicks))=="claimed"
        assert b.clicks==1


def test_generic_taught_receipt_cannot_override_unconfirmed_native_result(store):
    run=enroll(store)
    browser=Browser(store)
    with patch("teach_capture._capture_store",return_value=store), \
         patch("teach_hooks.current_adapter_run",return_value=run), \
         patch("teach_claim_fallback.sleep"):
        assert fallback_collect(browser,SITE,verify_receipt=lambda:False)=="unverified"
        assert browser.clicks==1


def test_approved_claim_fallback_respects_global_and_site_veto(store):
    run=enroll(store)
    browser=Browser(store)
    def policy(scope,mode,**other):
        store.apply(dict(action="set_adapter_policy",scope=scope,mode=mode,**other))
    policy("site","adapter_with_teach",site=SITE)
    policy("global","adapter_only")
    assert use(store,browser,run) is None and browser.native==0
    assert store.snapshot()["live_claim_fallback"]["enrollments"][SITE]["status"]=="paused"
    policy("global","adapter_with_teach")
    policy("site","adapter_only",site=SITE)
    assert use(store,browser,run) is None and browser.native==0
    policy("site","inherit",site=SITE)
    assert use(store,browser,run)=="claimed" and browser.clicks==1
