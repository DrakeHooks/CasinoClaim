"""End-to-end local profile approval and protection around Teach Mode."""
import base64
import http.client
import json
import os
import socket
import stat
from unittest.mock import Mock, patch

import pytest

from dashboard.server import Dashboard
from dashboard.teach import TeachStore
from teach_capture import observe, safe_page, sanitize


URL = "https://reelzappy.com/lobby"


def element(role, label, scope=""):
    return {"role": role, "label": label, "scope": scope, "visible": True, "enabled": True}


def sample(button):
    rows = [element("heading", "Daily Bonus"),
            element("button", "Collect", "Weekly Reward")]
    if button:
        rows.append(element("button", button, "Daily Bonus"))
    return sanitize("reelzappy", URL, {"elements": rows})


def select(store, elements, stage="before"):
    store.record("reelzappy", stage, elements)
    return store.snapshot()["observations"]["reelzappy"][0]["id"]


def action(store, action, **kwargs):
    return store.apply({"action": action, "site": "reelzappy", **kwargs})


def test_captures_replay_approves_and_reverts_a_shadow_repair(tmp_path):
    store = TeachStore(tmp_path / "teach-mode.json")
    assert store.capture_enabled is False
    assert store.snapshot()["mode"] == "shadow"
    store.record("reelzappy", "before", sample("Collect"))
    assert store.snapshot()["observations"] == {}
    store.apply({"action":"capture", "enabled":True})
    first = select(store, sample("Collect"))
    action(store, "train_page", observation_id=first)
    action(store, "label", observation_id=first, element_id="e1", role="reward")
    with pytest.raises(ValueError, match="reward panel"):
        action(store, "label", observation_id=first, element_id="e2", role="claim")
    action(store, "label", observation_id=first, element_id="e3", role="claim")
    action(store, "fixture", observation_id=first, expected={"state":"ready", "claim_id":"e3"})
    negative = select(store, sample(None))
    action(store, "fixture", observation_id=negative, expected={"state":"unknown"})
    good = action(store, "replay")["state"]["reports"]["reelzappy"]
    assert good["passed"]
    changed = select(store, sample("Claim reward"))
    action(store, "fixture", observation_id=changed, expected={"state":"ready", "claim_id":"e3"})
    assert not action(store, "replay")["state"]["reports"]["reelzappy"]["passed"]
    preview = action(store, "preview", observation_id=changed)["state"]
    assert preview["observations"]["reelzappy"][0]["preview"]["state"] == "unknown"
    proposal = action(store, "label", observation_id=changed, element_id="e3", role="claim")
    pending = proposal["state"]["suggestions"]["reelzappy"][0]
    assert pending["cases_passed"] == 3
    assert "profile" not in pending and "base" not in pending
    assert len(proposal["state"]["profiles"]["reelzappy"]["rules"]["claim"]) == 1
    approved = action(store, "approve", suggestion_id=pending["id"])["state"]
    assert len(approved["profiles"]["reelzappy"]["rules"]["claim"]) == 2
    assert approved["reports"]["reelzappy"]["passed"]
    after = select(store, sample("Claim reward"))
    snapshot = store.snapshot()["observations"]["reelzappy"][0]
    assert snapshot["id"] == after and snapshot["worker_status"] == "ok"
    assert snapshot["decision"]["state"] == "ready"
    assert "sample" not in snapshot
    reopened = TeachStore(tmp_path / "teach-mode.json")
    assert reopened.snapshot()["rollback_available"]["reelzappy"]
    assert stat.S_IMODE(reopened.path.stat().st_mode) == 0o600
    assert not action(reopened, "rollback")["state"]["rollback_available"]["reelzappy"]
    assert not action(reopened, "replay")["state"]["reports"]["reelzappy"]["passed"]


@pytest.mark.parametrize("url", [
    "http://reelzappy.com", "https://reelzappy.com.evil.test", "https://reelzappy.com@evil.test",
    "https://reelzappy.com/checkout", "https://reelzappy.com/lobby/verify", "https://reelzappy.com/lobby/abc123",
    "https://reelzappy.com//profile", "https://reelzappy.com/lobby/%2f", "https://reelzappy.com:8080/lobby",
])
def test_sensitive_or_unapproved_routes_not_recorded(url):
    assert safe_page("reelzappy", url) is None


