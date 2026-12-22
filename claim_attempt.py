"""Opt-in, adapter-neutral attempt coordinator; never wired to Teach Mode or a live site.

Only trusted application code may construct ClaimSnapshot or supply callbacks.
The adapter owns explicit operator authorization, account binding, site rules,
an approved route, and a durable reward key obtained from the site. The
claim callback must recheck the bound candidate and document immediately before
performing one ordinary free reward button press, and must never retry it.
This module cannot turn saved Teach Mode observations or their IDs into clicks.
"""

from dataclasses import dataclass
import hashlib
import json
import re
import sqlite3
from time import monotonic
from urllib.parse import urlsplit

from claim_engine import _matches, _observation, _page, evaluate, validate_profile


# Live opt-in is intentionally narrower than teaching/replay: a generic
# Continue/Confirm/Proceed cannot be promoted to a free reward action.
_FREE_BUTTON = re.compile(
    r"^(?:collect|claim)(?: (?:my|your|the))?(?: (?:free|daily))*"
    r"(?: (?:bonus|reward))?(?: now)?$"
)
_REWARD_SCOPE = re.compile(r"\b(?:daily|bonus|reward)\b")


@dataclass(frozen=True)
class ClaimSnapshot:
    """Fresh observation from a trusted adapter, not a stored replay example.

    document_key and IDs must bind to actual nodes in one live document. The
    adapter must generate them independently of untrusted page text. The
    adapter must isolate each profile to one signed-in account and provide a
    new snapshot of the current reward window on each read, never cached.
    """

    observation: dict
    window_key: str
    document_key: str


def _result(state, reason):
    return {"state": state, "reason": reason}


def _route(url):
    route = _page(url)
    if url != route or urlsplit(url).query or urlsplit(url).fragment:
        raise ValueError("Live coordination requires a canonical exact HTTPS route.")
    return route


def _configuration(profile, trusted_url):
    route = _route(trusted_url)
    if not isinstance(profile, dict) or _route(profile.get("url")) != route:
        raise ValueError("Profile and trusted route must match exactly.")
    taught = validate_profile(profile)
    if any(
        rule["role"] != "button" or not _FREE_BUTTON.fullmatch(rule["label"])
        or not _REWARD_SCOPE.search(rule["scope"])
        for rule in taught["rules"]["claim"]
    ):
        raise ValueError("Live opt-in needs an explicit free reward button and reward scope.")
    receipts = taught["rules"].get("success", [])
    if not receipts or any(
        rule["role"] not in ("status", "alert") or not rule.get("scope")
        for rule in receipts
    ):
        raise ValueError("An exact, scoped receipt must be taught before live opt-in.")
    signature = hashlib.sha256(
        json.dumps(taught, sort_keys=True, separators=(",", ":")).encode("ascii"),
    ).hexdigest()
    return taught, signature


def _fresh(read, route, window):
    snapshot = read()
    if not isinstance(snapshot, ClaimSnapshot) or snapshot.window_key != window:
        raise ValueError("No fresh observation for the verified reward window.")
    if (
        not isinstance(snapshot.document_key, str) or not snapshot.document_key
        or len(snapshot.document_key) > 128 or not snapshot.document_key.isprintable()
    ):
        raise ValueError("A live document binding is required.")
    if _route(snapshot.observation.get("url")) != route:
        raise ValueError("The live observation left the trusted route.")
    _, items, blocked = _observation(snapshot.observation)
    if blocked:
        raise ValueError("An access or verification block is visible.")
    return snapshot, items


def _ready_action(taught, snapshot, items):
    result = evaluate(taught, snapshot.observation)
    if result["state"] != "ready":
        return None
    choice = next((element for element in items if element["id"] == result["claim_id"]), None)
    if not choice or not choice["scope_id"]:
        return None
    parents = [
        element for element in items if element["id"] == choice["scope_id"]
        and element["label"] == choice["scope"] and not element["unsafe"]
        and any(_matches(element, rule) for rule in taught["rules"]["reward"])
    ]
    if len(parents) != 1:
        return None
    # Never treat a previously displayed receipt as the result of a new click,
    # even if a stale enabled control is visible beside it.
    if any(
        _matches(element, rule) for element in items
        for rule in taught["rules"]["success"]
    ):
        return None
    return choice, parents[0]


def _binding(snapshot, action):
    button, parent = action
    return (
        snapshot.document_key, button["id"], button["role"], button["label"],
        button["scope"], button["scope_id"], parent["role"], parent["label"],
    )


def _witness(taught, signature, action):
    # Exclude original browser IDs, unrelated text, wallet amounts, and account
    # information. Only the two operator-taught semantic controls are required
    # to reconstruct the previously ready, receipt-free observation.
    button, parent = action
    elements = []
    for alias, entry in (("reward", parent), ("claim", button)):
        elements.append({
            "id": alias, "role": entry["role"], "label": entry["label"],
            "scope": entry["scope"], "visible": True, "enabled": entry["enabled"],
            **({"scope_id": "reward"} if alias == "claim" else {}),
        })
    return json.dumps({
        "version": 1, "profile_signature": signature,
        "previous": {"url": taught["url"], "elements": elements, "blocked": False},
    }, separators=(",", ":"))


