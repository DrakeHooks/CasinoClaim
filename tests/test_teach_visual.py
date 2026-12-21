"""Offline visual dashboard, privacy gates, and owner annotation lifecycle."""
import base64
import io
import os
from time import time_ns
import unittest
from unittest.mock import Mock

import pytest
from PIL import Image

from dashboard.teach import TeachStore, store_for
from teach_capture import READ_VISIBLE, sanitize
from teach_popup import SCAN_PROMO, popup_key
import teach_visual
import test_dashboard_server as fixture


SITE = "fortunecoins"
URL = "https://fortunewins.com/public-lobby/lobby"
HEADERS = {"X-Dashboard-Request": "1", "Sec-Fetch-Site": "same-origin"}
OBSERVED = {"url": URL, "blocked": False, "elements": [
    {"id":"e1","role":"dialog","label":"Gift Trail","scope":"","enabled":True,"visible":True},
    {"id":"e2","role":"button","label":"Close","scope":"Gift Trail","enabled":True,"visible":True},
]}


def _png():
    stream = io.BytesIO()
    Image.new("RGB", (1400, 850), "purple").save(stream,"PNG")
    return stream.getvalue()


def _jpeg():
    b = Mock()
    b.driver = None
    b.execute_script.return_value = [1,1400,850,1,0,0,7]
    b.get_screenshot_as_base64.return_value = base64.b64encode(_png()).decode()
    return teach_visual.screen(b, URL)


def test_screen_normalizes_and_refuses_changed_or_unsafe_document():
    raw = _jpeg()
    assert raw[:3] == b"\xff\xd8\xff"
    with Image.open(io.BytesIO(raw)) as thumbnail:
        assert thumbnail.size == (1200,729)
    b = Mock()
    b.driver = None
    b.execute_script.return_value = None
    assert teach_visual.screen(b,URL) is None
    b.get_screenshot_as_base64.assert_not_called()
    b.execute_script.side_effect = [[1,1400,850,1,0,0,7], [2,1400,850,1,0,0,7]]
    b.get_screenshot_as_base64.return_value = base64.b64encode(_png()).decode()
    assert teach_visual.screen(b,URL) is None


def test_visual_enable_expiry_bounds_and_no_symlink_or_disk_publication(tmp_path, monkeypatch):
    d = tmp_path / "private"
    assert teach_visual.save(d,"a"*32,_jpeg())
    assert d.stat().st_mode & 0o777 == 0o700
    assert (d / ("a"*32+".jpg")).stat().st_mode & 0o777 == 0o600
    assert teach_visual.get(d,"../secret") is None
    (d / ("b"*32+".jpg")).symlink_to(d / ("a"*32+".jpg"))
    assert teach_visual.get(d,"b"*32) is None
    assert teach_visual.prune(d) == {"a"*32}
    monkeypatch.setattr(teach_visual,"MAX_IMAGES",1)
    assert teach_visual.save(d,"c"*32,_jpeg())
    assert teach_visual.prune(d) == {"c"*32}
    os.utime(d / ("c"*32+".jpg"), (1,1))
    assert teach_visual.get(d,"c"*32) is None
    assert teach_visual.prune(d) == set()
    link = tmp_path / "outside"
    link.symlink_to(d,target_is_directory=True)
    assert not teach_visual.save(link, "d"*32,_jpeg())


def test_store_mark_match_review_and_preference_revokes_queued_images(tmp_path):
    store=TeachStore(tmp_path/"teach-mode.json")
    with pytest.raises(ValueError, match="Enable read-only"):
        store.apply({"action":"set_visual","enabled":True})
    assert store.visual_ticket() is None
    store.apply({"action":"capture","enabled":True})
    store.apply({"action":"set_visual","enabled":True})
    stale = store.visual_ticket()
    store.apply({"action":"set_visual","enabled":False})
    store.apply({"action":"set_visual","enabled":True})
    store.record(SITE,"popup",OBSERVED, run="run-1", visual=(stale,_jpeg()))
    state=store.snapshot()
    prior=state["observations"][SITE][0]
    assert not prior["visual"]
    assert state["review"][0]["kind"] == "observed_popup"
    flag = dict(action="save_annotation",site=SITE,capture_id=prior["id"],
                category="popup_noise",note="Seasonal upsell; not the daily reward",pin={"x":.5,"y":.25})
    with pytest.raises(ValueError,match="original screenshot"):
        store.apply(flag)
    # Same duplicate can gain an image if the first snapshot had none.
    store.record(SITE,"popup",OBSERVED,run="run-1",visual=(store.visual_ticket(),_jpeg()))
    state=store.apply(flag)["state"]
    mark=state["annotations"][SITE][0]
    assert mark["note"] == flag["note"] and mark["pin"] == flag["pin"]
    assert state["observations"][SITE][0]["visual"]
    assert any(r["kind"]=="owner_flag" and r["annotation_id"]==mark["id"] for r in state["review"])
    assert not state["profiles"] and not state["popup_decisions"]
    run=f"{time_ns()}-{'b'*32}"
    store.record(SITE,"popup",OBSERVED,run=run)
    state=store.snapshot()
    newer=state["observations"][SITE][0]
    assert newer["matched_annotations"] == [mark["id"]]
    assert state["annotations"][SITE][0]["match_count"] == 1
    assert not newer["visual"]
    state=store.apply({"action":"set_visual","enabled":False})["state"]
    assert store.visual(prior["id"]) is None
    assert all(not capture["visual"] for capture in state["observations"][SITE])
    assert state["annotations"][SITE]
    final=store.apply({"action":"delete_annotation","site":SITE,"annotation_id":mark["id"]})["state"]
    assert SITE not in final["annotations"] and not any(r["kind"]=="owner_flag" for r in final["review"])
    assert not final["observations"][SITE][0]["matched_annotations"]


