"""Bounded, read-only Linux telemetry for the dashboard's own environment.

Cgroup v2 measurements take priority. The /proc fallback only describes what
this process can see; it does not necessarily describe the physical host.
"""

import math
import os
import re
import threading
import time
from pathlib import Path, PurePosixPath


CGROUP = "cgroup"
VISIBLE_KERNEL = "visible-kernel"
DATA_FILESYSTEM = "dashboard-state-filesystem"
UNAVAILABLE = "unavailable"

MAX_PROC_READ = 1024 * 1024


def _read(path):
    try:
        with path.open("r", encoding="ascii") as handle:
            text = handle.read(MAX_PROC_READ + 1)
            return text if len(text) <= MAX_PROC_READ else ""
    except (OSError, UnicodeError):
        return ""


def _integer(value, minimum=0):
    token = value.strip()
    if not token or len(token) > 20 or not token.isascii() or not token.isdecimal():
        return None
    result = int(token)
    return result if result >= minimum else None


def _field(raw, wanted):
    for line in raw.splitlines():
        name, _, value = line.partition(" ")
        if name == wanted:
            return _integer(value)
    return None


def _cgroup_location(proc, mount):
    raw = _read(proc / "self" / "cgroup")
    path = next((line[3:] for line in raw.splitlines() if line.startswith("0::/")), None)
    if path is None:
        return None
    group = PurePosixPath(path)
    if group.anchor != "/" or ".." in group.parts:
        return None
    candidates = [mount.joinpath(*group.parts[1:])]
    # A bind-mounted slice may be presented at a different root in this
    # namespace. Only use a matching cgroup2 mount and only read beneath it.
    if path != "/":
        for line in _read(proc / "self" / "mountinfo").splitlines():
            front, _, back = line.partition(" - ")
            fields = front.split()
            if len(fields) < 5 or not back.startswith("cgroup2 ") or fields[4] != str(mount):
                continue
            root = PurePosixPath(fields[3])
            if root.anchor != "/" or ".." in root.parts or not group.is_relative_to(root):
                continue
            candidates.append(mount.joinpath(*group.relative_to(root).parts))
    for candidate in candidates:
        try:
            if candidate.is_dir():
                return candidate
        except OSError:
            pass
    return None


def _ancestor_directories(path, stop):
    # Stop at this process's mounted cgroup root; never read parent mounts.
    for directory in (path, *path.parents):
        yield directory
        if directory == stop:
            break


def _cpuset_count(raw):
    value = raw.strip()
    if not value or len(value) > 4096:
        return None
    ranges = []
    for entry in value.split(","):
        first, sep, last = entry.partition("-")
        start, end = _integer(first), _integer(last if sep else first)
        if start is None or end is None or start > end or end > 1_048_575:
            return None
        ranges.append((start, end))
    # Kernel output is normalized; merge anyway so malformed overlap never
    # inflates the effective CPU denominator.
    edge = -1
    count = 0
    for start, end in sorted(ranges):
        if end > edge:
            count += end - max(start, edge + 1) + 1
            edge = end
    return count or None


def _effective_cpu_capacity(path, cgroup_root):
    capacities = []
    cpus = _cpuset_count(_read(path / "cpuset.cpus.effective"))
    if cpus:
        capacities.append(cpus)
    for directory in _ancestor_directories(path, cgroup_root):
        fields = _read(directory / "cpu.max").split()
        if len(fields) == 2:
            quota, period = _integer(fields[0], 1), _integer(fields[1], 1)
            if quota is not None and period is not None:
                capacities.append(quota / period)
    if not cpus:
        try:
            detected = len(os.sched_getaffinity(0))
        except (AttributeError, OSError):
            detected = os.cpu_count()
        if detected:
            capacities.append(detected)
    return min(capacities) if capacities else None


def _kernel_cpu(proc):
    lines = _read(proc / "stat").splitlines()
    if not lines or not lines[0].startswith("cpu "):
        return None
    # Guest and guest_nice are included in user and nice already.
    fields = [_integer(value) for value in lines[0].split()[1:9]]
    if len(fields) < 4 or None in fields:
        return None
    total = sum(fields)
    idle = sum(fields[3:5])  # Idle + I/O wait; stalls have their own signal.
    cores = sum(1 for line in lines[1:] if re.match(r"^cpu[0-9]+[ \t]", line))
    return total, idle, cores or None


def _kernel_memory(proc):
    values = {}
    for line in _read(proc / "meminfo").splitlines():
        name, _, raw = line.partition(":")
        fields = raw.split()
        if name in {"MemTotal", "MemAvailable"} and len(fields) == 2 and fields[1] == "kB":
            number = _integer(fields[0])
            if number is not None:
                values[name] = number * 1024
    limit = values.get("MemTotal") or None
    available = values.get("MemAvailable")
    if limit is None:
        return {"used_bytes": None, "limit_bytes": None, "scope": UNAVAILABLE}
    return {
        "used_bytes": max(0, limit - available) if available is not None else None,
        "limit_bytes": limit,
        "scope": VISIBLE_KERNEL,
    }


def _memory(proc, group, cgroup_root):
    if group is not None:
        used = _integer(_read(group / "memory.current"))
        if used is not None:
            caps = [
                number
                for directory in _ancestor_directories(group, cgroup_root)
                if (number := _integer(_read(directory / "memory.max"))) is not None
            ]
            return {"used_bytes": used, "limit_bytes": min(caps) if caps else None, "scope": CGROUP}
    return _kernel_memory(proc)


def _pressure(path):
    amounts = {}
    for line in _read(path).splitlines():
        kind, _, fields = line.partition(" ")
        if kind not in ("some", "full"):
            continue
        for field in fields.split():
            if not field.startswith("avg10="):
                continue
            try:
                amount = float(field.removeprefix("avg10="))
            except ValueError:
                continue
            if math.isfinite(amount) and 0 <= amount <= 100:
                amounts[kind] = amount
    return amounts


