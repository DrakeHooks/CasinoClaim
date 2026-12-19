import io
import os
import subprocess
import stat
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image
from dotenv import dotenv_values
from dashboard.live_view import LiveView, _capture_jpeg, _display_socket
import test_dashboard_server as fixture


ROUTE = "/api/live-view/frame"
HEADERS = {"X-Dashboard-Request": "1", "Sec-Fetch-Site": "same-origin"}
JPEG = b"\xff\xd8preview-fixture\xff\xd9"


class LiveViewHTTPTests(unittest.TestCase):
    setUp = fixture.DashboardTests.setUp
    new_dashboard = fixture.DashboardTests.new_dashboard
    save_config = fixture.DashboardTests.save_config
    control = fixture.DashboardTests.control
    request = fixture.DashboardTests.request
    state = fixture.DashboardTests.state

    def test_layout_add_enables_persists_reloads_and_remove_revokes(self):
        original = self.env_file.read_bytes()
        self.assertEqual(self.state()["live_view"], {"enabled": False})
        self.assertEqual(self.state()["workspace"], {})
        self.assertEqual(self.request("GET", ROUTE, extra=HEADERS)[0], 404)
        widget = {"id": "live-view", "width": 4, "height": 3, "pinned": True}
        body = {"page": "home", "widgets": [widget]}
        for headers in ({"Origin": "https://other.example"}, {"X-Dashboard-Request": "0"}):
            self.assertEqual(self.request("POST", "/api/workspace", body, extra=headers)[0], 403)
        self.assertEqual(self.env_file.read_bytes(), original)
        code, _, state = self.request("POST", "/api/workspace", body)
        self.assertEqual(code, 200)
        self.assertEqual(state["workspace"]["home"], [widget])
        self.assertEqual(state["live_view"], {"enabled": True})
        self.assertTrue(self.env_file.read_bytes().startswith(original))
        self.assertEqual(stat.S_IMODE(self.env_file.stat().st_mode), 0o600)
        self.assertEqual(dotenv_values(self.env_file)["DASHBOARD_LIVE_VIEW"], "1")
        with patch.dict(os.environ, {"DASHBOARD_LIVE_VIEW": "0"}):
            self.assertTrue(self.new_dashboard()._live_view.enabled)
        body["widgets"] = []
        code, _, state = self.request("POST", "/api/workspace", body)
        self.assertEqual((code, state["live_view"]), (200, {"enabled": False}))
        self.assertEqual(self.request("GET", ROUTE, extra=HEADERS)[0], 404)
        self.assertEqual(dotenv_values(self.env_file)["DASHBOARD_LIVE_VIEW"], "0")
        with patch.dict(os.environ, {"DASHBOARD_LIVE_VIEW": "1"}):
            self.assertFalse(self.new_dashboard()._live_view.enabled)

    def test_existing_saved_tile_is_migrated_but_unrelated_widget_does_not_enable_it(self):
        code, _, state = self.request("POST", "/api/workspace", {
            "page": "home", "widgets": [{"id": "logs", "width": 4, "height": 3}],
        })
        self.assertEqual((code, state["live_view"]), (200, {"enabled": False}))
        self.assertNotIn("DASHBOARD_LIVE_VIEW", dotenv_values(self.env_file))
        legacy = dict(self.dashboard._state)
        legacy["workspace"] = {"home": [{"id": "live-view", "width": 4, "height": 3}]}
        self.dashboard._write_state(legacy)
        reloaded = self.new_dashboard()
        self.assertTrue(reloaded._live_view.enabled)
        self.assertEqual(dotenv_values(self.env_file)["DASHBOARD_LIVE_VIEW"], "1")

    def test_unwritable_env_does_not_enable_or_save_a_disabled_tile(self):
        widget = {"id": "live-view", "width": 4, "height": 3}
        with patch.object(self.dashboard, "_save_live_view_setting", side_effect=OSError):
            code, _, body = self.request("POST", "/api/workspace", {"page": "home", "widgets": [widget]})
            self.assertEqual(code, 400, body)
            self.assertIn("writable", body["error"])
        self.assertFalse(self.state()["live_view"]["enabled"])
        self.assertEqual(self.state()["workspace"], {})

    def test_frame_requires_auth_host_and_same_origin_intent(self):
        capture = Mock(enabled=True)
        capture.frame.return_value = JPEG
        self.dashboard._live_view = capture
        self.assertEqual(self.state()["live_view"], {"enabled": True})
        for request, status in [
            ({"header": False, "extra": HEADERS}, 401),
            ({"extra": {**HEADERS, "Host": "public.example"}}, 403),
            ({"extra": {**HEADERS, "Origin": "https://other.example"}}, 403),
            ({"extra": {**HEADERS, "Sec-Fetch-Site": "same-site"}}, 403),
            ({"extra": {"X-Dashboard-Request": "1"}}, 403),
            ({"extra": {"X-Dashboard-Request": "1", "Referer": "https://public.example"}}, 403),
            ({}, 403),
        ]:
            with self.subTest(request=request):
                self.assertEqual(self.request("GET", ROUTE, **request)[0], status)
        self.assertEqual(self.request("HEAD", ROUTE, extra=HEADERS)[0], 405)
        self.assertEqual(self.request("POST", ROUTE, {"key": "Enter"})[0], 404)
        capture.frame.assert_not_called()
        code, headers, body = self.request("GET", ROUTE, extra=HEADERS)
        self.assertEqual((code, headers["Content-Type"], body), (200, "image/jpeg", JPEG))
        self.assertIn("no-store", headers["Cache-Control"])
        self.assertEqual(headers["Cross-Origin-Resource-Policy"], "same-origin")
        capture.frame.assert_called_once()
        code, _, body = self.request("GET", ROUTE, extra={
            "X-Dashboard-Request": "1", "Referer": self.origin + "/dashboard?ignored",
        })
        self.assertEqual((code, body), (200, JPEG))

    def test_full_view_uses_private_shell_and_existing_opt_in(self):
        for asset in ("/live-view", "/live-view.js", "/live-view.css"):
            with self.subTest(asset=asset):
                self.assertEqual(self.request("GET", asset, header=False)[0], 401)
                code, headers, _ = self.request("GET", asset)
                self.assertEqual(code, 200)
                self.assertIn("no-store", headers["Cache-Control"])
                self.assertEqual(headers["X-Frame-Options"], "DENY")
                self.assertEqual(headers["Referrer-Policy"], "same-origin")
        capture = Mock(enabled=False)
        self.dashboard._live_view = capture
        _, _, shell = self.request("GET", "/live-view")
        self.assertIn(b'data-standalone-live-view', shell)
        self.assertIn(b'id="live-view-canvas"', shell)
        self.assertEqual(self.request("GET", ROUTE, extra=HEADERS)[0], 404)
        self.assertEqual(self.request("POST", "/live-view", {"enabled": True})[0], 404)
        capture.frame.assert_not_called()
        capture.set_enabled.assert_not_called()

    def test_display_errors_are_retryable_and_do_not_leak_host_details(self):
        self.dashboard._live_view = Mock(enabled=True, frame=Mock(return_value=None))
        code, _, body = self.request("GET", ROUTE, extra=HEADERS)
        self.assertEqual(code, 503)
        self.assertEqual(body, {"error": "The bot display is not ready. Retrying is safe."})


