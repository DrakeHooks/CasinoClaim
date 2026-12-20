"""Read-only, data-only decision engine for operator-taught reward surfaces.

This module has no browser, network, or payment APIs. A ready decision is an
observation, not permission to click. Unknown evidence always fails closed.
"""
import re
import unicodedata
from urllib.parse import urlsplit

KINDS = frozenset(("reward", "claim", "dismiss", "keep", "success", "locked", "wallet"))
STATES = frozenset(("blocked", "wrong_page", "unknown", "ready", "unavailable",
                    "claimed", "needs_dismissal"))
_ACTION_ROLES = frozenset(("button", "link"))
_PAGE_BLOCK = re.compile(
    r"\b(captcha|verify (?:that )?you are human|human verification|access denied|"
    r"unusual traffic|verify your identity|security challenge|age verification|"
    r"location verification|confirm your location|checking your browser)\b", re.I
)
_DISALLOWED = re.compile(
    r"\b(buy|checkout|check out|purchase|pay|payment|deposit|gamble|bet|wager|"
    r"spin|play now|redeem|cash out|withdraw|subscribe|verify|verification|"
    r"captcha|security|2fa|mfa|password|sign in|log in|login|sign up|register)\b",
    re.I,
)
_CLOSE_ONLY = re.compile(r"^(?:close(?: (?:popup|dialog|promotion|offer|notice|message))?|dismiss(?: (?:popup|dialog|promotion|offer|notice|message))?|no thanks|not now|maybe later)[.!]?$")
_MAX_ELEMENTS = 300
_MAX_RULES = 20
_MAX_EXAMPLES = 100


def _key(value, limit=200):
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError("Expected bounded text.")
    if any(unicodedata.category(ch) in ("Cf", "Cc") and not ch.isspace() for ch in value):
        raise ValueError("Control characters are not allowed.")
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _not_allowed(text):
    # Treat punctuation as token boundaries, even when accessible text varies.
    text = re.sub(r"[^\w\s]|_", " ", text)
    return bool(_DISALLOWED.search(" ".join(text.split())))


def _page(url):
    if (not isinstance(url, str) or len(url) > 1024
            or any(ch.isspace() or unicodedata.category(ch) in ("Cf", "Cc") for ch in url)):
        raise ValueError("An HTTPS page URL is required.")
    try:
        parts = urlsplit(url)
        host, port = parts.hostname, parts.port
    except ValueError as exc:
        raise ValueError("An HTTPS page URL is required.") from exc
    if (parts.scheme != "https" or not host or parts.username is not None
            or parts.password is not None or port not in (None, 443)
            or not re.fullmatch(r"[a-z0-9]+(?:[a-z0-9.-]*[a-z0-9])?", host, re.I)
            or "." not in host or ".." in host or "\\" in url):
        raise ValueError("An HTTPS page URL on a named host is required.")
    path = parts.path or "/"
    if (not path.startswith("/") or "//" in path or "%" in path
            or any(seg in (".", "..") for seg in path.split("/"))):
        raise ValueError("Page path is not supported.")
    return f"https://{host.lower()}{path}"


def _rule(kind, data):
    if not isinstance(data, dict) or set(data) - {"role", "label", "scope"}:
        raise ValueError("Rules accept only role, label, and optional scope.")
    role = _key(data.get("role"))
    label = _key(data.get("label"))
    scope = _key(data.get("scope", ""))
    if not role or not label:
        raise ValueError("Rules need a role and a label.")
    if kind in ("claim", "dismiss"):
        if role not in _ACTION_ROLES or not scope:
            raise ValueError("Action rules need a button/link and an exact scope.")
        if _not_allowed(label) or _not_allowed(scope):
            raise ValueError("Action targets cannot involve money, play, or verification.")
    if kind == "dismiss" and not _CLOSE_ONLY.fullmatch(label):
        raise ValueError("Dismiss rules need an explicit close or decline label.")
    out = {"role": role, "label": label}
    if scope:
        out["scope"] = scope
    return out