class VisualHTTPTest(unittest.TestCase):
    setUp = fixture.DashboardTests.setUp
    new_dashboard = fixture.DashboardTests.new_dashboard
    save_config = fixture.DashboardTests.save_config
    control = fixture.DashboardTests.control
    request = fixture.DashboardTests.request

    def test_images_are_private_authenticated_jpeg_not_in_state(self):
        store = store_for(self.state_file)
        for act in ("capture","set_visual"):
            self.assertEqual(self.request("POST","/api/teach",{"action":act,"enabled":True})[0],200)
        jpg = _jpeg()
        store.record(SITE,"popup",OBSERVED, run="test",visual=(store.visual_ticket(),jpg))
        state = self.request("GET","/api/teach",extra=HEADERS)[2]
        capture = state["observations"][SITE][0]
        self.assertTrue(capture["visual"])
        self.assertNotIn("image_data",capture)
        path = f'/api/teach/visual?capture_id={capture["id"]}'
        self.assertEqual(self.request("GET",path,header=False,extra=HEADERS)[0],401)
        self.assertEqual(self.request("GET",path)[0],403)
        self.assertEqual(self.request("GET",path,extra={**HEADERS,"Sec-Fetch-Site":"cross-site"})[0],403)
        self.assertEqual(self.request("HEAD",path,extra=HEADERS)[0],405)
        self.assertEqual(self.request("GET",path+"&capture_id=bad",extra=HEADERS)[0],404)
        code,headers,body = self.request("GET",path,extra=HEADERS)
        self.assertEqual((code,headers["Content-Type"],body),(200,"image/jpeg",jpg))
        self.assertIn("no-store",headers["Cache-Control"])
        self.assertEqual(headers["Cross-Origin-Resource-Policy"],"same-origin")


def test_real_chromium_popup_and_sensitive_input_gate():
    chromium = os.environ.get("CHROMIUM")
    if not chromium or not os.path.isfile(chromium):
        pytest.skip("Set CHROMIUM to run the optional offline visual fixture")
    playwright = pytest.importorskip("playwright.sync_api")
    with playwright.sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=chromium,args=["--no-sandbox"])
        page = browser.new_page(viewport={"width":900,"height":600})
        page.route("**/*", lambda route: route.abort())
        page.route(URL, lambda route: route.fulfill(content_type="text/html; charset=utf-8", body="""
            <main><h1>Casino Lobby</h1><dialog open style='width: 370px'>
            <h2>Santa’s Gift Trail</h2><button aria-label='Close'>×</button>
            <p>One gift for $6.99</p></dialog></main>"""))
        page.goto(URL)

        class Driver:
            driver = None
            def execute_script(self, script, *args):
                return page.evaluate("([src, args]) => new Function(src)(...args)", [script,args])

            def get_screenshot_as_base64(self):
                return base64.b64encode(page.screenshot()).decode()

        driver = Driver()
        obs = sanitize(SITE, URL, driver.execute_script(READ_VISIBLE,URL,True))
        assert any(e["label"]=="Gift Trail" for e in obs["elements"])
        assert teach_visual.screen(driver,URL,popup_only=True)
        promo = page.evaluate("([src,url]) => { const r=new Function(src)(url); if (r) { delete r.target; delete r.panel; } return r; }", [SCAN_PROMO,URL])
        assert promo["close_label"]=="Close" and "santa's gift trail" in popup_key(promo)
        page.evaluate("document.querySelector('dialog').innerHTML += '<input type=password>'")
        assert not teach_visual.screen(driver,URL,popup_only=True)
        page.evaluate("document.querySelector('dialog').remove()")
        assert driver.execute_script(READ_VISIBLE,URL,True) is None
        assert not teach_visual.screen(driver,URL,popup_only=True)
        browser.close()