class CaptureTests(unittest.TestCase):
    def test_local_only_and_never_connects_if_disabled_or_without_matching_socket(self):
        for rejected in ("", "localhost:99", "evil.example:2", ":9.1", ":99\n", "-I", "unix:9"):
            self.assertIsNone(_display_socket(rejected))
        self.assertEqual(_display_socket(":99.0"), Path("/tmp/.X11-unix/X99"))
        with patch("dashboard.live_view.subprocess.run") as run:
            self.assertIsNone(LiveView(enabled=False, display=":99").frame())
            self.assertIsNone(LiveView(enabled=True, display="remote:1").frame())
            with tempfile.TemporaryDirectory() as folder, patch(
                "dashboard.live_view._display_socket", return_value=Path(folder)
            ):
                self.assertIsNone(_capture_jpeg(":99"))
            run.assert_not_called()

    def test_bounded_capture_is_cached_and_does_not_block_another_viewer(self):
        called = threading.Event()
        done = threading.Event()
        results = []

        def capture(_):
            called.set()
            self.assertTrue(done.wait(2))
            return JPEG

        view = LiveView(enabled=True, display=":99")
        with patch("dashboard.live_view._capture_jpeg", side_effect=capture) as worker:
            thread = threading.Thread(target=lambda: results.append(view.frame()))
            thread.start()
            try:
                self.assertTrue(called.wait(2))
                self.assertIsNone(view.frame())
            finally:
                done.set()
                thread.join(2)
            self.assertEqual(results, [JPEG])
            self.assertEqual(view.frame(), JPEG)
            self.assertEqual(worker.call_count, 1)
            view._expires_at = 0.0
            self.assertEqual(view.frame(), JPEG)
            self.assertEqual(worker.call_count, 2)

    def test_validates_worker_bytes_and_handles_timeouts(self):
        with patch("dashboard.live_view.Path.lstat", return_value=Mock(st_mode=0o140777)), patch(
            "dashboard.live_view.subprocess.run", side_effect=[
                Mock(stdout=b"<html>not a JPEG</html>"), subprocess.TimeoutExpired("capture", 2), Mock(stdout=JPEG)
            ],
        ) as worker:
            self.assertIsNone(_capture_jpeg(":99"))
            self.assertIsNone(_capture_jpeg(":99"))
            self.assertEqual(_capture_jpeg(":99"), JPEG)
            for call in worker.call_args_list:
                self.assertLessEqual(call.kwargs["timeout"], 3)
                self.assertEqual(call.args[0][-2:], ["--capture", ":99"])
                self.assertFalse(call.kwargs.get("shell", False))

    @unittest.skipUnless(os.getenv("CASINO_TEST_X_DISPLAY"), "Needs an isolated test Xvfb display")
    def test_real_x11_display_over_the_authenticated_http_route(self):
        local = fixture.DashboardTests("test_auth_and_origin_are_required")
        local.setUp()
        try:
            local.dashboard._live_view = LiveView(enabled=True, display=os.environ["CASINO_TEST_X_DISPLAY"])
            code, _, frame = local.request("GET", ROUTE, extra=HEADERS)
            self.assertEqual(code, 200)
            with Image.open(io.BytesIO(frame)) as img:
                img.load()
                self.assertEqual(img.format, "JPEG")
                self.assertLessEqual(img.width, 960)
                self.assertLessEqual(img.height, 540)
                self.assertGreater(img.width, 100)
        finally:
            local.doCleanups()