def validate_rule(kind, data):
    """Validate one observation-derived label even for an incomplete draft."""
    if not isinstance(kind,str) or kind not in KINDS:
        raise ValueError("Unknown training rule kind.")
    return _rule(kind, data)


def validate_profile(profile):
    """Validate and canonicalize untrusted JSON into a deterministic profile."""
    if (not isinstance(profile, dict) or set(profile) - {"url", "rules"}
            or not isinstance(profile.get("rules"), dict)):
        raise ValueError("Profile must contain a URL and rules.")
    rules = profile["rules"]
    if set(rules) - KINDS or not rules.get("reward") or not rules.get("claim"):
        raise ValueError("Profile needs reward and claim rules; unknown rule kind.")
    normalized = {}
    for kind, entries in rules.items():
        if not isinstance(entries, list) or len(entries) > _MAX_RULES:
            raise ValueError("Rule lists must be bounded arrays.")
        result = []
        for item in entries:
            r = _rule(kind, item)
            if r not in result:
                result.append(r)
        normalized[kind] = result
    reward_labels = {r["label"] for r in normalized["reward"]}
    if any(r["scope"] not in reward_labels for r in normalized["claim"]):
        raise ValueError("Each claim must use a taught reward label as its scope.")
    return {"url": _page(profile.get("url")), "rules": normalized}


def _element(value):
    if not isinstance(value, dict):
        raise ValueError("Elements must be objects.")
    ident = value.get("id")
    role, label = _key(value.get("role")), _key(value.get("label"))
    scope = _key(value.get("scope", ""))
    scope_id = value.get("scope_id")
    if (not isinstance(ident, str) or not ident or len(ident) > 100 or
            (scope_id is not None and (not isinstance(scope_id, str) or len(scope_id) > 100))
            or not role or type(value.get("visible")) is not bool
            or type(value.get("enabled")) is not bool):
        raise ValueError("Invalid element identifier, role, or visibility.")
    return {
        "id": ident, "role": role, "label": label, "scope": scope,
        "scope_id": scope_id, "visible": value["visible"], "enabled": value["enabled"],
        "unsafe": value.get("unsafe") is True,
    }


def _observation(value):
    if (not isinstance(value, dict) or not isinstance(value.get("elements"), list)
            or len(value["elements"]) > _MAX_ELEMENTS
            or type(value.get("blocked", False)) is not bool):
        raise ValueError("Observation must have a bounded element array.")
    elements = [_element(e) for e in value["elements"]]
    if len({entry["id"] for entry in elements}) != len(elements):
        raise ValueError("Observation element identifiers must be unique.")
    return _page(value.get("url")), [e for e in elements if e["visible"]], value.get("blocked", False)


def _matches(element, rule):
    return (element["role"] == rule["role"] and element["label"] == rule["label"]
            and ("scope" not in rule or rule["scope"] == element["scope"]))


def _matches_any(element, rules):
    return any(_matches(element, rule) for rule in rules)


def _find(elements, rules):
    return [e for e in elements if _matches_any(e, rules)]


def _safe_action(element):
    return (element["enabled"] and not element["unsafe"]
            and not _not_allowed(element["label"]) and not _not_allowed(element["scope"]))


def _scoped(element, parent):
    return (element["scope"] == parent["label"]
            and (element["scope_id"] is None or element["scope_id"] == parent["id"]))


def _semantic_identity(element):
    return element["role"], element["label"], element["scope"]


def _decision(state, reason, *, claim_id=None, dismiss_ids=(), wallet_ids=()):
    return {"state": state, "reason": reason, "claim_id": claim_id,
            "dismiss_ids": list(dismiss_ids), "wallet_ids": list(wallet_ids)}


