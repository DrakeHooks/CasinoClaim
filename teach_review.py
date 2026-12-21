"""Build deduplicated, read-only review notices from engine evidence."""
import hashlib
import json
import re
from uuid import uuid4


REASONS = {
    "paid_or_play": "A paid, wagering, or gameplay surface was detected. It cannot train an action.",
    "protected": "A verification, access, or protected screen was detected. No elements were recorded.",
    "untrained": "This site or page has not been trained. Check the capture and teach its free reward.",
    "wrong_page": "The origin or page path changed from the trained route.",
    "ambiguous": "The engine could not identify one safe action. Review the capture.",
    "action_candidate": "The engine recognized a candidate. Check that it is the intended free reward or harmless close control.",
    "result_difference": "The trained engine and existing adapter reported different results.",
    "repair": "A proposed profile change passed replay. Review it before applying it to shadow recognition.",
    "popup_candidate": "A uniquely closeable promotional popup was observed. Choose what Teach Mode should do next time.",
    "popup_action": "A taught close could not be confirmed or the popup changed. Review it before permitting another attempt.",
    "live_fallback": "The taught Collect fallback stopped or has no confirmed receipt. Review before acting.",
    "close_search": "The one-time search did not confirm a safe Close. Review the saved evidence.",
    "observed_popup": "A visible popup was captured. Add a label or note to teach what it is.",
    "owner_flag": "You flagged this capture. Your label and match history are in Learn.",
    "no_capture": "The existing check did not reach an observable first-party reward page.",
}
PRIORITY = {"live_fallback": 2, "close_search": 2, "owner_flag": 4, "observed_popup": 5, "paid_or_play": 0, "protected": 1, "wrong_page": 2, "result_difference": 3, "repair": 4,
            "popup_action": 2, "popup_candidate": 4, "ambiguous": 5, "action_candidate": 6, "untrained": 7, "no_capture": 8}
MAX_REVIEW = 180
_REWARD_CUE = re.compile(r"\b(?:daily|claim|collect|locked|next reward|receipt|bonus)\b", re.I)


def _fingerprint(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=True, sort_keys=True,
                                     separators=(",", ":")).encode()).hexdigest()


def classify(observed, evaluation, legacy_outcome):
    """Conservative queue policy. An acknowledgement never becomes a capability."""
    if observed is None:
        return "no_capture"
    if observed.get("review_code") in {"paid", "manual_play"}:
        return "paid_or_play"
    decision = evaluation.get("decision") or {}
    state = decision.get("state")
    if observed.get("blocked") or state == "blocked":
        return "protected"
    if evaluation.get("status") == "untrained":
        return "untrained"
    if state == "wrong_page":
        return "wrong_page"
    if legacy_outcome in {"claimed", "unavailable", "ready"} and state and state != legacy_outcome:
        return "result_difference"
    if state in {"ready", "needs_dismissal"}:
        return "action_candidate"
    if not state or state == "unknown":
        return "ambiguous"
    return None


def record_notice(data, site, kind, *, now, observation=None, suggestion=None, state=None,
                  popup=None, auto_clear=False, annotation_id=None):
    if kind not in REASONS:
        return
    observed = observation or {}
    decision = observed.get("decision") or {}
    action_ids = {decision.get("claim_id"), *decision.get("dismiss_ids", ())}
    targets = sorted(
        (e["role"], e["label"], e.get("scope", "")) for e in observed.get("elements", ())
        if e.get("id") in action_ids
    )
    layout = sorted({
        (e["role"], e["label"], e.get("scope", "")) for e in observed.get("elements", ())
        if not e.get("unsafe") and (_REWARD_CUE.search(e["label"]) or _REWARD_CUE.search(e.get("scope", "")))
    })[:8] if kind in {"ambiguous","untrained","wrong_page","result_difference","observed_popup"} else []
    if kind == "observed_popup":
        layout = sorted({(e["role"],e["label"],e.get("scope","")) for e in observed.get("elements",())
                         if e["role"] == "dialog" or e.get("scope")})[:12]
    # No browser IDs, raw page data, or amounts in a dedup key.
    signature = _fingerprint([site, kind, observed.get("url"), observed.get("review_code"),
                              state, observed.get("legacy_outcome"), targets, layout, popup,
                              suggestion.get("id") if suggestion else None] if not annotation_id else
                             [site, kind, annotation_id])
    queue = data.setdefault("review", {})
    if existing := queue.get(signature):
        existing["last_seen"] = now
        existing["count"] = min(99999, existing["count"] + 1)
        if observation:
            existing["observation_id"] = observation["id"]
        if kind == "close_search":
            existing.update(acknowledged=False,state=state)
    else:
        queue[signature] = {
            "id": uuid4().hex, "site": site, "kind": kind, "reason": REASONS[kind],
            "observation_id": observed.get("id"), "suggestion_id": suggestion.get("id") if suggestion else None,
            "state": state, "count": 1, "acknowledged": auto_clear,
            **({"popup": popup} if popup else {}),
            **({"annotation_id": annotation_id} if annotation_id else {}),
            "created_at": now, "last_seen": now,
        }
    if len(queue) > MAX_REVIEW:
        oldest = sorted(queue, key=lambda key: (not queue[key]["acknowledged"],
                          -PRIORITY[queue[key]["kind"]], queue[key]["last_seen"]))
        for key in oldest[:len(queue) - MAX_REVIEW]:
            del queue[key]


def snapshot_notices(data):
    review = data.get("review") or {}
    return sorted(review.values(), key=lambda item: (
        item["acknowledged"], PRIORITY[item["kind"]], -item["last_seen"],
    ))


def ack_notice(data, site, review_id):
    row = next((r for r in data.get("review", {}).values()
                if r["site"] == site and r["id"] == review_id), None)
    if row is None:
        raise ValueError("This review flag is no longer available.")
    row["acknowledged"] = True


def resolve_covered_gap(data, site):
    """A newer eligible capture resolves a previous absence, not a risk flag."""
    for row in data.get("review", {}).values():
        if row["site"] == site and row["kind"] == "no_capture":
            row["acknowledged"] = True


def resolve_shadow_repair(data, site, suggestion_id=None):
    """Clear the flag when the corresponding shadow proposal is resolved."""
    for row in data.get("review", {}).values():
        if row["site"] == site and row["kind"] == "repair" and (
            suggestion_id is None or row.get("suggestion_id") == suggestion_id
        ):
            row["acknowledged"] = True