def test_observation_strips_personal_data_and_never_calls_browser_when_disabled(tmp_path):
    observation = sanitize("reelzappy", URL + "?secret=123#user", {"elements":[
        element("heading", "Daily bonus"), element("button", "Close", "Rewards promotion"),
        element("text", "Coin balance 50.71"), element("button", "claim user@example.test"),
        element("other", "Buy coins"), {"role":"status","label":"Daily bonus","visible":"yes"}]})
    assert observation["url"] == URL
    assert [e["label"] for e in observation["elements"]] == ["Daily bonus","Close"]
    blocked = sanitize("reelzappy", URL, {"blocked":True,"elements":observation["elements"]})
    assert blocked["elements"] == []
    browser = Mock()
    with patch.dict(os.environ, {"DASHBOARD_PASSWORD":"test", "DASHBOARD_STATE_PATH":str(tmp_path/"dash.json")}):
        observe(browser, "reelzappy", "before")
    browser.get_current_url.assert_not_called()
    browser.execute_script.assert_not_called()


def test_teach_http_origin_auth_and_assets(tmp_path):
    with socket.socket() as reserve:
        reserve.bind(("127.0.0.1",0))
        port=reserve.getsockname()[1]
    origin = "http://127.0.0.1:" + str(port)
    values = {
        "DASHBOARD_HOST":"127.0.0.1", "DASHBOARD_PORT":str(port),
        "DASHBOARD_ORIGIN":origin, "DASHBOARD_USERNAME":"admin",
        "DASHBOARD_PASSWORD":"test-only-secret", "DASHBOARD_STATE_PATH":str(tmp_path/"dashboard-state.json"),
    }

    def req(method, path, headers=None, value=None):
        conn=http.client.HTTPConnection("127.0.0.1",port,timeout=3)
        try:
            conn.request(method,path,None if value is None else json.dumps(value),headers or {})
            response=conn.getresponse()
            return response.status,response.read()
        finally:
            conn.close()

    with patch.dict(os.environ, values):
        dash=Dashboard(lambda:{},lambda _:None,lambda _:None,catalog=[])
        assert dash.start()
        try:
            assert req("GET","/api/teach")[0] == 401
            auth={"Authorization":"Basic " + base64.b64encode(b"admin:test-only-secret").decode()}
            assert req("GET","/api/teach",auth)[0] == 403
            same={**auth,"X-Dashboard-Request":"1","Origin":origin,"Content-Type":"application/json"}
            cross={**same,"Origin":"https://unrelated.test"}
            assert req("POST","/api/teach",cross,{"action":"capture","enabled":True})[0] == 403
            status, data = req("GET","/api/teach",same)
            assert status == 200 and json.loads(data)["capture_enabled"] is False
            status, data = req("POST","/api/teach",same,{"action":"capture","enabled":True})
            assert status == 200 and json.loads(data)["state"]["capture_enabled"] is True
            assert req("POST","/api/teach",same,{"action":"run","site":"reelzappy"})[0] == 400
            for path in ("/teach.js","/teach.css"):
                assert req("GET",path,auth)[0] == 200
        finally:
            dash.stop()


def test_reel_zappy_collect_dispatch_and_result_stay_with_legacy_adapter():
    import reelzappyAPI as api
    sb, evidence, target = Mock(), Mock(), Mock()
    sequence = []

    def probe(_browser, name):
        if name == "daily":
            return {"daily":True,"enabled":True,"locked":False}
        if name == "receipts":
            return ["new receipt"] if target.click.called else []
        if name == "collect":
            sequence.append("legacy target")
            return target
        if name == "store":
            return Mock()
        return None

    def captured(_browser, site, stage, outcome=None, run=None):
        assert site == "reelzappy" and run
        sequence.append((stage, outcome))

    with (patch.object(api,"_login",return_value=None),
          patch.object(api,"_wait_signed_in",return_value=None),
          patch.object(api,"capture_reelzappy_header") as balance,
          patch.object(api,"_probe",side_effect=probe),
          patch.object(api,"observe_teach",side_effect=captured)):
        status, reason, timer = api._run(sb, "not-an-account", "not-a-password", evidence)

    target.click.assert_called_once_with()
    balance.assert_called_once_with(sb)
    assert (status,timer) == (api.CLAIMED,None)
    assert "receipt" in reason
    assert sequence == [("before","ready"),"legacy target",("after","claimed")]


def test_verification_block_never_turns_into_a_shadow_action():
    import reelzappyAPI as api
    sb, evidence = Mock(), Mock()
    with (patch.object(api,"_login",return_value="human verification"),
          patch.object(api,"capture_reelzappy_header") as balance,
          patch.object(api,"observe_teach") as capture,
          patch.object(api,"_probe") as probe):
        status, _, _ = api._run(sb, "not-an-account", "not-a-password", evidence)
    assert status == api.UNVERIFIED
    balance.assert_not_called()
    capture.assert_not_called()
    probe.assert_not_called()
