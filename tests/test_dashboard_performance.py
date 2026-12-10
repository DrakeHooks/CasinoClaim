import base64
import http.client
import json
import os
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from dashboard import performance
from dashboard.server import Dashboard


class PerformanceSamplerTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.proc = self.root / "proc"
        self.cgroup = self.root / "cgroup"

    def write(self, path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="ascii")

    def monitor(self):
        return performance.PerformanceMonitor(self.root, proc=self.proc, cgroup=self.cgroup)

    def test_nested_cgroup_measures_use_effective_quota_and_native_pressure(self):
        group = self.cgroup / "outer" / "service"
        self.write(self.proc / "self" / "cgroup", "0::/outer/service\n")
        self.write(group / "cpu.stat", "usage_usec 10000000\nuser_usec 1000\n")
        self.write(group / "cpu.max", "max 100000\n")
        self.write(group / "cpuset.cpus.effective", "0-3,6\n")
        self.write(group.parent / "cpu.max", "150000 100000\n")
        self.write(group / "memory.current", "262144000\n")
        self.write(group / "memory.max", "max\n")
        self.write(group.parent / "memory.max", "1073741824\n")
        self.write(group / "io.pressure", "some avg10=12.50 avg60=4.10 total=400\nfull avg10=1.75 total=200\n")

        monitor = self.monitor()
        with patch.object(performance.time, "monotonic", return_value=10):
            initial = monitor._sample_metrics()
        self.assertEqual(initial["cpu"], {"usage_percent": None, "capacity_cores": 1.5, "scope": "cgroup"})
        self.assertEqual(initial["memory"], {"used_bytes": 262144000, "limit_bytes": 1073741824, "scope": "cgroup"})
        self.assertEqual(initial["io"], {"some_avg10": 12.5, "full_avg10": 1.75, "scope": "cgroup"})

        self.write(group / "cpu.stat", "usage_usec 13000000\n")
        with patch.object(performance.time, "monotonic", return_value=14):
            sampled = monitor._sample_metrics()
        self.assertEqual(sampled["cpu"]["usage_percent"], 50.0)
        self.write(group / "cpu.stat", "usage_usec 30000000\n")
        with patch.object(performance.time, "monotonic", return_value=48):
            self.assertEqual(monitor._sample_metrics()["cpu"]["usage_percent"], 33.3)
        with patch.object(performance.time, "monotonic", return_value=200):
            self.assertIsNone(monitor._sample_metrics()["cpu"]["usage_percent"])

    def test_visible_kernel_fallback_does_not_claim_physical_host_scope(self):
        self.write(self.proc / "self" / "cgroup", "2:memory:/old\n")
        self.write(self.proc / "stat", "cpu  100 1 10 200 9 2 3 4 10 12\ncpu0 0\ncpu1 0\n")
        self.write(self.proc / "meminfo", "MemTotal: 6000 kB\nMemAvailable: 4500 kB\n")
        self.write(self.proc / "pressure" / "io", "some avg10=0.75\nfull avg10=NaN\n")
        monitor = self.monitor()
        with patch.object(performance.time, "monotonic", return_value=10):
            self.assertIsNone(monitor._sample_metrics()["cpu"]["usage_percent"])
        self.write(self.proc / "stat", "cpu  120 1 20 260 19 2 3 4 21 28\ncpu0 0\ncpu1 0\n")
        with patch.object(performance.time, "monotonic", return_value=14):
            sample = monitor._sample_metrics()
        self.assertEqual(sample["cpu"], {"usage_percent": 30., "capacity_cores": 2, "scope": "visible-kernel"})
        self.assertEqual(sample["memory"], {"used_bytes": 1500 * 1024, "limit_bytes": 6000 * 1024, "scope": "visible-kernel"})
        self.assertEqual(sample["io"], {"some_avg10": 0.75, "full_avg10": None, "scope": "visible-kernel"})

    def test_cgroup_mount_root_offset_and_unlimited_memory(self):
        group = self.cgroup / "task"
        self.write(self.proc / "self" / "cgroup", "0::/scope/task\n")
        self.write(self.proc / "self" / "mountinfo",
                   f"11 10 0:33 /scope {self.cgroup} ro - cgroup2 cgroup ro\n")
        self.write(group / "memory.current", "1024000\n")
        self.write(group / "memory.max", "max\n")
        self.write(self.proc / "meminfo", "MemTotal: 6000 kB\nMemAvailable: 4500 kB\n")
        sample = self.monitor()._sample_metrics()
        self.assertEqual(sample["memory"], {"used_bytes": 1024000, "limit_bytes": None, "scope": "cgroup"})

    def test_missing_and_malformed_readings_are_json_null(self):
        self.write(self.proc / "self" / "cgroup", "0::/../unrelated\n")
        self.write(self.proc / "stat", "cpu  0 1 2 invalid\n")
        self.write(self.proc / "meminfo", "MemTotal: invalid kB\nMemAvailable: 333 kB\n")
        self.write(self.proc / "pressure" / "io", "some avg10=101.0\nfull avg10=-1\n")
        sample = self.monitor()._sample_metrics()
        self.assertIsNone(sample["cpu"]["usage_percent"])
        self.assertEqual(sample["cpu"]["scope"], "unavailable")
        self.assertIsNone(sample["memory"]["limit_bytes"])
        self.assertIsNone(sample["io"]["some_avg10"])
        json.dumps(sample, allow_nan=False)

    def test_filesystem_uses_state_path_and_availability_for_unprivileged_user(self):
        stat = SimpleNamespace(f_frsize=512, f_bsize=4096, f_blocks=100, f_bfree=40, f_bavail=20)
        with patch.object(performance.os, "statvfs", return_value=stat) as read:
            sample = performance._filesystem(self.root)
        read.assert_called_once_with(self.root)
        self.assertEqual((sample["used_bytes"], sample["total_bytes"], sample["free_bytes"]),
                         (60 * 512, 100 * 512, 20 * 512))
        self.assertNotIn(str(self.root), json.dumps(sample))

    def test_disk_stall_does_not_hold_requests_or_prevent_other_sampling(self):
        monitor = self.monitor()
        entered = threading.Event()
        release = threading.Event()

        def stalled(_directory):
            entered.set()
            release.wait(4)
            return performance._empty_filesystem()

        with patch.object(performance, "_filesystem", side_effect=stalled) as filesystem:
            try:
                first = monitor.snapshot()
                self.assertEqual(first["dashboard_uptime_seconds"], 0)
                self.assertTrue(entered.wait(1))
                cutoff = time.monotonic() + 1
                while time.monotonic() < cutoff:
                    second = monitor.snapshot()
                    if second["sampled_at"] is not None:
                        break
                    time.sleep(.01)
                self.assertIsNotNone(second["sampled_at"])
                self.assertIsNone(second["filesystem"]["sampled_at"])
                self.assertEqual(filesystem.call_count, 1)
            finally:
                release.set()


class PerformanceEndpointTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        with socket.socket() as reserve:
            reserve.bind(("127.0.0.1", 0))
            self.port = reserve.getsockname()[1]
        self.origin = f"http://127.0.0.1:{self.port}"
        variables = patch.dict(os.environ, {
            "DASHBOARD_USERNAME": "admin", "DASHBOARD_PASSWORD": "long-test-password",
            "DASHBOARD_HOST": "127.0.0.1", "DASHBOARD_PORT": str(self.port),
            "DASHBOARD_ORIGIN": self.origin, "DASHBOARD_ENV_PATH": str(root / ".env"),
            "DASHBOARD_STATE_PATH": str(root / "dashboard-state.json"),
            "DASHBOARD_DISCORD_INVITE": "", "DASHBOARD_TIMEZONE": "UTC",
        })
        variables.start()
        self.addCleanup(variables.stop)
        self.dashboard = Dashboard(lambda: {}, lambda _: None, lambda _: None, catalog=[])
        self.dashboard._performance = performance.PerformanceMonitor(
            root, proc=root / "proc", cgroup=root / "cgroup",
        )
        self.assertTrue(self.dashboard.start())
        self.addCleanup(self.dashboard.stop)

    def request(self, method, path, *, authed=True, extra=None, body=None):
        headers = dict(extra or {})
        if authed:
            token = base64.b64encode(b"admin:long-test-password").decode()
            headers["Authorization"] = "Basic " + token
        if body is not None:
            headers.update({
                "Content-Type": "application/json", "Origin": self.origin,
                "X-Dashboard-Request": "1",
            })
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=3)
        try:
            conn.request(method, path, body=json.dumps(body) if body is not None else None, headers=headers)
            response = conn.getresponse()
            return response.status, dict(response.getheaders()), json.loads(response.read())
        finally:
            conn.close()

    def test_requires_auth_and_rejects_cross_site_origins(self):
        for path in ("/api/performance", "/performance-widgets.js", "/performance-widgets.css"):
            self.assertEqual(self.request("GET", path, authed=False)[0], 401)
        self.assertEqual(self.request("GET", "/api/performance", extra={"Origin": "https://other.test"})[0], 403)
        self.assertEqual(self.request("GET", "/api/performance", extra={"Sec-Fetch-Site": "cross-site"})[0], 403)
        self.assertEqual(self.request("POST", "/api/performance", body={})[0], 404)
        code, headers, payload = self.request("GET", "/api/performance", extra={"Sec-Fetch-Site": "same-origin"})
        self.assertEqual(code, 200)
        self.assertIn("no-store", headers["Cache-Control"])
        self.assertEqual(set(payload), {
            "sampled_at", "cpu", "memory", "io", "filesystem", "dashboard_uptime_seconds",
        })
        self.assertNotIn("long-test-password", json.dumps(payload))

    def test_optional_workspace_tiles_can_be_pinned_without_seeding(self):
        status, _, state = self.request("GET", "/api/state")
        self.assertEqual(status, 200)
        self.assertEqual(state["workspace"], {})
        widgets = [
            {"id": name, "width": 6, "height": 2, "pinned": True}
            for name in ("system-performance", "next-claims", "balance-coverage")
        ]
        status, _, state = self.request("POST", "/api/workspace", body={"page": "home", "widgets": widgets})
        self.assertEqual(status, 200)
        self.assertEqual(state["workspace"]["home"], widgets)