def evaluate(profile, observation, previous=None):
    """Return evidence for a trained surface; never initiate an action.

    `previous` is a pre-attempt observation, not proof that a click happened.
    Only a newly observed, explicitly taught receipt can report `claimed`.
    """
    # A flagged interstitial wins even when it redirected off the trained page.
    if isinstance(observation, dict) and observation.get("blocked") is True:
        return _decision("blocked", "The observation reported an access or verification block.")
    try:
        p = validate_profile(profile)
        route, items, _ = _observation(observation)
    except ValueError:
        return _decision("unknown", "Invalid or incomplete profile/page evidence.")
    if any(_PAGE_BLOCK.search(e["label"]) for e in items):
        return _decision("blocked", "An access or verification block is visible.")
    if route != p["url"]:
        return _decision("wrong_page", "The HTTPS origin or page path is not the trained page.")
    rules = p["rules"]
    hits = {kind: _find(items, rules.get(kind, [])) for kind in KINDS}
    wallet = [e["id"] for e in hits["wallet"] if not e["unsafe"]]
    keeps = hits["keep"]
    rewarded = hits["reward"]

    def result(state, reason, **kwargs):
        return _decision(state, reason, wallet_ids=wallet, **kwargs)

    # Ambiguous or unsafe dismissal never produces a click recommendation. A
    # keep annotation always overrides a dismiss annotation in that container.
    all_dismiss = hits["dismiss"]
    dismiss = [e for e in all_dismiss if _safe_action(e)
               and not any(k["id"] == e["id"] or _scoped(e, k)
                           or (k["scope"] and k["scope"] == e["scope"]) for k in keeps)
               and not any(_scoped(e, reward) for reward in rewarded)]
    if len(dismiss) == 1 and len(all_dismiss) == 1:
        return result("needs_dismissal", "A uniquely trained dismissible control is visible.",
                      dismiss_ids=[dismiss[0]["id"]])
    if all_dismiss:
        return result("unknown", "A dismissal was ambiguous, unsafe, or marked useful.")

    if previous is not None and len(hits["success"]) == 1:
        try:
            before_route, before_items, before_blocked = _observation(previous)
        except ValueError:
            before_route, before_items, before_blocked = None, [], True
        receipt = hits["success"][0]
        if (not receipt["unsafe"] and not before_blocked and before_route == route
                and evaluate(p, previous)["state"] == "ready"
                and not any(_semantic_identity(e) == _semantic_identity(receipt)
                            for e in before_items)):
            return result("claimed", "A newly visible, taught receipt followed a ready state.")

    if len(rewarded) != 1 or rewarded[0]["unsafe"]:
        return result("unknown", "No unique, trained reward container is visible.")
    reward = rewarded[0]
    locked = [e for e in hits["locked"] if e["id"] == reward["id"] or _scoped(e, reward)]
    choices = [e for e in hits["claim"] if _scoped(e, reward) and _safe_action(e)]
    if locked and choices:
        return result("unknown", "The reward looks locked but an eligible action is also visible.")
    if len(locked) == 1 and not locked[0]["unsafe"]:
        return result("unavailable", "The trained reward has explicit locked evidence.")
    if locked:
        return result("unknown", "Locked evidence is ambiguous or unsafe.")
    if len(choices) != 1:
        return result("unknown", "The trained reward lacks a unique enabled, safe action.")
    return result("ready", "One eligible action is scoped to the trained reward.",
                  claim_id=choices[0]["id"])


