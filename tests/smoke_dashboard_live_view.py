"""CI container smoke: the real Xvfb screen through authenticated loopback HTTP."""

import base64
import http.client
import io
import json
import os
import time

from PIL import Image


def get(path, *, authorized=True):
    headers = {"X-Dashboard-Request": "1", "Sec-Fetch-Site": "same-origin"}
    if authorized:
        auth = "admin:" + os.environ["DASHBOARD_PASSWORD"]
        headers["Authorization"] = "Basic " + base64.b64encode(auth.encode()).decode()
    client = http.client.HTTPConnection("127.0.0.1", 8787, timeout=4)
    try:
        client.request("GET", path, headers=headers)
        response = client.getresponse()
        return response.status, response.headers, response.read()
    finally:
        client.close()


if __name__ == "__main__":
    route = "/api/live-view/frame"
    until = time.monotonic() + 24
    status = None
    while time.monotonic() < until:
        try:
            status, _, state = get("/api/state")
            if status == 200 and json.loads(state)["live_view"]["enabled"]:
                status, headers, data = get(route)
                if status == 200:
                    break
        except (ConnectionError, TimeoutError):
            pass
        time.sleep(0.5)
    else:
        raise SystemExit(f"Authenticated Xvfb preview did not become ready (last status: {status})")

    assert get(route, authorized=False)[0] == 401
    assert headers.get("Content-Type") == "image/jpeg" and "no-store" in headers.get("Cache-Control")
    with Image.open(io.BytesIO(data)) as frame:
        frame.load()
        assert frame.format == "JPEG" and frame.size == (960, 540), frame.size
    print("Verified: the private dashboard served a live, resized frame from the container's Xvfb display.")
