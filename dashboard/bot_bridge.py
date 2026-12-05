"""Bounded config updates and trusted bot events for the private dashboard."""

import math
import os
import re
import tempfile
import time
from pathlib import Path

import tomlkit


_COUNTDOWN = re.compile(
    r"Next ([\w .'-]{1,50}) Bonus Available in:\s*"
    r"(?:(\d{1,2}) days?,\s*)?(\d{1,3}):(\d{1,2}):(\d{1,2})[.!]?",
    re.IGNORECASE,
)
_COUNTDOWN_ALIASES = {
    "chanced": "chanced", "globalpoker": "globalpoker", "chipnwin": "chipnwin",
    "jefebet": "jefebet", "chumba": "chumba", "modo": "modo",
    "crowncoins": "crowncoins", "dingdingding": "dingdingding",
    "nolimitcoins": "nolimitcoins", "luckybird": "luckybird", "yaycasino": "yaycasino",
    "zula": "zula", "zulacasino": "zula", "spinpals": "spinpals", "spree": "spree", "stake": "stake", "spinquest": "spinquest",
    "funrize": "funrize", "fortunewheelz": "fortunewheelz", "jumbo": "jumbo", "jumbo88": "jumbo",
}


def countdown_event(message, now=None):
    """Read countdowns emitted by the bot itself, never third-party messages."""
    if not isinstance(message, str):
        return None
    match = _COUNTDOWN.fullmatch(message.strip())
    if not match:
        return None
    name, days, hours, minutes, seconds = match.groups()
    key = _COUNTDOWN_ALIASES.get(re.sub(r"[\W_]+", "", name.lower()))
    days, hours, minutes, seconds = map(int, (days or 0, hours, minutes, seconds))
    if not key or minutes >= 60 or seconds >= 60 or days > 30 or hours > 720:
        return None
    remaining = days * 86400 + hours * 3600 + minutes * 60 + seconds
    return key, (int(time.time()) if now is None else now) + remaining


def _number(value, lower, upper, *, integer=False):
    if type(value) not in (int, float) or not lower <= value <= upper or not math.isfinite(value):
        raise ValueError("A numeric config value is out of range.")
    if integer and int(value) != value:
        raise ValueError("Seconds must be a whole number.")
    return int(value) if integer else float(value)


def validate_config(data, baseline):
    """Validate only settings the existing bot actually exposes."""
    if not isinstance(data, dict):
        raise ValueError("Send a configuration object.")
    bounds = {
        "loop_stagger_seconds": (0, 86400),
        "per_casino_timeout_seconds": (1, 86400),
        "main_tick_sleep_seconds": (1, 86400),
    }
    bot = data.get("bot")
    if not isinstance(bot, dict) or set(bot) != set(bounds):
        raise ValueError("Bot configuration is incomplete.")
    result = {"bot": {key: _number(bot[key], *span, integer=True) for key, span in bounds.items()}}
    for section in ("autoauth", "autodataclear"):
        row = data.get(section)
        if (not isinstance(row, dict) or set(row) != {"enabled", "run_on_start", "interval_minutes"}
                or type(row["enabled"]) is not bool or type(row["run_on_start"]) is not bool):
            raise ValueError(f"Invalid {section} configuration.")
        result[section] = {**row, "interval_minutes": _number(row["interval_minutes"], 0.000001, 525600)}
    rows = data.get("casinos")
    allowed = {row["key"] for row in baseline["casinos"]}
    if not isinstance(rows, list) or len(rows) != len(allowed):
        raise ValueError("The scheduler’s casino list changed. Reload and try again.")
    seen = set()
    result["casinos"] = []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Invalid scheduled casino.")
        key, display = row.get("key"), row.get("display_name")
        if (not isinstance(key, str) or key not in allowed or key in seen
                or not isinstance(display, str) or not 1 <= len(display.strip()) <= 80
                or any(ord(c) < 32 or ord(c) == 127 for c in display)
                or type(row.get("enabled")) is not bool):
            raise ValueError("Invalid scheduled casino.")
        seen.add(key)
        result["casinos"].append({
            "key": key, "display_name": display.strip(), "enabled": row["enabled"],
            "interval_minutes": _number(row.get("interval_minutes"), 0.000001, 525600),
        })
    return result