def _expected(value):
    if (not isinstance(value, dict) or set(value) - {"state", "claim_id", "dismiss_ids", "wallet_ids"}
            or not isinstance(value.get("state"), str) or value["state"] not in STATES):
        raise ValueError("Each replay case needs a known expected state.")
    if ("claim_id" in value and value["claim_id"] is not None
            and not isinstance(value["claim_id"], str)):
        raise ValueError("The expected action identifier must be a string or null.")
    for field in ("dismiss_ids", "wallet_ids"):
        if field in value and (not isinstance(value[field], list)
                               or not all(isinstance(v, str) for v in value[field])):
            raise ValueError("Expected identifiers must be a string array.")
    if value["state"] == "ready" and not isinstance(value.get("claim_id"), str):
        raise ValueError("A ready replay case must name the exact action.")
    if value["state"] == "needs_dismissal":
        dismiss = value.get("dismiss_ids")
        if not isinstance(dismiss, list) or len(dismiss) != 1 or not isinstance(dismiss[0], str):
            raise ValueError("A dismissal case must name its exact action.")
    return value


def replay(profile, examples):
    """Compare a versioned profile to operator-authored positive/negative cases."""
    p = validate_profile(profile)
    if not isinstance(examples, list) or len(examples) > _MAX_EXAMPLES:
        raise ValueError("Replay needs a bounded case array.")
    cases = []
    for index, case in enumerate(examples):
        if not isinstance(case, dict) or "observation" not in case:
            raise ValueError("Each replay case needs an observation.")
        expected = _expected(case.get("expected"))
        actual = evaluate(p, case["observation"], case.get("previous"))
        cases.append({"index": index, "passed": all(actual[k] == val for k, val in expected.items()),
                      "expected": expected, "actual": actual})
    return {"passed": bool(cases) and all(c["passed"] for c in cases), "cases": cases}


def propose_alias(profile, annotation, examples):
    """Propose one inert rule (never persist or enable it).

    The proposed alias must come from a visible operator-labelled exemplar.
    Replay must include that positive example and a non-actuating case on the
    same trained route, to guard against common wrong-card/modal changes.
    """
    p = validate_profile(profile)
    if not isinstance(annotation, dict) or not isinstance(annotation.get("kind"), str):
        raise ValueError("A positive operator annotation is required.")
    kind = annotation["kind"]
    if kind not in KINDS:
        raise ValueError("Unknown annotation.")
    source = annotation.get("observation")
    route, elements, blocked = _observation(source)
    if (blocked or route != p["url"] or
            any(_PAGE_BLOCK.search(e["label"]) for e in elements)):
        raise ValueError("Teach only a verified, unblocked page.")
    target = next((e for e in elements if e["id"] == annotation.get("element_id")), None)
    if target is None or not target["label"] or target["unsafe"]:
        raise ValueError("The annotated target is not visible or safe.")
    fields = {k: target[k] for k in ("role", "label", "scope") if target[k]}
    alias = _rule(kind, fields)
    if alias in p["rules"].get(kind, []):
        return {"accepted": False, "reason": "The alias is already trained.", "profile": None}
    if not isinstance(examples, list) or not examples or len(examples) > _MAX_EXAMPLES:
        raise ValueError("Positive and negative replay cases are required.")
    positive, negative = False, False
    for case in examples:
        if not isinstance(case, dict) or "observation" not in case:
            raise ValueError("Each replay case needs an observation.")
        expected = _expected(case.get("expected"))
        if case["observation"] == source:
            positive |= (expected.get("claim_id") == target["id"] if kind == "claim"
                         else target["id"] in expected.get("dismiss_ids", []) if kind == "dismiss"
                         else target["id"] in expected.get("wallet_ids", []) if kind == "wallet"
                         else True)
        elif expected["state"] in ("unknown", "unavailable"):
            try:
                example_route, _, example_blocked = _observation(case["observation"])
                negative |= (example_route == route and not example_blocked)
            except ValueError:
                pass
    if not positive or not negative:
        raise ValueError("Replay needs the labelled example and a same-page negative case.")
    p["rules"].setdefault(kind, []).append(alias)
    p = validate_profile(p)
    report = replay(p, examples)
    return {"accepted": report["passed"], "reason": (
                "Proposed alias passed replay; operator approval is still required."
                if report["passed"] else "Proposed alias failed regression replay."),
            "profile": p if report["passed"] else None, "alias": alias, "replay": report}
