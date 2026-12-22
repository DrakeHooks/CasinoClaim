"""CI container smoke: enable and remove a real Xvfb preview through HTTP."""

import base64
import http.client
import io
import json
import os
from pathlib import Path
import time

from PIL import Image
from dotenv import dotenv_values


FRAME = "/api/live-view/frame"
ORIGIN = "http://127.0.0.1:8787"


def request(path, *, authorized=True, payload=None):
    headers = {"X-Dashboard-Request": "1", "Sec-Fetch-Site": "same-origin"}
    if authorized:
        auth = "admin:" + os.environ["DASHBOARD_PASSWORD"]
        headers["Authorization"] = "Basic " + base64.b64encode(auth.encode()).decode()
    post = payload is not None
    if post:
        headers.update(Origin=ORIGIN, **{"Content-Type": "application/json"})
    client = http.client.HTTPConnection("127.0.0.1", 8787, timeout=4)
    try:
        client.request("POST" if post else "GET", path, json.dumps(payload) if post else None, headers)
        response = client.getresponse()
        return response.status, response.headers, response.read()
    finally:
        client.close()


def save_workspace(widgets):
    code, _, state = request("/api/workspace", payload={"page": "home", "widgets": widgets})
    assert code == 200, code
    return json.loads(state)


if __name__ == "__main__":
    until = time.monotonic() + 24
    status = None
    while time.monotonic() < until:
        try:
            status, _, state = request("/api/state")
            if status == 200:
                break
        except (ConnectionError, TimeoutError):
            pass
        time.sleep(0.5)
    else:
        raise SystemExit(f"Dashboard did not become ready (last status: {status})")

    assert not json.loads(state)["live_view"]["enabled"]
    assert request(FRAME, authorized=False)[0] == 401
    assert request(FRAME)[0] == 404
    widget = {"id": "live-view", "width": 4, "height": 3}
    assert save_workspace([widget])["live_view"]["enabled"]
    settings = Path(os.getenv("DASHBOARD_ENV_PATH", ".env"))
    assert dotenv_values(settings)["DASHBOARD_LIVE_VIEW"] == "1"

    until = time.monotonic() + 12
    while time.monotonic() < until:
        status, headers, data = request(FRAME)
        if status == 200:
            break
        time.sleep(0.5)
    else:
        raise SystemExit(f"Authenticated Xvfb preview did not become ready (last status: {status})")
    assert headers.get("Content-Type") == "image/jpeg" and "no-store" in headers.get("Cache-Control")
    with Image.open(io.BytesIO(data)) as frame:
        frame.load()
        assert frame.format == "JPEG" and frame.size == (960, 540), frame.size

    assert not save_workspace([])["live_view"]["enabled"]
    assert dotenv_values(settings)["DASHBOARD_LIVE_VIEW"] == "0"
    assert request(FRAME)[0] == 404
    print("Verified live Xvfb frames, private opt-in, and immediate revocation without restarting the container.")
