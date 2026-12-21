"""Durable owner annotations and observational recurrence for Teach & Learn.

These are private notes, not browser permissions, rules, or action targets.
The matching silhouette stores only a digest of an exact sanitized surface.
"""
import hashlib
import json
import math
import re
import time
import unicodedata
from uuid import uuid4


PRESETS = frozenset(("popup_noise", "useful", "claim_control", "page_state",
                     "wrong_page", "blocked", "other"))
MAX_FLAGS = 180
MAX_SITE_FLAGS = 24
MAX_NOTE = 1000
MAX_CATEGORY = 64
_MAX_RUNS = 12
_ID = re.compile(r"[a-zA-Z0-9_-]{1,100}\Z")
_RUN_START = re.compile(r"([0-9]{19})-[a-f0-9]{32}\Z")
_PIN_DIGITS = 5
_ROLES = frozenset(("button", "link", "heading", "dialog", "status", "region", "text", "group"))
_ANCHORS = frozenset(("heading", "dialog", "region", "group"))
_PUBLIC = ("id", "site", "observation_id", "category", "note", "pin", "created_at", "updated_at",
           "match_count", "last_seen_at", "last_observation_id", "learnable")


def _known(site):
    from teach_capture import SITES
    if not isinstance(site, str) or site not in SITES:
        raise ValueError("Choose a listed Teach & Learn site.")


def _time(now):
    return int(time.time()) if now is None else now


def _public(row):
    result = {key: row.get(key) for key in _PUBLIC}
    if isinstance(result["pin"], dict):
        result["pin"] = dict(result["pin"])
    return result


def _plain(value, limit, *, multiline=False):
    if value is None:
        return ""
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError(f"Enter plain text of at most {limit} characters.")
    permitted_layout = ("\n", "\r", "\t") if multiline else ()
    if any(unicodedata.category(ch) in ("Cc", "Cf", "Cs")
           and ch not in permitted_layout for ch in value):
        raise ValueError("Remove hidden or control characters from your text.")
    if multiline:
        return value.replace("\r\n", "\n").replace("\r", "\n").strip()
    return " ".join(value.split())


def _pin(value):
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != {"x", "y"}:
        raise ValueError("Pin coordinates must be the horizontal and vertical image fractions.")
    for coordinate in value.values():
        if (type(coordinate) not in (int, float) or not 0 <= coordinate <= 1
                or not math.isfinite(coordinate)):
            raise ValueError("Place the pin inside the capture.")
    return {key: round(float(value[key]), _PIN_DIGITS) for key in ("x", "y")}


def _hash(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=True, separators=(",", ":")).encode()).hexdigest()


def _run(value):
    return _hash(["teach-note-run", value]) if isinstance(value, str) and _ID.fullmatch(value) else None


def _route(observation, site):
    from teach_capture import SITES, safe_page
    if not isinstance(observation, dict):
        return None
    url = observation.get("url")
    if not isinstance(url, str):
        return None
    if isinstance(site, str):
        return url if safe_page(site, url) == url else None
    return url if any(safe_page(candidate, url) == url for candidate in SITES) else None


def screen_key(observation, *, site=None):
    """Digest a reliable, sanitized first-party surface without sensitive content."""
    route = _route(observation, site)
    if (route is None or observation.get("blocked") is not False
            or observation.get("review_code") is not None):
        return None
    raw = observation.get("elements")
    if not isinstance(raw, list) or not 2 <= len(raw) <= 80:
        return None
    entries = []
    for element in raw:
        if not isinstance(element, dict):
            return None
        role, label, scope = (element.get(k) for k in ("role", "label", "scope"))
        if (not isinstance(role, str) or role not in _ROLES
                or not isinstance(label, str) or not 1 <= len(label) <= 140
                or (scope is not None and (not isinstance(scope, str) or len(scope) > 140))
                or element.get("visible") is not True or type(element.get("enabled")) is not bool
                or ("unsafe" in element and type(element["unsafe"]) is not bool)):
            return None
        # The stored capture already went through sanitization. Use fields that
        # persist across runs, not ephemeral DOM IDs, clocks, amounts, images,
        # adapter outcome prose, or arbitrary browser data.
        label = " ".join(label.casefold().split())
        scope = " ".join((scope or "").casefold().split())
        if not label:
            return None
        entries.append((role, label, scope, element["enabled"], element.get("unsafe", False)))
    anchors = {label for role, label, *_ in entries if role in _ANCHORS}
    if not anchors or len({label for _, label, *_ in entries}) < 2:
        return None
    # Preserve multiplicity and enabled/unsafe state. Ephemeral ordering and
    # browser IDs are not part of identity; an additional same-name duplicate is.
    return _hash(["teach-note-screen-v1", route, sorted(entries)])


