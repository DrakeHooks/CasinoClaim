"""On-demand, read-only frames of CasinoClaim's own local X11 display.

There is no RFB/WebSocket bridge, remote host selector, or keyboard/mouse API.
The worker encodes in memory, and is killed on timeout. Keep one JPEG per bot.
"""

import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import threading
import time

_CACHE_SECONDS = 1.0
_CAPTURE_TIMEOUT = 2.5
_FRAME_LIMIT = 512 * 1024
_DISPLAY = re.compile(r":([0-9]{1,3})(?:\.0)?\Z")


def _display_socket(display):
    match = _DISPLAY.fullmatch(display)
    if not match:
        return None
    return Path("/tmp/.X11-unix") / ("X" + match[1])


def _capture_jpeg(display):
    target = _display_socket(display)
    try:
        if target is None or not stat.S_ISSOCK(target.lstat().st_mode):
            return None
        # No shell or user-controlled arguments. Passing the explicit display
        # prevents Pillow from trying desktop screenshot helpers.
        proc = subprocess.run(
            [sys.executable, "-I", str(Path(__file__).resolve()), "--capture", display],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=_CAPTURE_TIMEOUT, check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    data = proc.stdout
    if (4 <= len(data) <= _FRAME_LIMIT and data.startswith(b"\xff\xd8")
            and data.endswith(b"\xff\xd9")):
        return data
    return None


class LiveView:
    def __init__(self, *, enabled, display=None):
        self.enabled = bool(enabled)
        if display is None:
            display = os.getenv("DISPLAY", "")
        self._display = display if _display_socket(display) is not None else ""
        self._lock = threading.Lock()
        self._jpeg = None
        self._expires_at = 0.0

    def set_enabled(self, enabled):
        with self._lock:
            self.enabled = bool(enabled)
            if not self.enabled:
                self._jpeg = None
                self._expires_at = 0.0

    def frame(self):
        if not self.enabled or not self._display:
            return None
        # One worker in flight across all viewers. Don't let a stuck capture
        # or a pile of requests block the private dashboard's other routes.
        if not self._lock.acquire(blocking=False):
            return None
        try:
            if not self.enabled:  # The widget may have been removed while we acquired the lock.
                return None
            if time.monotonic() >= self._expires_at:
                self._jpeg = _capture_jpeg(self._display)
                self._expires_at = time.monotonic() + _CACHE_SECONDS
            return self._jpeg
        finally:
            self._lock.release()


def _worker(display):
    if _display_socket(display) is None:
        return 1
    from PIL import ImageGrab

    with ImageGrab.grab(xdisplay=display) as frame:
        frame.thumbnail((960, 540))
        with frame.convert("RGB") as rgb:
            rgb.save(sys.stdout.buffer, format="JPEG", quality=67)
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "--capture":
        sys.exit(2)
    sys.exit(_worker(sys.argv[2]))
