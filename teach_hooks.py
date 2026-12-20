"""Passive observation boundaries reused by the existing browser lifecycles."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from time import monotonic
from uuid import uuid4

from teach_capture import capture_enabled, note_gap, observe


@dataclass
class _Pass:
    site: str
    browser: object
    id: str
    shared: bool
    remaining: int = 4
    seen: bool = False
    checkpoint_at: float = float("-inf")
    final: bool = False


_active = ContextVar("teach_browser_pass", default=None)
# Existing detailed hooks use their own before/after correlation. Shared
# generic sampling can still supply a final capture when they do not run.
_DETAILED = {"reelzappy","sportzino","zula","dara"}


@contextmanager
def passive_teach_run(site, browser, *, shared=False):
    try:
        enabled = browser is not None and capture_enabled(site)
    except Exception:
        enabled = False
    if not enabled:
        yield
        return
    active = _Pass(site, browser, uuid4().hex, shared)
    token = _active.set(active)
    try:
        yield
    finally:
        try:
            if not active.final:
                teach_boundary(site, browser, final=True)
            if not active.seen:
                note_gap(site, active.id)
        except Exception:
            pass
        finally:
            _active.reset(token)


def seen_capture(site, browser):
    """Note a successful explicit adapter capture inside a generic run."""
    active = _active.get()
    if active and active.site == site and active.browser is browser:
        active.seen = True


def teach_boundary(site, browser, *, final=False):
    """Observe the existing UI without driving it. At most five probes per run."""
    active = _active.get()
    if active is None or active.site != site or active.browser is not browser:
        return False
    if active.final:
        return False
    try:
        now = monotonic()
        if final:
            active.final = True
        elif active.remaining <= 0 or now - active.checkpoint_at < 1.5:
            return False
        else:
            active.remaining -= 1
            active.checkpoint_at = now
        seen = bool(observe(browser, site, "sample", run=active.id))
        active.seen |= seen
        return seen
    except Exception:
        return False


def shared_browser_boundary(driver, command):
    """Sample only normal navigation and element actions already in flight."""
    if command not in ("get", "clickElement"):
        return
    active = _active.get()
    if active and active.shared and active.site not in _DETAILED:
        teach_boundary(active.site, driver)


def dedicated_driver_boundary(site, driver):
    """Read the current dedicated browser only if it belongs to this run."""
    active = _active.get()
    try:
        if active and not active.shared and active.site == site and getattr(active.browser, "driver", None) is driver:
            teach_boundary(site, active.browser)
    except Exception:
        pass