def _lookup(data, site, annotation_id):
    if not isinstance(annotation_id, str) or not _ID.fullmatch(annotation_id):
        raise ValueError("Choose a saved annotation.")
    entries = data.get("annotations", {}).get(site, [])
    for i, row in enumerate(entries):
        if row["id"] == annotation_id:
            return entries, i, row
    raise ValueError("This annotation is no longer available.")


def _source(site, observation):
    ident = observation.get("id") if isinstance(observation, dict) else None
    if (not isinstance(ident, str) or not _ID.fullmatch(ident)
            or _route(observation, site) is None or type(observation.get("blocked")) is not bool):
        raise ValueError("Select a saved, first-party capture for this annotation.")
    return ident


def save(data, site, observation, *, category, note, pin=None, annotation_id=None, now=None):
    """Save one owner flag. The caller must verify the original image for pins."""
    _known(site)
    category = _plain(category, MAX_CATEGORY)
    note = _plain(note, MAX_NOTE, multiline=True)
    pin = _pin(pin)
    if not category and not any(unicodedata.category(ch)[0] in "LNS" for ch in note):
        raise ValueError("Choose a category or write a meaningful note.")
    instant_ns = time.time_ns() if now is None else now * 1_000_000_000
    now = instant_ns // 1_000_000_000
    if annotation_id is not None:
        entries, index, existing = _lookup(data, site, annotation_id)
        if observation is not None:
            ident = _source(site, observation)
            if ident != existing["observation_id"]:
                raise ValueError("Edit this annotation on its original capture.")
        elif pin is not None and pin != existing.get("pin"):
            raise ValueError("Select the original capture to move its pin.")
        row = {**existing, "category": category, "note": note, "pin": pin, "updated_at": now}
        entries[index] = row
        return _public(row)

    ident = _source(site, observation)
    annotations = data.setdefault("annotations", {})
    entries = annotations.get(site, [])
    if len(entries) >= MAX_SITE_FLAGS or sum(map(len, annotations.values())) >= MAX_FLAGS:
        raise ValueError("Annotation storage is full. Remove an old annotation before adding one.")
    pattern = screen_key(observation, site=site)
    source_at = observation.get("observed_at")
    row = {
        "id": uuid4().hex, "site": site, "observation_id": ident, "category": category,
        "note": note, "pin": pin, "created_at": now, "updated_at": now, "match_count": 0,
        "last_seen_at": None, "last_observation_id": None, "learnable": pattern is not None,
        "_signature": pattern, "_source_run": _run(observation.get("run")),
        "_source_at": source_at if type(source_at) is int else now,
        "_created_ns": instant_ns, "_recent_runs": [],
    }
    annotations.setdefault(site, []).append(row)
    return _public(row)


def delete(data, site, annotation_id):
    _known(site)
    entries, index, _ = _lookup(data, site, annotation_id)
    del entries[index]
    if not entries:
        del data["annotations"][site]


def learn(data, site, observation, *, now=None):
    """Match notes to a later run; repeated captures in a run count only once."""
    _known(site)
    if not isinstance(observation, dict):
        return []
    run_id = observation.get("run")
    ident, run = observation.get("id"), _run(run_id)
    seen_at = observation.get("observed_at")
    if not isinstance(ident, str) or not _ID.fullmatch(ident) or not run:
        return []
    run_start = _RUN_START.fullmatch(run_id)
    started_ns = int(run_start[1]) if run_start else None
    if type(seen_at) is not int:
        seen_at = _time(now)
    entries = data.get("annotations", {}).get(site, ())
    if not entries:
        return []
    key = screen_key(observation, site=site)
    if not key:
        return []
    matches = []
    for row in entries:
        if (row["_signature"] != key or row["_source_run"] == run or row["observation_id"] == ident
                or seen_at < row["_source_at"]
                or (not row["_source_run"] and seen_at == row["_source_at"])):
            continue
        # A previously queued capture predating the owner's annotation is not
        # a new learning event, even if processed in the data store afterward.
        if (seen_at < row["created_at"]
                or (started_ns is not None and started_ns <= row.get("_created_ns", 0))):
            continue
        if run not in row["_recent_runs"]:
            row["_recent_runs"] = (row["_recent_runs"] + [run])[-_MAX_RUNS:]
            row["match_count"] = min(row["match_count"] + 1, 99999)
            if row["last_seen_at"] is None or seen_at >= row["last_seen_at"]:
                row["last_seen_at"] = seen_at
                row["last_observation_id"] = ident
        matches.append(_public(row))
    return matches


def snapshot(data):
    """Expose only owner-authored text, pin metadata, and aggregate recurrence."""
    return {site: [_public(row) for row in reversed(entries)]
            for site, entries in data.get("annotations", {}).items()}
