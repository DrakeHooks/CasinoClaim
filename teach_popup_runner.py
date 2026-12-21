"""Replay only one explicitly approved, freshly identified popup Close.

The only effect here is a native click on the exact element returned by the
trusted scanner, after double inspection, a durable receipt reservation, and
a final inspection. This module cannot act on Teach snapshot IDs, URLs or
locators supplied by the dashboard, or perform any other browser action.
"""

from dataclasses import dataclass
from time import sleep

import teach_popup


_SAMPLE_FIELDS = ("url", "title", "close_label", "kind")
_CLOSE_DECISIONS = frozenset(("close_once", "close_always"))


@dataclass(frozen=True)
class _Candidate:
    sample: dict
    key: str
    native_id: str
    target: object
    panel: object
    panel_id: str
    document_key: str

    def matches(self, other):
        return (
            isinstance(other, _Candidate)
            and self.key == other.key
            and self.native_id == other.native_id
            and self.panel_id == other.panel_id
            and self.document_key == other.document_key
            and self.sample == other.sample
        )


def _identifier(value, limit=256):
    return isinstance(value, str) and 0 < len(value) <= limit and value.isprintable()


def _scan(browser, site):
    raw = teach_popup.scan_popup(browser, site)
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ValueError("Invalid popup scanner result.")
    sample = {key: raw.get(key) for key in _SAMPLE_FIELDS}
    if any(not isinstance(value, str) or not value for value in sample.values()):
        raise ValueError("Invalid popup scanner evidence.")
    target = raw.get("target")
    panel, doc_key = raw.get("panel"), raw.get("document_key")
    native_id, panel_id = getattr(target, "id", None), getattr(panel, "id", None)
    if (not all(_identifier(value) for value in (native_id, panel_id, doc_key))
            or native_id == panel_id or not callable(getattr(target, "click", None))):
        raise ValueError("Missing a native bound Close target.")
    key = teach_popup.popup_key(sample)
    if not _identifier(key, limit=512):
        raise ValueError("Invalid popup fingerprint.")
    return _Candidate(sample, key, native_id, target, panel, panel_id, doc_key)


def _notify(store, method, *args):
    try:
        func = getattr(store, method, None)
        if callable(func):
            func(*args)
    except Exception:
        # Optional review/reporting cannot affect the legacy adapter, or undo
        # a durable action reservation.
        pass


def _finish(store, site, decision_id, token, result, *, search=False):
    try:
        fn = store.finish_close_search if search else store.finish_popup_action
        return fn(site, decision_id, token, result) is not False
    except Exception:
        return False


def _prove_closed(browser, site, candidate):
    """Only explicit same-panel disappearance proof may confirm a close."""
    try:
        # The scanner validates the original panel, approved pathname and
        # document again in one read. A failed or empty generic scan isn't proof.
        previous = {**candidate.sample, "panel": candidate.panel, "document_key": candidate.document_key}
        # Allow a short close animation without ever retrying the press.
        for delay in (0, 0.12, 0.27):
            if delay:
                sleep(delay)
            if teach_popup.popup_closed(browser, site, previous) is True:
                return True
        return False
    except Exception:
        return False


def inspect_popup(browser, site, run, store, *, allow_close=True, search_observation=None):
    """Inspect an already-open approved adapter window, with optional exact replay.

    Returns `none`, `candidate`, `keep`, `review`, `stale`, `held`,
    `not_sent`, `closed`, or `unverified`. The read-only/reporting paths
    cannot reserve an action. A stale/error path never attempts a fallback
    close, and no outcome is posted to a third party.
    """
    if browser is None or not _identifier(site) or not _identifier(run):
        return "none"
    try:
        first = _scan(browser, site)
    except Exception:
        return "none"
    if first is None:
        if search_observation:
            _notify(store,"match_close_search",site,search_observation,None,run)
        return "none"

    _notify(store, "note_popup", site, dict(first.sample), run)
    try:
        rule = store.get_popup_rule(site, first.key)
    except Exception:
        return "held"
    search = False
    if search_observation:
        try:
            matched = store.match_close_search(site,search_observation,first.sample,run,superseded=rule is not None)
            if rule is None and matched:
                rule = {**matched,"decision":"close_once"}
                search = True
        except Exception:
            pass
    if rule is None:
        return "candidate"
    if not isinstance(rule, dict):
        return "review"
    status = rule.get("status", "active")
    if status != "active":
        return "held" if status in ("held", "reserved") else "review"
    decision = rule.get("decision")
    if decision == "keep":
        return "keep"
    if not isinstance(decision, str) or decision not in _CLOSE_DECISIONS or allow_close is not True:
        return "review"
    decision_id = rule.get("id")
    if not _identifier(decision_id):
        return "held"

    try:
        second = _scan(browser, site)
    except Exception:
        second = None
    if not first.matches(second):
        _notify(store, "note_popup_outcome", site, dict(first.sample), "stale")
        return "stale"
    try:
        fn = store.reserve_close_search if search else store.reserve_popup_action
        token = fn(site, first.key, decision_id, run)
    except Exception:
        return "held"
    if not _identifier(token):
        return "held"

    try:
        final = _scan(browser, site)
    except Exception:
        final = None
    if not first.matches(final):
        finished = _finish(store, site, decision_id, token, "not_sent", search=search)
        _notify(store, "note_popup_outcome", site, dict(first.sample), "stale")
        return "not_sent" if finished else "held"

    try:
        may_dispatch = getattr(store,"popup_dispatch_allowed",None)
        if callable(may_dispatch) and may_dispatch(site,decision_id,token,search=search) is not True:
            return "not_sent" if _finish(store,site,decision_id,token,"not_sent",search=search) else "held"
    except Exception:
        return "not_sent" if _finish(store,site,decision_id,token,"not_sent",search=search) else "held"

    try:
        # Trusted native target from the final read. Never fall back to a
        # selector, script click, keyboard shortcut, or substitute element.
        final.target.click()
    except Exception:
        finished = _finish(store, site, decision_id, token, "unverified", search=search)
        _notify(store, "note_popup_outcome", site, dict(first.sample), "unverified")
        return "unverified" if finished else "held"

    result = "closed" if _prove_closed(browser, site, final) else "unverified"
    finished = _finish(store, site, decision_id, token, result, search=search)
    if result == "unverified":
        _notify(store, "note_popup_outcome", site, dict(first.sample), result)
    return result if finished else "held"
