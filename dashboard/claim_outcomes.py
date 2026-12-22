"""Convert known final bot captions into small, typed claim outcomes."""

import re


STATUSES = frozenset(("claimed", "unavailable", "unverified"))
LEGACY_SITE_LABELS = {"luckybird": "LuckyBird"}
STATUS_LOG_EVENT = {
    "claimed": "claim_outcome_claimed",
    "unavailable": "claim_outcome_unavailable",
    "unverified": "claim_outcome_unverified",
}

# Final captions are supplied by several generations of adapters. Match their
# named site and explicit result, not generic page/output fragments.
_CAPTION = re.compile(
    r"(?:\[([^\[\]]{1,60})\]|([^\[\]]{1,60}?))\s+"
    r"(?:(?:progressive\s+)?daily\s+|[0-9]{1,2}-hour\s+)?(?:bonus|reward|prize)\s+"
    r"(?:(?:was|is|has been)\s+)?(?P<status>claimed|unavailable|unverified|not available|already claimed|already collected)"
    r"(?P<tail>.*)",
    re.IGNORECASE,
)
_UNAVAILABLE_TAIL = re.compile(
    r"(?:[.!]?|[,. ]+likely already (?:claimed|collected)[.!]?|"
    r"\s*\(likely already (?:claimed|collected)\)[.!]?|"
    r"\. Next bonus in:\s*[0-9:]+|"
    r"\. Could not find a valid next-claim countdown candidate\.|"
    r"\. Daily reward card looked unavailable, but no valid next-claim countdown was found\.|"
    r"\s*[—-]\s*today's bonus is already claimed\.)",
    re.IGNORECASE,
)
_ZULA_UNVERIFIED = frozenset({
    "[zula] no safe daily bonus claim button found. not marking as claimed.",
    "[zula] found daily bonus candidate but could not click it. not marking as claimed.",
    "[zula] claim click happened, but no success popup or claimed-state text was found. not marking as claimed.",
    "[zula] error during automation. not marking as claimed.",
    "[zula] checkout/payment page detected. not marking as claimed.",
    "[zula] click led to checkout/payment, so this was not counted as a daily bonus claim.",
})
_LEGACY_OUTCOMES = {
    "[jefebet] bonus claimed successfully!": ("jefebet", "claimed"),
    "[global poker] no bonus was claimed. all buttons were attempted, but none were clickable.":
        ("globalpoker", "unverified"),
    "chanced.com bonus is unavailable right now.": ("chanced", "unavailable"),
    "[sportzino] the browser reached a protected page after the claim attempt. not marking as claimed.":
        ("sportzino", "unverified"),
}
_ALIASES = {
    "chancedcom": "chanced",
    "chipnwin": "chipnwin",
    "fortune": "fortunecoins",
    "fortunewins": "fortunecoins",
    "luckylandslots": "luckyland",
    "luckyparty": "luckparty",
    "realprize": "realprize",
    "sweepshark": "sweepshark",
    "yay": "yaycasino",
}


def _key(label):
    return re.sub(r"[^a-z0-9]", "", label.casefold())


class ClaimOutcomeParser:
    def __init__(self, catalog_labels):
        self._aliases = {}
        for site_id, label in catalog_labels.items():
            for value in (site_id, label):
                key = _key(value)
                self._aliases[key] = site_id
                if key.endswith("casino"):
                    self._aliases.setdefault(key[:-6], site_id)
                else:
                    self._aliases.setdefault(key + "casino", site_id)
        self._aliases.update({alias: site_id for alias, site_id in _ALIASES.items() if site_id in catalog_labels})

    def parse(self, content):
        """Return a canonical site ID and outcome, or None; never return text."""
        if not isinstance(content, str) or not content or len(content) > 4000:
            return None
        lines = content.strip().splitlines()
        if not lines:
            return None
        line = lines[0].strip()
        if len(line) > 250:
            return None
        label = line.casefold()
        if "zula" in self._aliases and label in _ZULA_UNVERIFIED:
            return ("zula", "unverified")
        legacy = _LEGACY_OUTCOMES.get(label)
        if legacy and legacy[0] in self._aliases:
            return legacy
        match = _CAPTION.fullmatch(line)
        if not match:
            return None
        bracketed, plain = match.groups()[:2]
        site_id = self._aliases.get(_key(bracketed or plain))
        if site_id is None:
            return None
        outcome, tail = match.group("status").casefold(), match.group("tail").strip()
        if outcome in ("claimed", "unverified"):
            return (site_id, outcome) if tail in ("", ".", "!") else None
        if tail.casefold() in ("(or auth failed).", "(or auth failed)"):
            return (site_id, "unverified")
        return (site_id, "unavailable") if _UNAVAILABLE_TAIL.fullmatch(tail) else None