def read_dashboard_config(path, baseline):
    """Project TOML onto the supported schema. Never return unrelated keys."""
    try:
        document = tomlkit.parse(Path(path).read_text(encoding="utf-8")).unwrap()
    except (OSError, ValueError):
        return baseline
    filtered = {}
    for section in ("bot", "autoauth", "autodataclear"):
        source = document.get(section)
        source = source if isinstance(source, dict) else {}
        filtered[section] = {key: source.get(key, value) for key, value in baseline[section].items()}
    source_rows = document.get("casinos")
    source_rows = source_rows if isinstance(source_rows, list) else []
    by_key = {row["key"]: row for row in baseline["casinos"]}
    filtered["casinos"] = []
    for row in source_rows:
        if isinstance(row, dict) and isinstance(row.get("key"), str) and row["key"] in by_key:
            default = by_key.pop(row["key"])
            filtered["casinos"].append({key: row.get(key, value) for key, value in default.items()})
    filtered["casinos"].extend(by_key.values())
    try:
        return validate_config(filtered, baseline)
    except ValueError:
        # The bot may have accepted an old hand-written value outside our GUI
        # limits. Show its normalized runtime settings rather than raw TOML.
        return baseline


def write_dashboard_config(path, data, baseline):
    data = validate_config(data, baseline)
    path = Path(path)
    try:
        document = tomlkit.parse(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        document = tomlkit.document()

    for section in ("bot", "autoauth", "autodataclear"):
        if section not in document:
            document[section] = tomlkit.table()
        for key, value in data[section].items():
            document[section][key] = value

    prior = document.get("casinos", ())
    lookup = {row.get("key"): row for row in prior}
    known = {row["key"] for row in data["casinos"]}
    rows = tomlkit.aot()
    for row in data["casinos"]:
        item = lookup.get(row["key"], tomlkit.table())
        for key, value in row.items():
            item[key] = value
        rows.append(item)
    for old in prior:
        if old.get("key") not in known:
            rows.append(old)
    document["casinos"] = rows

    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(tomlkit.dumps(document))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


# Read only already-rendered account totals during existing first-party runs.
# No new navigation, hidden state, form values, purchase, or redemption calls.
_VISIBLE_BALANCES = r"""
if (location.protocol !== 'https:' || location.port && location.port !== '443' ||
    location.hostname.replace(/^www\./, '') !== arguments[0] ||
    /\/(?:login|signin|sign-in|register|checkout|payment|verification)(?:\/|$)/i.test(location.pathname))
    return {};
const visible = e => e.getClientRects().length &&
    !e.closest('[hidden], [inert], [aria-hidden="true"]') &&
    e.checkVisibility({checkOpacity:true, checkVisibilityCSS:true});
const nodes = document.querySelectorAll('header *, nav *, [role="banner"] *, ' +
    '[data-testid="wallet"] *, [data-testid="account-balance"], [data-testid="redeemable-balance"]');
const amount = '((?:\\d{1,3}(?:,\\d{3})+|\\d{1,9})(?:\\.\\d{1,2})?)';
const labels = {
    balance: /^(?:total )?(?:sc|sweeps?(?:takes)? coins?) balance$/i,
    redeemable: /^(?:redeemable|available to redeem) (?:sc|sweeps?(?:takes)? coins?)(?: balance)?$/i,
};
const patterns = {
    balance: new RegExp('^(?:total )?(?:sc|sweeps?(?:takes)? coins?) balance[ :–-]*' + amount + '(?:\\s*sc)?$', 'i'),
    redeemable: new RegExp('^(?:redeemable|available to redeem) (?:sc|sweeps?(?:takes)? coins?)(?: balance)?[ :–-]*' + amount + '(?:\\s*sc)?$', 'i'),
};
const amounts = {balance:new Set(), redeemable:new Set()};
const normalize = value => (value || '').replace(/\s+/g, ' ').trim();
for (const node of nodes) {
    if (!visible(node)) continue;
    const value = normalize(node.innerText);
    const label = normalize(node.getAttribute('aria-label'));
    if (value.length > 100 || label.length > 100) continue;
    for (const key of ['balance','redeemable']) {
        let match = patterns[key].exec(label) || patterns[key].exec(value);
        if (!match && labels[key].test(label)) {
            match = new RegExp('^' + amount + '(?:\\s*sc)?$', 'i').exec(value);
        }
        if (match) amounts[key].add(Number(match[1].replace(/,/g, '')));
    }
}
return Object.fromEntries(Object.entries(amounts).filter(([, values]) => values.size === 1)
    .map(([key, values]) => [key, [...values][0]]));
"""


def read_visible_balances(driver, lobby_url):
    from urllib.parse import urlsplit

    url = urlsplit(lobby_url or "")
    hostname = (url.hostname or "").removeprefix("www.")
    if url.scheme != "https" or not hostname:
        return {}
    try:
        amounts = driver.execute_script(_VISIBLE_BALANCES, hostname)
    except Exception:
        return {}
    if not isinstance(amounts, dict):
        return {}
    return {key: value for key, value in amounts.items()
            if key in {"balance", "redeemable"} and type(value) in (int, float)
            and 0 <= value <= 999999999 and math.isfinite(value)}
