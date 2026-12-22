"""The two shared adapters only hand off at explicit no-claim checkpoints."""
import asyncio
from unittest.mock import Mock, patch

import pytest

import lonestarAPI as lone
import realprizeAPI as real
from teach_claim_fallback import ELIGIBLE


@pytest.mark.parametrize("module,id",[(lone,"lonestar"),(real,"realprize")])
def test_signed_daily_panel_and_fresh_receipt_are_required(module,id):
    assert id in ELIGIBLE
    driver=Mock()
    state={"loggedIn":True,"dailyStage":"pending"} if module is lone else {"teachDailySurface":True}
    if module is lone:
        driver.execute_script.side_effect=[[],["daily-receipt"]]
    def observe(_driver,*args):
        if args and args[0]==real._TEACH_RECEIPTS:
            return next(receipts)
        return state
    receipts=iter([[],["daily-receipt"]])
    def fallback(browser,site,*,verify_receipt):
        assert browser is driver and site==id and verify_receipt() is True
        return "claimed"
    with patch.object(module,"_observe",side_effect=observe), \
         patch.object(lone,"_on_site",return_value=True), \
         patch.object(lone,"_site_stop_status",return_value=None), \
         patch("teach_claim_fallback.fallback_available",return_value=True), \
         patch("teach_claim_fallback.fallback_collect",side_effect=fallback) as fn:
        assert module._teach_after_no_dispatch(driver)=="claimed"
        state["popup"]={"kind":"promo"}
        assert module._teach_after_no_dispatch(driver) is None
        fn.assert_called_once()


def test_real_prize_never_runs_fallback_after_possible_collect_or_launcher():
    driver=Mock()
    for event in ({"candidate":{"phase":"daily","element":object()}},
                  {"opener":object()}):
        with patch.object(real,"_observe",return_value=event), \
             patch.object(real,"_click",return_value=False), \
             patch.object(real,"_teach_after_no_dispatch") as callback:
            assert asyncio.run(real._claim(driver))[0]==real.UNVERIFIED
            callback.assert_not_called()


@pytest.mark.parametrize("site,script,args",[
    ("realprize.com",real._TEACH_RECEIPTS,[]),
    ("lonestarcasino.com",lone._STATE_SCRIPT,["teach-receipts"]),
])
def test_explicit_shared_receipt_scans_on_offline_dom(site,script,args):
    import os
    chromium=os.getenv("CHROMIUM")
    if not chromium or not os.path.isfile(chromium):
        pytest.skip("Set CHROMIUM for the offline receipt DOM fixtures")
    playwright=pytest.importorskip("playwright.sync_api")
    url=f"https://{site}/"
    with playwright.sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=chromium,args=["--no-sandbox"])
        page=browser.new_page()
        page.route("**/*",lambda route:route.abort())
        page.route(url,lambda route:route.fulfill(content_type="text/html",body=
            '<header><div data-testid="wallet-balance">12.40</div></header>'))
        page.goto(url)
        def evaluate(content):
            page.locator("body").evaluate("(n,v)=>n.innerHTML=v",
                '<header><div data-testid="wallet-balance">12.40</div></header>'+content)
            return page.evaluate("([src,args])=>new Function(src)(...args)",[script,args])
        assert evaluate('') == []
        assert evaluate('<div role="status">Congratulations! You received 1 SC</div>') == []
        assert evaluate('<div role="status">Your daily bonus has been successfully collected</div>') == ["daily-receipt"]
        assert evaluate('<div role="status">This daily bonus was already claimed</div>') == []
        cases='<div role="status">Daily bonus collected</div><div role="status">Daily reward claimed</div>'
        assert evaluate(cases) is None
        browser.close()
