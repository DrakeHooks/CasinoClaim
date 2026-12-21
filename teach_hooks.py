"""Passive observation boundaries reused by the existing browser lifecycles."""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import lru_cache
from time import monotonic, time_ns
from uuid import uuid4

from teach_capture import _capture_store, capture_enabled, note_gap, observe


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
    popup_remaining: int = 6
    popup_at: float = float("-inf")
    popup_busy: bool = False
    dialog_observations: int = 0
    visual_popups: int = 0
    priority_dialog: bool = False
    search_checked: bool = False
    visual_other: int = 0
    visual_finish: bool = False
    legacy_outcome: str | None = None
    reports_conflict: bool = False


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
    active = _Pass(site, browser, f"{time_ns()}-{uuid4().hex}", shared)
    token = _active.set(active)
    try:
        with _dedicated_observation(active):
            yield
    finally:
        try:
            if not active.final:
                teach_boundary(site, browser, final=True)
            if not active.seen:
                note_gap(site, active.id)
            store = _capture_store(site)
            if store is not None and active.search_checked:
                store.finish_close_search_run(site,active.id)
        except Exception:
            pass
        finally:
            _active.reset(token)


def seen_capture(site, browser):
    """Note a successful explicit adapter capture inside a generic run."""
    active = _active.get()
    if active and active.site == site and active.browser is browser:
        active.seen = True


def teach_boundary(site, browser, *, final=False, allow_popup_close=False, scan_promo=True):
    """Sample one existing browser, optionally at a safe popup checkpoint."""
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
        if scan_promo:
            apply_popup_boundary(site, browser, allow_close=(allow_popup_close and not final))
        stage = "finish" if final else "sample"
        outcome = active.legacy_outcome if final and not active.reports_conflict else None
        seen = bool(observe(browser, site, stage, legacy_outcome=outcome, run=active.id))
        active.seen |= seen
        return seen
    except Exception:
        return False


def shared_browser_boundary(driver, command):
    """Sample only normal navigation and element actions already in flight."""
    if command not in ("get", "clickElement"):
        return
    active = _active.get()
    if active and active.shared and not active.popup_busy and active.site not in _DETAILED:
        teach_boundary(active.site, driver, scan_promo=False)


def dedicated_driver_boundary(site, driver):
    """Read the current dedicated browser only if it belongs to this run."""
    active = _active.get()
    try:
        if active and not active.shared and active.site == site and getattr(active.browser, "driver", None) is driver:
            teach_boundary(site, active.browser, allow_popup_close=True)
    except Exception:
        pass


def visual_budget(site, browser, stage):
    """Bound image work within an existing run; no browser is started for it."""
    active = _active.get()
    if active is None or active.site != site or active.browser is not browser:
        return False
    if stage == "finish":
        if active.visual_finish:
            return False
        active.visual_finish = True
    elif stage == "popup":
        if active.visual_popups >= (3 if active.priority_dialog else 2):
            return False
        active.visual_popups += 1
    else:
        if active.visual_other >= 2:
            return False
        active.visual_other += 1
    return True


def capture_dialog_now(site, browser, *, priority=False):
    """Capture before an existing adapter would dismiss a visible dialog."""
    active = _active.get()
    limit = 4 if priority else 3
    if active is None or active.site != site or active.browser is not browser or active.dialog_observations >= limit:
        return False
    active.priority_dialog = priority
    try:
        if observe(browser, site, "popup", run=active.id, dialog_only=True):
            active.dialog_observations += 1
            return True
        return False
    finally:
        active.priority_dialog = False


def apply_popup_boundary(site, browser, *, allow_close=True, priority=False):
    """Use only a new live scan and a pre-existing exact owner decision."""
    active = _active.get()
    if active is None or active.site != site or active.browser is not browser or active.popup_busy:
        return
    try:
        now = monotonic()
        if not priority and (active.popup_remaining <= 0 or now - active.popup_at < 1.5):
            return
        store = _capture_store(site)
        if store is None:
            return
        active.popup_remaining -= 1
        active.popup_at = now
        active.popup_busy = True
        # Capture any recognizable dialog at the observation checkpoint, before
        # a legacy or taught Close can remove it. This is not close evidence.
        if allow_close:
            capture_dialog_now(site, browser, priority=priority)
        from teach_popup_runner import inspect_popup
        extra = {}
        pending = getattr(store,"has_close_search",None)
        if callable(pending) and pending(site,active.id) is True:
            active.search_checked = True
            from teach_capture import read_dialog
            extra["search_observation"] = read_dialog(browser,site)
        permitted = getattr(store,"teach_actions_allowed",None)
        live_close = allow_close and (not callable(permitted) or permitted(site) is not False)
        result = inspect_popup(browser, site, active.id, store, allow_close=live_close, **extra)
        if result and result != "none":
            active.seen = True
    except Exception:
        # A Teach failure is not a retry or a different legacy action.
        return
    finally:
        active.popup_busy = False


def priority_popup_checkpoint(site, browser):
    """One explicit pre-dismiss checkpoint in an existing adapter flow."""
    apply_popup_boundary(site,browser,priority=True)


def shared_popup_checkpoint(driver, command, *, completed=False):
    active = _active.get()
    if not active or not active.shared or active.browser is not driver:
        return
    if (completed and command == "get") or (not completed and command in ("findElement","findElements")):
        apply_popup_boundary(active.site, driver)


@contextmanager
def _dedicated_observation(active):
    # SeleniumBase may reconnect to a different WebDriver. In that case the
    # explicit adapter checkpoints still work; never replace a new transport.
    driver = original = wrapper = None
    if not active.shared:
        try:
            driver = getattr(active.browser, "driver", None)
            original = getattr(driver, "execute", None)
            if callable(original):
                def wrapped(command, params=None):
                    if command in ("findElement","findElements"):
                        apply_popup_boundary(active.site, active.browser)
                    result = original(command, params)
                    if command == "get":
                        apply_popup_boundary(active.site, active.browser)
                    return result
                driver.execute = wrapped
                wrapper = wrapped
        except Exception:
            wrapper = None
    try:
        yield
    finally:
        try:
            if wrapper is not None and driver.execute is wrapper:
                driver.execute = original
        except Exception:
            pass


def current_adapter_run(site, browser):
    """Only the ordinary, bound adapter lifecycle can dispatch a fallback."""
    active = _active.get()
    return active.id if active and active.site==site and active.browser is browser and not active.final else None


def teach_run_id(site, browser):
    """Keep detailed adapter captures and the generic finish in the same run."""
    active = _active.get()
    if active and active.site == site and active.browser is browser:
        return active.id
    return uuid4().hex


@lru_cache(maxsize=1)
def _outcome_parser():
    from dashboard.catalog import CATALOG
    from dashboard.claim_outcomes import ClaimOutcomeParser, LEGACY_SITE_LABELS
    return ClaimOutcomeParser({**LEGACY_SITE_LABELS,**{row["id"]:row["name"] for row in CATALOG}})


def remember_legacy_outcome(content, channel_site=None):
    """Keep only an exact same-site typed caption; never retain Discord text."""
    active = _active.get()
    if not active or active.reports_conflict or (channel_site is not None and channel_site != active.site):
        return
    try:
        outcome = _outcome_parser().parse(content)
        if outcome and outcome[0]==active.site:
            if active.legacy_outcome is None:
                active.legacy_outcome = outcome[1]
            elif active.legacy_outcome != outcome[1]:
                active.reports_conflict = True
    except Exception:
        pass
