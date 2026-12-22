"""Pure transitions for explicitly authorized, exact-match popup decisions."""
import re
import time
from uuid import uuid4

from teach_capture import safe_page
from teach_popup import popup_key

DECISIONS = frozenset(("close_once", "close_always", "keep", "review"))
CLOSE = frozenset(("close_once", "close_always"))
RESULTS = frozenset(("closed", "unverified", "not_sent", "stale"))
MAX_POPUP_RULES = 150
_RUN_ID = re.compile(r"([0-9]{19})-[a-f0-9]{32}\Z")
_FIELDS = ("url", "title", "close_label", "kind")


def summary(site, sample):
    """Never retain a WebElement, selector, raw DOM, or arbitrary page route."""
    if not isinstance(sample, dict):
        raise ValueError("This review does not include a verified popup.")
    try:
        clean = {key: sample[key] for key in _FIELDS}
    except KeyError as exc:
        raise ValueError("This review does not include a verified popup.") from exc
    if safe_page(site, clean["url"]) != clean["url"]:
        raise ValueError("This popup is not on a supported first-party route.")
    return clean, popup_key(clean)


def rule_bucket(data, site):
    return data.setdefault("popup_rules", {}).setdefault(site, {})


def rules_list(data):
    internal = {"key", "token", "run", "issued_at_ns", "last_flag_run"}
    return sorted(
        ({k: v for k, v in rule.items() if k not in internal}
         for bucket in data.get("popup_rules", {}).values() for rule in bucket.values()),
        key=lambda r: (r["status"] not in {"active", "reserved", "held"}, -r["updated_at"]),
    )


def decide(data, site, popup, choice, *, now_ns=None):
    if not isinstance(choice, str) or choice not in DECISIONS:
        raise ValueError("Choose a supported popup decision.")
    popup, key = summary(site, popup)
    now_ns = time.time_ns() if now_ns is None else now_ns
    bucket = rule_bucket(data, site)
    previous = bucket.get(key)
    if previous and previous["status"] == "reserved":
        raise ValueError("A close is in flight. Review its outcome before changing this decision.")
    if not previous and sum(len(b) for b in data["popup_rules"].values()) >= MAX_POPUP_RULES:
        inactive = [
            (r["updated_at"], origin, k) for origin, b in data["popup_rules"].items()
            for k, r in b.items() if r["status"] in {"closed", "revoked"}
        ]
        if not inactive:
            raise ValueError("Popup decisions are full. Revoke a rule before saving another.")
        _, origin, old = min(inactive)
        del data["popup_rules"][origin][old]
    row = {
        "id": uuid4().hex, "site": site, "popup": popup, "key": key,
        "decision": choice, "status": "active", "issued_at_ns": now_ns,
        "updated_at": now_ns // 1_000_000_000, "last_result": None,
    }
    bucket[key] = row
    return row


def revoke(data, site, decision_id):
    row = find(data, site, decision_id)
    if not row:
        raise ValueError("This popup decision is no longer available.")
    if row["status"] == "reserved":
        # A reserved attempt may be between its final guard and native click.
        # Do not promise that revoking cancels a press that's already in flight.
        raise ValueError("A close is already in flight; wait for its result before revoking.")
    row.update(status="revoked", updated_at=int(time.time()))


def find(data, site, decision_id):
    return next((r for r in data.get("popup_rules", {}).get(site, {}).values()
                 if r["id"] == decision_id), None)


def reserve(data, site, key, decision_id, run):
    match = _RUN_ID.fullmatch(run) if isinstance(run, str) else None
    row = data.get("popup_rules", {}).get(site, {}).get(key)
    if (not match or not row or row["status"] != "active" or row["decision"] not in CLOSE
            or row["id"] != decision_id or row.get("run") == run
            or int(match[1]) <= row["issued_at_ns"]):
        return None
    token = uuid4().hex
    row.update(status="reserved", token=token, run=run, updated_at=int(time.time()))
    return token


def finish(data, site, decision_id, token, result):
    if not isinstance(result, str) or result not in RESULTS:
        return False
    row = find(data, site, decision_id)
    if not row or row["status"] != "reserved" or row.get("token") != token:
        return False
    row.pop("token", None)
    if result == "closed":
        status = "closed" if row["decision"] == "close_once" else "active"
    else:
        # Stale state and uncertain clicks require fresh review. Never retry an
        # attempt merely because the site/browser was restarted.
        status = "held"
    row.update(status=status, last_result=result, updated_at=int(time.time()))
    return True


def recover_interrupted(data):
    """A process restart cannot prove whether a reserved click was delivered."""
    for bucket in data.get("popup_rules", {}).values():
        for row in bucket.values():
            if row.get("status") == "reserved":
                row.pop("token", None)
                row.update(status="held", last_result="unverified")