def _io_pressure(proc, group):
    pressure = _pressure(group / "io.pressure") if group is not None else {}
    scope = CGROUP
    if not pressure:
        pressure = _pressure(proc / "pressure" / "io")
        scope = VISIBLE_KERNEL if pressure else UNAVAILABLE
    return {"some_avg10": pressure.get("some"), "full_avg10": pressure.get("full"), "scope": scope}


def _filesystem(directory):
    try:
        stats = os.statvfs(directory)
        unit = stats.f_frsize or stats.f_bsize
        total = stats.f_blocks * unit
        if total <= 0:
            raise ValueError("filesystem capacity unavailable")
        return {
            "used_bytes": max(0, total - stats.f_bfree * unit),
            "total_bytes": total,
            "free_bytes": max(0, stats.f_bavail * unit),
            "scope": DATA_FILESYSTEM,
            "sampled_at": int(time.time()),
        }
    except (AttributeError, OSError, ValueError):
        return _empty_filesystem()


def _empty_filesystem():
    return {"used_bytes": None, "total_bytes": None, "free_bytes": None,
            "scope": UNAVAILABLE, "sampled_at": None}


def _empty_metrics():
    return {
        "sampled_at": None,
        "cpu": {"usage_percent": None, "capacity_cores": None, "scope": UNAVAILABLE},
        "memory": {"used_bytes": None, "limit_bytes": None, "scope": UNAVAILABLE},
        "io": {"some_avg10": None, "full_avg10": None, "scope": UNAVAILABLE},
    }


class PerformanceMonitor:
    """Lazily refresh samples on demand, never collecting on an HTTP thread.

    A ZFS/storage stall may block statvfs; that worker is isolated from the
    fast read-only kernel sampler and is never joined on server shutdown.
    """

    METRICS_INTERVAL = 2
    FS_INTERVAL = 15
    MAX_CPU_SAMPLE_GAP = 95

    def __init__(self, directory, *, proc=Path("/proc"), cgroup=Path("/sys/fs/cgroup")):
        self._directory = Path(directory)
        self._proc = Path(proc)
        self._cgroup = Path(cgroup)
        self._started = time.monotonic()
        self._lock = threading.Lock()
        self._metrics = _empty_metrics()
        self._fs = _empty_filesystem()
        self._previous_cpu = None
        self._previous_cpu_time = None
        self._due = {"metrics": 0.0, "fs": 0.0}
        self._running = set()

    def _cpu(self, group, now):
        scope = UNAVAILABLE
        capacity = usage = previous_value = None
        if group is not None:
            consumed = _field(_read(group / "cpu.stat"), "usage_usec")
            if consumed is not None:
                scope = CGROUP
                capacity = _effective_cpu_capacity(group, self._cgroup)
                previous_value = ((scope, group, capacity), now, consumed)
        if previous_value is None:
            visible = _kernel_cpu(self._proc)
            if visible is not None:
                total, idle, capacity = visible
                scope = VISIBLE_KERNEL
                previous_value = ((scope, capacity), total, idle)

        previous, previous_time = self._previous_cpu, self._previous_cpu_time
        self._previous_cpu, self._previous_cpu_time = previous_value, now
        if (previous is not None and previous_value is not None and previous[0] == previous_value[0] and
                previous_time is not None and 0 < now - previous_time <= self.MAX_CPU_SAMPLE_GAP):
            elapsed, change = previous_value[1] - previous[1], previous_value[2] - previous[2]
            if scope == CGROUP and capacity and elapsed > 0 and change >= 0:
                usage = change / (elapsed * 1_000_000 * capacity) * 100
            elif scope == VISIBLE_KERNEL and elapsed > 0 and 0 <= change <= elapsed:
                usage = (elapsed - change) / elapsed * 100
        return {
            "usage_percent": round(min(100, usage), 1) if usage is not None else None,
            "capacity_cores": round(capacity, 4) if capacity else None,
            "scope": scope,
        }

    def _sample_metrics(self):
        group = _cgroup_location(self._proc, self._cgroup)
        return {
            "sampled_at": int(time.time()),
            "cpu": self._cpu(group, time.monotonic()),
            "memory": _memory(self._proc, group, self._cgroup),
            "io": _io_pressure(self._proc, group),
        }

    def _refresh(self, kind):
        sample = None
        try:
            sample = self._sample_metrics() if kind == "metrics" else _filesystem(self._directory)
        except (OSError, ValueError, OverflowError):
            if kind == "metrics":
                self._previous_cpu = self._previous_cpu_time = None
                sample = _empty_metrics()
            else:
                sample = _empty_filesystem()
        finally:
            with self._lock:
                if sample is not None:
                    if kind == "metrics":
                        self._metrics = sample
                    else:
                        self._fs = sample
                self._running.discard(kind)

    def snapshot(self):
        now = time.monotonic()
        with self._lock:
            for kind, interval in (("metrics", self.METRICS_INTERVAL), ("fs", self.FS_INTERVAL)):
                if kind not in self._running and now >= self._due[kind]:
                    self._due[kind] = now + interval
                    self._running.add(kind)
                    worker = threading.Thread(target=self._refresh, args=(kind,),
                                              name=f"dashboard-performance-{kind}", daemon=True)
                    try:
                        worker.start()
                    except RuntimeError:
                        self._running.discard(kind)
            # Workers replace dicts, never modifying a sample handed to an HTTP caller.
            return {
                **self._metrics,
                "filesystem": self._fs,
                "dashboard_uptime_seconds": max(0, int(now - self._started)),
            }