class ClaimCoordinator:
    """Coordinate at most one adapter-controlled press per verified window.

    This API intentionally performs no browser work itself. A reserved record
    left by a dead process remains pending. Read-only recovery of a reserved
    record requires caller verification that the dispatching process is gone.
    """

    def __init__(self, ledger):
        self.ledger = ledger

    def attempt(self, *, enabled, profile_id, window_key, trusted_url,
                profile, read, click_once):
        """Validate two fresh bound reads, durably reserve, recheck, and press once.

        A trusted `click_once(snapshot, claimed_element_id)` return value is
        ignored. Even a reported successful press requires a subsequent exact
        receipt. Exceptions from the adapter never cause another press.
        """
        if enabled is not True:
            return _result("disabled", "Live coordination was not explicitly enabled.")
        try:
            taught, signature = _configuration(profile, trusted_url)
            # Validate caller-provided durable keys before even reading the UI.
            self.ledger._key(profile_id)
            self.ledger._key(window_key)
            if self.ledger.pending(profile_id) or self.ledger.backoff_remaining(profile_id):
                return _result("held", "An unresolved attempt or cooldown is present.")
            start = monotonic()
            first, items = _fresh(read, taught["url"], window_key)
            first_action = _ready_action(taught, first, items)
            if not first_action:
                return _result("not_ready", "No unique, safe, bound reward button.")
            first_binding = _binding(first, first_action)
            second, items = _fresh(read, taught["url"], window_key)
            second_action = _ready_action(taught, second, items)
            if not second_action or _binding(second, second_action) != first_binding:
                return _result("not_ready", "The bound reward changed between reads.")
            if monotonic() - start > 5:
                return _result("not_ready", "Readiness observations expired.")
            token = self.ledger.reserve(
                profile_id, window_key, witness=_witness(taught, signature, second_action),
            )
            if token is None:
                return _result("held", "The reward window is already handled or held.")
        except Exception:
            return _result("not_ready", "Could not validate or reserve the claim attempt.")

        # A third capture happens after the durable write, so a delayed
        # transaction cannot send an action against an earlier UI state.
        try:
            if monotonic() - start > 5:
                raise ValueError("Readiness expired while reserving.")
            fresh, items = _fresh(read, taught["url"], window_key)
            action = _ready_action(taught, fresh, items)
            if not action or _binding(fresh, action) != first_binding or monotonic() - start > 5:
                raise ValueError("Bound target changed after reserving.")
        except Exception:
            # The adapter click callback has never been called on this branch.
            return self._mark_no_dispatch(profile_id, token)

        try:
            click_once(fresh, action[0]["id"])
        except Exception:
            if not self._note_uncertain(profile_id, token):
                return _result("held", "Dispatch is unclear and the reservation remains held.")
            return _result("uncertain", "Dispatch is unclear; no retry. Reconcile read-only.")
        if not self._note_uncertain(profile_id, token):
            return _result("held", "An attempt was sent and the reservation remains held.")
        return self.reconcile(
            profile_id=profile_id, window_key=window_key, trusted_url=trusted_url,
            profile=profile, read=read,
        )

    def _mark_no_dispatch(self, profile_id, token):
        try:
            if self.ledger.finish(profile_id, token, "verified_not_sent"):
                return _result("not_ready", "The final live check failed before dispatch.")
        except (sqlite3.Error, OSError):
            pass
        return _result("held", "Dispatch did not run, but the reservation could not be cleared.")

    def _note_uncertain(self, profile_id, token):
        try:
            return self.ledger.finish(profile_id, token, "uncertain")
        except (sqlite3.Error, OSError):
            return False

    def reconcile(self, *, profile_id, window_key, trusted_url, profile, read,
                  recover_reserved=False):
        """Observe a new exact receipt once. Never click, dismiss, or release on silence."""
        try:
            taught, signature = _configuration(profile, trusted_url)
            pending = self.ledger.pending(profile_id)
            if not pending:
                return _result("no_attempt", "No attempt is pending.")
            if pending["window_key"] != window_key:
                return _result("held", "Read-only proof must belong to the reserved reward window.")
            if pending["outcome"] == "reserved" and recover_reserved is not True:
                return _result("held", "A reserved attempt requires verified worker recovery.")
            witness = json.loads(pending["witness"])
            if witness.get("version") != 1 or witness.get("profile_signature") != signature:
                return _result("held", "Read-only proof must use the original trained profile.")
            start = monotonic()
            current, _ = _fresh(read, taught["url"], window_key)
            if monotonic() - start > 5:
                return _result("uncertain", "Receipt observation expired; no retry.")
            decision = evaluate(taught, current.observation, witness["previous"])
            if decision["state"] == "claimed" and self.ledger.finish(
                profile_id, pending["token"], "verified_claimed",
            ):
                return _result("claimed", "A new, exact taught receipt confirmed the attempt.")
        except Exception:
            return _result("held", "Read-only proof is missing or could not be recorded.")
        return _result("uncertain", "No fresh exact receipt; the reward remains held.")
