"""Authenticated local dashboard, with private on-disk state and opt-in public assets."""

import base64
import binascii
import calendar
import copy
import datetime as dt
import hashlib
import hmac
import io
import json
import logging
import math
import os
import re
import stat
import tempfile
import threading
import time
import uuid
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from dotenv.parser import parse_stream

from casino_credentials import MAX_ENV_BYTES, credential_env_path

from .font_library import FontLibraryError, catalog_payload, install_font, parse_font_path, read_cached_font
from .claim_outcomes import ClaimOutcomeParser, LEGACY_SITE_LABELS, STATUSES, STATUS_LOG_EVENT
from .live_log import LiveLog
from .live_view import LiveView
from .performance import PerformanceMonitor
from .public_feeds import public_feed_state
from .teach import store_for as teach_store_for
from .update_api import UpdateRequestError, queue_update, update_status


LOG = logging.getLogger(__name__)
STATIC_DIR = Path(__file__).with_name("static")
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/cupertino.css": ("cupertino.css", "text/css; charset=utf-8"),
    "/appearance.css": ("appearance.css", "text/css; charset=utf-8"),
    "/appearance.js": ("appearance.js", "text/javascript; charset=utf-8"),
    "/rain-glass.js": ("rain-glass.js", "text/javascript; charset=utf-8"),
    "/rain-glass.css": ("rain-glass.css", "text/css; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/teach.js": ("teach.js", "text/javascript; charset=utf-8"),
    "/teach.css": ("teach.css", "text/css; charset=utf-8"),
    "/updater.js": ("updater.js", "text/javascript; charset=utf-8"),
    "/settings": ("settings.html", "text/html; charset=utf-8"),
    "/settings.html": ("settings.html", "text/html; charset=utf-8"),
    "/settings.js": ("settings.js", "text/javascript; charset=utf-8"),
    "/live-view": ("live-view.html", "text/html; charset=utf-8"),
    "/live-view.css": ("live-view.css", "text/css; charset=utf-8"),
    "/live-view.js": ("live-view.js", "text/javascript; charset=utf-8"),
    "/live-logs.js": ("live-logs.js", "text/javascript; charset=utf-8"),
    "/redemptions": ("redemptions.html", "text/html; charset=utf-8"),
    "/redemptions.html": ("redemptions.html", "text/html; charset=utf-8"),
    "/redemptions.js": ("redemptions.js", "text/javascript; charset=utf-8"),
    "/redemptions.css": ("redemptions.css", "text/css; charset=utf-8"),
    "/workspace.js": ("workspace.js", "text/javascript; charset=utf-8"),
    "/visuals.js": ("visuals.js", "text/javascript; charset=utf-8"),
    "/workbench.css": ("workbench.css", "text/css; charset=utf-8"),
    "/performance-widgets.js": ("performance-widgets.js", "text/javascript; charset=utf-8"),
    "/performance-widgets.css": ("performance-widgets.css", "text/css; charset=utf-8"),
    "/fonts/inter-latin-wght-normal.woff2": ("fonts/inter-latin-wght-normal.woff2", "font/woff2"),
    "/fonts/ibm-plex-sans-latin-wght-normal.woff2": ("fonts/ibm-plex-sans-latin-wght-normal.woff2", "font/woff2"),
    "/fonts/manrope-latin-wght-normal.woff2": ("fonts/manrope-latin-wght-normal.woff2", "font/woff2"),
    "/fonts/work-sans-latin-wght-normal.woff2": ("fonts/work-sans-latin-wght-normal.woff2", "font/woff2"),
    "/fonts/source-serif-4-latin-wght-normal.woff2": ("fonts/source-serif-4-latin-wght-normal.woff2", "font/woff2"),
    "/fonts/jetbrains-mono-latin-wght-normal.woff2": ("fonts/jetbrains-mono-latin-wght-normal.woff2", "font/woff2"),
    "/fonts/ibm-plex-mono-latin.woff2": ("fonts/ibm-plex-mono-latin.woff2", "font/woff2"),
}
MUTATIONS = frozenset(("/api/sites", "/api/credentials", "/api/balance", "/api/layout", "/api/control", "/api/config", "/api/redemptions", "/api/workspace", "/api/update", "/api/font-library", "/api/teach"))
SITE_ID = re.compile(r"[a-z][a-z0-9_-]{0,63}\Z")
CHART_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}\Z")
ENV_KEY = re.compile(r"[A-Z][A-Z0-9_]{0,63}\Z")
MAX_BODY = 65536
MAX_SITES = 160
MAX_HISTORY = 366
MAX_CLAIM_OUTCOMES = 100
CLAIM_MESSAGE_ID = re.compile(r"[0-9]{1,20}\Z")
MAX_CHARTS = 24
MAX_WORKSPACE_WIDGETS = 40
WORKSPACE_WIDGETS = {
    "home": frozenset((
        "summary", "scheduler", "sites", "balances", "config", "projection", "logs", "balance-movement",
        "redemptions-summary", "system-performance", "next-claims", "balance-coverage", "social-news", "public-freebies", "recent-claims", "live-view", "teach-mode",
    )),
    "redemptions": frozenset(("metrics", "trend", "entries", "filters")),
}
MAX_LEDGER = 3000
LEDGER_ID = re.compile(r"[0-9a-f]{32}\Z")
LEDGER_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")
LEDGER_AMOUNT = re.compile(r"[0-9]{1,8}(?:\.[0-9]{1,2})?\Z")
COUNTDOWNS_CHART = {"id": "countdowns", "type": "countdowns", "zone": "bottom",
                    "pinned": False, "include_overrides": False}
MAX_ENV = MAX_ENV_BYTES
MAX_BALANCE = Decimal("100000000.00")
BALANCE_PRECISION = Decimal("0.01")
MOVEMENT_PERIODS = {"day": 1, "week": 7, "month": 30}
MAX_MOVEMENT_GAP = 48 * 3600
MOVEMENT_DUPLICATE_WINDOW = 60
MAX_MOVEMENT_CENTS = 100_000_000_000_000
MOVEMENT_ACCOUNT_BASELINE = "_movement_account_baseline"
MOVEMENT_MEASURES = ("increase_cents", "decrease_cents", "comparisons")
CONTROL = frozenset(("start", "pause", "stop", "restart"))
BOT_STATES = frozenset(("running", "paused", "stopped"))
CONFIG_KEYS = {
    "bot": ("loop_stagger_seconds", "per_casino_timeout_seconds", "main_tick_sleep_seconds"),
    "autoauth": ("enabled", "interval_minutes", "run_on_start"),
    "autodataclear": ("enabled", "interval_minutes", "run_on_start"),
}
CASINO_CONFIG_KEYS = ("key", "display_name", "enabled", "interval_minutes")
DATA_FIELDS = (
    "recorded_balance", "recorded_redeemable", "available_at", "reward_expires_at",
    "balance_recorded_at", "redeemable_recorded_at", "balance_source", "redeemable_source",
    "balance_unit", "redeemable_unit",
)
# Wheelz native FC count 1:1 in SC dashboard accounting, not as cash.
# Keep the source-unit marker so older unmarked balances are not relabeled.
NATIVE_FC_SITE = "fortunewheelz"
WHEELZ_FC_MOVEMENT_BASELINE = "_wheelz_fc_movement_baseline"
BALANCE_FIELDS = {"recorded_balance": "balance", "recorded_redeemable": "redeemable"}
CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data: blob:; "
    "connect-src 'self'; font-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)


class RequestError(Exception):
    """A safe, fixed request-validation message."""


class ControlError(RequestError):
    """A valid scheduler action could not run in the current state."""


_CONTROL_ERRORS = frozenset((
    "Discord is offline. Wait for the bot to reconnect.",
    "Start the scheduler before pausing it.",
    "The configured Discord channel is unavailable.",
    "A browser job is still running. Wait for it to finish before restarting.",
    "A bot restart is already queued.",
    "The scheduler did not confirm the action. Check its status.",
))


def _reject_constant(_value):
    raise ValueError("Non-finite JSON number")


def _normalize_name(value, limit=100):
    if not isinstance(value, str) or not value.strip() or len(value) > limit or not value.isprintable():
        raise RequestError("Enter a valid name.")
    return value.strip()


def _https_url(value):
    if (not isinstance(value, str) or not value or len(value) > 2048 or
            any(char.isspace() or ord(char) < 32 or ord(char) == 127 for char in value) or "\\" in value):
        raise RequestError("Enter a complete HTTPS lobby URL.")
    try:
        url = urlsplit(value)
        valid = (url.scheme == "https" and url.hostname and url.port in (None, 443)
                 and url.username is None and url.password is None)
    except ValueError:
        valid = False
    if not valid:
        raise RequestError("Enter a complete HTTPS lobby URL without a username or password.")
    return value


def _balance(value):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float, str, Decimal)):
        raise RequestError("Enter a balance in sweep coins (SC).")
    if len(str(value)) > 48:
        raise RequestError("Enter a balance in sweep coins (SC).")
    try:
        amount = Decimal(str(value))
        if not amount.is_finite() or not 0 <= amount <= MAX_BALANCE:
            raise InvalidOperation
        return float(amount.quantize(BALANCE_PRECISION, rounding=ROUND_HALF_UP))
    except (InvalidOperation, ValueError):
        raise RequestError("Enter a nonnegative balance of at most 100,000,000 SC.") from None


def _ledger_values(body):
    site = _normalize_name(body.get("site"))
    kind, status = body.get("kind"), body.get("status")
    if kind not in ("redemption", "purchase", "fee", "refund") or status not in ("cleared", "pending"):
        raise RequestError("Select a valid type and status.")
    date = body.get("date")
    if not isinstance(date, str) or not LEDGER_DATE.fullmatch(date):
        raise RequestError("Enter a date in YYYY-MM-DD format.")
    try:
        dt.date.fromisoformat(date)
    except ValueError:
        raise RequestError("Enter a valid calendar date.") from None
    amount = body.get("amount")
    if not isinstance(amount, str) or not LEDGER_AMOUNT.fullmatch(amount) or Decimal(amount) <= 0:
        raise RequestError("Enter a positive USD amount with no more than two decimal places.")
    note = body.get("note", "")
    if not isinstance(note, str) or len(note) > 500 or any(not char.isprintable() and char != chr(10) for char in note):
        raise RequestError("Enter a note of at most 500 characters.")
    return {"site": site, "kind": kind, "date": date, "amount_cents": int(Decimal(amount) * 100),
            "status": status, "note": note.strip()}


def _signed_ledger_cents(entry):
    cents = entry["amount_cents"]
    return -cents if entry["kind"] in ("purchase", "fee") else cents


def _redemption_summary(entries):
    pending = cleared = net = 0
    for entry in entries:
        settled = entry["status"] == "cleared"
        if entry["kind"] == "redemption":
            if settled:
                cleared += entry["amount_cents"]
            else:
                pending += entry["amount_cents"]
        if settled:
            net += _signed_ledger_cents(entry)
    return {"pending_cents": pending, "cleared_cents": cleared, "net_cents": net}


def _workspace_widgets(page, widgets, layout):
    if not isinstance(page, str) or page not in WORKSPACE_WIDGETS:
        raise RequestError("Select a valid workspace page.")
    if not isinstance(widgets, list) or len(widgets) > MAX_WORKSPACE_WIDGETS:
        raise RequestError("The workspace layout is invalid.")
    allowed = set(WORKSPACE_WIDGETS[page])
    if page == "home":
        for chart in layout:
            key = chart.get("id")
            if isinstance(key, str) and CHART_ID.fullmatch(key):
                allowed.add(f"chart:{key}")
    clean = []
    seen = set()
    for widget in widgets:
        expected = {"id", "width", "height"}
        pinnable = ("logs", "balance-movement", "system-performance", "next-claims", "balance-coverage", "social-news", "public-freebies", "recent-claims", "live-view")
        if (isinstance(widget, dict) and page == "home" and widget.get("id") in pinnable
                and "pinned" in widget and type(widget["pinned"]) is bool):
            expected.add("pinned")
        if not isinstance(widget, dict) or set(widget) != expected:
            raise RequestError("The workspace layout is invalid.")
        key, width, height = widget["id"], widget["width"], widget["height"]
        if (not isinstance(key, str) or key not in allowed or key in seen or
                type(width) is not int or not 3 <= width <= 12 or
                type(height) is not int or not 1 <= height <= 8):
            raise RequestError("The workspace layout is invalid.")
        seen.add(key)
        clean.append({"id": key, "width": width, "height": height})
        if widget.get("pinned") is True:
            clean[-1]["pinned"] = True
    return clean


def _epoch_seconds(value):
    if (isinstance(value, bool) or not isinstance(value, (int, float)) or
            not 0 < value < 4102444800 or not math.isfinite(value)):
        raise RequestError("Invalid countdown time.")
    return int(value)


def _atomic_private_write(path, data):
    """Write a complete replacement beside the destination, never a partial file."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    previous = path.lstat() if path.exists() or path.is_symlink() else None
    if previous and not stat.S_ISREG(previous.st_mode):
        raise OSError("Dashboard files must be regular files")
    fd, work = tempfile.mkstemp(dir=path.parent, prefix="." + path.name + ".")
    try:
        with os.fdopen(fd, "wb") as output:
            if previous and hasattr(os, "geteuid") and os.geteuid() == 0:
                os.fchown(output.fileno(), previous.st_uid, previous.st_gid)
            os.fchmod(output.fileno(), 0o600)
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        os.replace(work, path)
    finally:
        if os.path.exists(work):
            os.unlink(work)


def _read_env(path):
    if path.is_symlink():
        raise OSError("Dashboard credential file must not be a symlink")
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0))
    except FileNotFoundError:
        return ""
    with os.fdopen(fd, "rb") as source:
        metadata = os.fstat(source.fileno())
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > MAX_ENV:
            raise OSError("Dashboard credential file is not a supported regular file")
        data = source.read(MAX_ENV + 1)
    if len(data) > MAX_ENV:
        raise OSError("Dashboard credential file exceeds the size limit")
    return data.decode("utf-8")


def _replace_env_keys(path, replacements):
    original = _read_env(path)
    newline = "\r\n" if "\r\n" in original else "\n"
    pending = dict(replacements)
    output = []

    def assignment(key, value):
        # Single quotes preserve dollar signs in Compose; double quotes
        # safely round-trip literal backslashes when no interpolation is needed.
        if "\\" in value and "$" not in value:
            return f"{key}={json.dumps(value, ensure_ascii=False)}{newline}"
        if "$" in value and ('\\\\' in value or "\\'" in value or value.endswith("\\")):
            raise RequestError("This value needs special .env quoting. Enter it directly in .env.")
        quoted = value.replace("'", "\\'")
        return f"{key}='{quoted}'{newline}"

    for binding in parse_stream(io.StringIO(original)):
        if binding.key not in replacements:
            output.append(binding.original.string)
            continue
        prefix = re.match(r"^[ \t]*(?:\r?\n[ \t]*)*", binding.original.string).group(0)
        output.append(prefix)
        if binding.key in pending:
            output.append(assignment(binding.key, pending.pop(binding.key)))
    if pending and output and not "".join(output).endswith(("\r", "\n")):
        output.append(newline)
    output.extend(assignment(key, value) for key, value in pending.items())
    data = "".join(output).encode("utf-8")
    if len(data) > MAX_ENV:
        raise RequestError("The credential file is too large.")
    _atomic_private_write(path, data)


def _valid_env_key(key):
    return bool(isinstance(key, str) and ENV_KEY.fullmatch(key)
                and key not in {"PATH", "HOME", "SHELL", "DISPLAY", "PYTHONPATH", "PYTHONHOME"}
                and not key.startswith(("DISCORD_", "DASHBOARD_", "COMPOSE_", "DOCKER_", "LD_", "PYTHON")))


def _credential_value(value, *, username=False):
    if (not isinstance(value, str) or not value.strip() or not value.isprintable() or
            len(value) > 1024 or (username and ":" in value)):
        raise RequestError("Enter a username and password on a single line.")
    return value.strip() if username else value


def _public_config(config):
    """Expose only known scheduler fields, not arbitrary config or secrets."""
    if not isinstance(config, dict):
        return {"casinos": [], **{key: {} for key in CONFIG_KEYS}}
    def fields(section, allowed):
        if not isinstance(section, dict):
            return {}
        return {key: section[key] for key in allowed
                if key in section and isinstance(section[key], (str, bool, int, float))}
    return {
        **{key: fields(config.get(key), allowed) for key, allowed in CONFIG_KEYS.items()},
        "casinos": [fields(row, CASINO_CONFIG_KEYS) for row in config.get("casinos", [])],
    }


def _config_submission(config, current):
    def interval(value, *, minimum, maximum, integer=False):
        if (isinstance(value, bool) or not isinstance(value, (int, float)) or
                not minimum <= value <= maximum or not math.isfinite(value) or
                (integer and int(value) != value)):
            raise RequestError("Enter a valid numeric interval.")
        return int(value) if integer else float(value)
    if not isinstance(config, dict) or set(config) != {*CONFIG_KEYS, "casinos"}:
        raise RequestError("Configuration sections do not match the bot settings.")
    if any(not isinstance(config[key], dict) or set(config[key]) != set(fields)
           for key, fields in CONFIG_KEYS.items()):
        raise RequestError("Configuration fields do not match the bot settings.")
    limits = {
        "loop_stagger_seconds": 0,
        "per_casino_timeout_seconds": 1,
        "main_tick_sleep_seconds": 1,
    }
    clean = {"bot": {
        key: interval(config["bot"][key], minimum=limits[key], maximum=86400, integer=True)
        for key in CONFIG_KEYS["bot"]
    }}
    for key in ("autoauth", "autodataclear"):
        values = config[key]
        if type(values["enabled"]) is not bool or type(values["run_on_start"]) is not bool:
            raise RequestError("Scheduler switches must be on or off.")
        clean[key] = dict(values, interval_minutes=interval(values["interval_minutes"], minimum=0.000001, maximum=525600))
    current_rows = {r["key"]: r for r in current.get("casinos", []) if "key" in r}
    rows = config["casinos"]
    if (not isinstance(rows, list) or len(rows) != len(current_rows) or
            any(not isinstance(row, dict) or set(row) != set(CASINO_CONFIG_KEYS) for row in rows)):
        raise RequestError("Casino settings do not match the supported scheduler entries.")
    clean["casinos"] = []
    used = set()
    for row in rows:
        key = row["key"]
        if not isinstance(key, str) or key not in current_rows or key in used or type(row["enabled"]) is not bool:
            raise RequestError("Casino settings do not match the supported scheduler entries.")
        if row["display_name"] != current_rows[key].get("display_name"):
            raise RequestError("Casino names in configuration are fixed.")
        used.add(key)
        clean["casinos"].append(dict(row, interval_minutes=interval(row["interval_minutes"], minimum=0.000001, maximum=525600)))
    # This GUI changes scheduler settings, not the scheduler's internal order.
    by_key = {row["key"]: row for row in clean["casinos"]}
    clean["casinos"] = [by_key[key] for key in current_rows]
    return clean


def _origin_and_host(raw):
    try:
        parsed = urlsplit(raw.rstrip("/"))
        port = parsed.port
        host = parsed.hostname
    except ValueError:
        raise ValueError("Set DASHBOARD_ORIGIN to an HTTPS origin or an HTTP loopback origin") from None
    if (not host or parsed.username is not None or parsed.password is not None or parsed.path or
            parsed.query or parsed.fragment or (parsed.scheme != "https" and not (
                parsed.scheme == "http" and host in {"127.0.0.1", "localhost", "::1"}))):
        raise ValueError("Set DASHBOARD_ORIGIN to an HTTPS origin or an HTTP loopback origin")
    http_host = f"[{host}]" if ":" in host else host
    if port is not None and port != (443 if parsed.scheme == "https" else 80):
        http_host += f":{port}"
    return f"{parsed.scheme}://{http_host}", http_host


def _live_view_from_dashboard(headers, expected_origin):
    if (headers.get("X-Dashboard-Request") != "1" or
            headers.get("Sec-Fetch-Site") not in (None, "same-origin")):
        return False
    origin = headers.get("Origin")
    if origin is not None:
        return origin == expected_origin
    # Same-origin GET requests commonly omit Origin. Prefer Fetch Metadata;
    # older browsers can demonstrate origin with a same-origin Referer.
    if headers.get("Sec-Fetch-Site") == "same-origin":
        return True
    referrer = headers.get("Referer", "")
    if not referrer or len(referrer) > 4096:
        return False
    try:
        parsed = urlsplit(referrer)
        origin, _ = _origin_and_host(f"{parsed.scheme}://{parsed.netloc}")
    except ValueError:
        return False
    return origin == expected_origin


class Dashboard:
    """Dashboard lifecycle and telemetry; browser state is never a credential source."""

    def __init__(self, config_read, config_write, request_control, *, catalog, discord_enabled=True):
        self._config_read = config_read
        self._config_write = config_write
        self._request_control = request_control
        self._catalog = {}
        self._credential_keys = {}
        for item in catalog:
            key = item.get("id")
            if not isinstance(key, str) or not SITE_ID.fullmatch(key) or key in self._catalog:
                raise ValueError("Dashboard catalog contains an invalid or duplicate site ID")
            keys = item.get("credential_keys")
            if keys is None:
                keys = [item["credential_key"]] if item.get("credential_key") else []
            if (not isinstance(keys, (list, tuple)) or len(keys) > 2 or
                    not all(_valid_env_key(value) for value in keys) or len(set(keys)) != len(keys)):
                raise ValueError("Dashboard catalog contains an invalid credential key")
            self._credential_keys[key] = tuple(keys)
            mode = item.get("mode", "auto")
            if mode not in ("auto", "command", "tracker", "legacy"):
                raise ValueError("Dashboard catalog contains an invalid site mode")
            url = item.get("url")
            self._catalog[key] = {
                "id": key, "name": _normalize_name(item.get("name")),
                "url": None if url is None and mode == "legacy" else _https_url(url),
                "credential_key": keys[0] if keys else None,
                "supported": item.get("supported", mode in ("auto", "command")) is True,
                "mode": mode, "note": item.get("note"),
            }
        self._claim_labels = {**LEGACY_SITE_LABELS, **{key: value["name"] for key, value in self._catalog.items()}}
        self._live_log = LiveLog(self._claim_labels)
        self._claim_parser = ClaimOutcomeParser(self._claim_labels)
        self._password = os.getenv("DASHBOARD_PASSWORD", "")
        self._username = os.getenv("DASHBOARD_USERNAME", "admin")
        self._host = os.getenv("DASHBOARD_HOST", "127.0.0.1")
        self._port = int(os.getenv("DASHBOARD_PORT", "8787"))
        self._origin, self._expected_host = _origin_and_host(
            os.getenv("DASHBOARD_ORIGIN", f"http://127.0.0.1:{self._port}")
        )
        self._env_path = credential_env_path()
        self._state_path = Path(os.getenv("DASHBOARD_STATE_PATH", "dashboard-state.json"))
        self._performance = PerformanceMonitor(self._state_path.parent)
        self._live_view = LiveView(enabled=False)
        self._name = os.getenv("DASHBOARD_NAME", "Drake").strip()[:80] or "Drake"
        self._discord_enabled = discord_enabled
        invite = os.getenv("DASHBOARD_DISCORD_INVITE", "").strip() if discord_enabled else ""
        self._invite = self._validated_invite(invite)
        self._explicit_invite = self._invite is not None
        try:
            self._timezone = ZoneInfo(os.getenv("DASHBOARD_TIMEZONE", "UTC"))
        except ZoneInfoNotFoundError:
            raise ValueError("DASHBOARD_TIMEZONE must be an IANA timezone name") from None
        self._lock = threading.RLock()
        self._action_lock = threading.Lock()
        self._connected = False
        self._bot_state = "stopped"
        self._server = None
        self._thread = None
        self._state = self._load_state()
        self._restore_live_view()

    @staticmethod
    def _layout_has_live_view(state):
        return any(widget["id"] == "live-view" for widget in state.get("workspace", {}).get("home", ()))

    def _save_live_view_setting(self, enabled):
        # Only this fixed boolean is GUI-managed here. Use the same atomic
        # private writer as credentials; never accept client-supplied env keys.
        key = "DASHBOARD_LIVE_VIEW"
        value = "1" if enabled else "0"
        saved = [entry.value for entry in parse_stream(io.StringIO(_read_env(self._env_path)))
                 if entry.key == key]
        if saved != [value]:
            _replace_env_keys(self._env_path, {key: value})

    def _restore_live_view(self):
        # A saved widget is the opt-in, not a possibly stale container env
        # captured by Watchtower. It also restores layouts created on v0.6.37.
        if not self._password or not self._layout_has_live_view(self._state):
            return
        try:
            self._save_live_view_setting(True)
        except (OSError, UnicodeError, RequestError):
            LOG.warning("Live Browser could not enable: the dashboard settings file is not writable.")
        else:
            self._live_view.set_enabled(True)

    @staticmethod
    def _validated_invite(invite):
        if not invite:
            return None
        try:
            url = urlsplit(_https_url(invite))
        except RequestError:
            raise ValueError("DASHBOARD_DISCORD_INVITE must be an HTTPS Discord URL") from None
        if url.hostname not in {"discord.com", "www.discord.com", "discord.gg"}:
            raise ValueError("DASHBOARD_DISCORD_INVITE must be an HTTPS Discord URL")
        return invite

    def _default_state(self):
        return {
            "sites": [dict(item) for item in self._catalog.values()],
            "history": [],
            "balance_movement": {},
            "layout": [
                {"id": "balances", "type": "balance", "zone": "top", "pinned": False, "include_overrides": False},
                COUNTDOWNS_CHART.copy(),
            ],
            "countdowns_chart_seeded": True,
            "redemptions": [],
            "claim_outcomes": [],
            "workspace": {},
        }

    def _load_state(self):
        if not self._password or not self._state_path.exists():
            return self._default_state()
        if self._state_path.is_symlink() or not self._state_path.is_file():
            raise ValueError("Dashboard state must be a regular file")
        try:
            data = json.loads(self._state_path.read_bytes(), parse_constant=_reject_constant)
            if (not isinstance(data, dict) or not isinstance(data.get("sites"), list)
                    or not isinstance(data.get("history"), list) or not isinstance(data.get("layout"), list)):
                raise ValueError
            data["claim_outcomes"] = self._load_claim_outcomes(data.get("claim_outcomes"))
            ledger = data.setdefault("redemptions", [])
            if (not isinstance(ledger, list) or len(ledger) > MAX_LEDGER or
                    any(not isinstance(row, dict) or not isinstance(row.get("date"), str) for row in ledger) or
                    any(not isinstance(chart, dict) for chart in data["layout"])):
                raise ValueError
            if "workspace" in data:
                workspace = data["workspace"]
                if not isinstance(workspace, dict) or not workspace.keys() <= WORKSPACE_WIDGETS.keys():
                    raise ValueError
                data["workspace"] = {
                    page: _workspace_widgets(page, widgets, data["layout"])
                    for page, widgets in workspace.items()
                }
            self._validate_balance_movement(data.setdefault("balance_movement", {}))
            ids = set()
            for site in data["sites"]:
                key = site["id"]
                if not isinstance(key, str) or not SITE_ID.fullmatch(key) or key in ids:
                    raise ValueError
                ids.add(key)
                if key in self._catalog:
                    # On a catalog update, keep balances/order but refresh the verified URL/name.
                    site.update(self._catalog[key])
                else:
                    _https_url(site.get("url"))
                    _normalize_name(site.get("name"))
                if key == "funrize":
                    # Preserve a previously observed Vanish in across upgrades.
                    # A new observation replaces this legacy timestamp normally.
                    legacy_timer = site.pop("reward_expires_at", None)
                    if type(legacy_timer) in (float, int) and time.time() < legacy_timer < 4102444800:
                        site["available_at"] = int(legacy_timer)
                if MOVEMENT_ACCOUNT_BASELINE in site:
                    prior = site[MOVEMENT_ACCOUNT_BASELINE]
                    if (not isinstance(prior, dict) or set(prior) != {"cents", "at"}
                            or type(prior["cents"]) is not int
                            or not 0 <= prior["cents"] <= int(MAX_BALANCE * 100)
                            or type(prior["at"]) is not int or not 0 < prior["at"] < 4102444800):
                        raise ValueError
                    if (site.get("balance_source") != "auto" or
                            (key == NATIVE_FC_SITE and (site.get("balance_unit") != "FC" or
                                                        site.get(WHEELZ_FC_MOVEMENT_BASELINE) is not True))):
                        site.pop(MOVEMENT_ACCOUNT_BASELINE)
                # Older dashboards displayed manual overrides ahead of underlying records.
                # Promote the visible amount into the latest-observation model without
                # relabeling or rewriting earlier daily snapshots. Legacy overrides
                # had no timestamp; leave that field unknown until a fresh reading.
                for field, measure in BALANCE_FIELDS.items():
                    legacy = site.pop(f"{measure}_override", None)
                    if legacy is not None:
                        site[field] = _balance(legacy)
                        site[f"{measure}_source"] = "manual"
                        site[f"{measure}_recorded_at"] = None
                        if key == NATIVE_FC_SITE:
                            site.pop(f"{measure}_unit", None)
                        if measure == "balance":
                            site.pop(MOVEMENT_ACCOUNT_BASELINE, None)
        except (KeyError, TypeError, ValueError, RequestError):
            raise ValueError("Dashboard state is invalid; restore or move the file before starting") from None
        if not data.get("countdowns_chart_seeded"):
            layout = data["layout"]
            if len(layout) < MAX_CHARTS and not any(chart.get("type") == "countdowns" for chart in layout):
                used = {chart.get("id") for chart in layout}
                chart = COUNTDOWNS_CHART.copy()
                suffix = 1
                while chart["id"] in used:
                    suffix += 1
                    chart["id"] = f"countdowns-{suffix}"
                layout.append(chart)
            data["countdowns_chart_seeded"] = True
            self._write_state(data)
        return data

    @staticmethod
    def _validate_balance_movement(rows):
        if not isinstance(rows, dict) or len(rows) > MAX_HISTORY:
            raise ValueError
        for date, row in rows.items():
            if not LEDGER_DATE.fullmatch(date):
                raise ValueError
            dt.date.fromisoformat(date)
            if not isinstance(row, dict) or set(row) != set(MOVEMENT_MEASURES):
                raise ValueError
            if any(type(row[key]) is not int or not 0 <= row[key] <= MAX_MOVEMENT_CENTS
                   for key in MOVEMENT_MEASURES) or not row["comparisons"]:
                raise ValueError

    def balance_movement_snapshot(self, query):
        try:
            params = parse_qs(query, keep_blank_values=True, strict_parsing=True, max_num_fields=1)
        except ValueError:
            raise RequestError("Select a valid balance movement period.") from None
        if set(params) - {"period"}:
            raise RequestError("Select a valid balance movement period.")
        period = params.get("period", ["day"])[0]
        if period not in MOVEMENT_PERIODS:
            raise RequestError("Select a valid balance movement period.")
        today = dt.datetime.fromtimestamp(time.time(), self._timezone).date()
        days = MOVEMENT_PERIODS[period]
        start = today - dt.timedelta(days=days - 1)

        def summary(row):
            increases = row["increase_cents"] if row else None
            decreases = row["decrease_cents"] if row else None
            return {
                "net_cents": increases - decreases if row else None,
                "increase_cents": increases, "decrease_cents": decreases,
                "comparisons": row["comparisons"] if row else 0,
            }

        points = []
        totals = dict.fromkeys(MOVEMENT_MEASURES, 0)
        with self._lock:
            rows = self._state.get("balance_movement", {})
            for offset in range(days):
                date = (start + dt.timedelta(days=offset)).isoformat()
                day = rows.get(date)
                if day:
                    for key in MOVEMENT_MEASURES:
                        totals[key] += day[key]
                points.append({"date": date, **summary(day)})
        return {
            "period": period, "unit": "SC", "start": start.isoformat(), "end": today.isoformat(),
            "timezone": self._timezone.key, "points": points,
            "totals": summary(totals if totals["comparisons"] else None),
        }

    def _track_account_movement(self, candidate, site, value, now):
        """Compare adjacent verified account readings, never historical or manual values."""
        cents = int(Decimal(str(value)) * 100)
        previous = site.get(MOVEMENT_ACCOUNT_BASELINE)
        if previous and now < previous["at"]:
            # A host clock correction must not move this baseline backward.
            return
        if previous:
            age = now - previous["at"]
            if cents == previous["cents"] and age < MOVEMENT_DUPLICATE_WINDOW:
                return
        site[MOVEMENT_ACCOUNT_BASELINE] = {"at": now, "cents": cents}
        date = dt.datetime.fromtimestamp(now, self._timezone).date()
        first = (date - dt.timedelta(days=MAX_HISTORY - 1)).isoformat()
        rows = candidate.setdefault("balance_movement", {})
        for old in tuple(rows):
            if old < first:
                del rows[old]
        if previous is None or age > MAX_MOVEMENT_GAP:
            return
        key = date.isoformat()
        day = rows.setdefault(key, dict.fromkeys(MOVEMENT_MEASURES, 0))
        delta = cents - previous["cents"]
        updates = {
            "increase_cents": day["increase_cents"] + max(0, delta),
            "decrease_cents": day["decrease_cents"] + max(0, -delta),
            "comparisons": day["comparisons"] + 1,
        }
        if all(value <= MAX_MOVEMENT_CENTS for value in updates.values()):
            day.update(updates)
        # Also bound retention if the clock temporarily jumped forward.
        for old in sorted(rows)[:-MAX_HISTORY]:
            del rows[old]

    def _write_state(self, candidate):
        data = json.dumps(candidate, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
        _atomic_private_write(self._state_path, data + b"\n")
        self._state = candidate

    def _mutate(self, operation):
        with self._lock:
            candidate = copy.deepcopy(self._state)
            operation(candidate)
            if candidate != self._state:
                self._write_state(candidate)
                return True
            return False

    @staticmethod
    def _find_site(state, key):
        if not isinstance(key, str):
            raise RequestError("Select a dashboard site.")
        for site in state["sites"]:
            if site["id"] == key:
                return site
        raise RequestError("That site is not on the dashboard.")

    def _keys_for(self, site):
        key = site["id"]
        if key in self._credential_keys:
            keys = self._credential_keys[key]
            if keys:
                return keys
            # Catalog-only entries may store notes privately, but no integration
            # reads these credentials or signs into an unsupported site.
            digest = hashlib.sha256(key.encode()).hexdigest()[:24].upper()
            return (f"CC_REFERENCE_{digest}_LOGIN",)
        if key.startswith("custom-") and re.fullmatch(r"custom-[a-f0-9]{16}", key):
            return ("CC_CUSTOM_" + key.removeprefix("custom-").upper() + "_LOGIN",)
        return ()

    def snapshot(self):
        # Do not hold the state lock while calling the bot loop.
        config = _public_config(self._config_read())
        with self._lock:
            configured = {b.key: bool(b.value and b.value.strip())
                          for b in parse_stream(io.StringIO(_read_env(self._env_path))) if b.key}
            public_sites = []
            for site in self._state["sites"]:
                keys = self._keys_for(site)
                public_sites.append({
                    **{name: site.get(name) for name in ("id", "name", "url", "mode", "note", *DATA_FIELDS)},
                    "supported": site["id"] in self._catalog and site.get("supported", True),
                    "credential_key": keys[0] if keys else None,
                    "credentials_used_by_bot": bool(self._credential_keys.get(site["id"])),
                    "credentials_configured": bool(keys) and all(configured.get(key, False) for key in keys),
                })
            return {
                "name": self._name, "discord": {"connected": self._connected, "invite": self._invite,
                                                "discord_enabled": self._discord_enabled},
                "bot": {"state": self._bot_state}, "catalog": copy.deepcopy(list(self._catalog.values())),
                "sites": public_sites, "history": copy.deepcopy(self._state["history"]),
                "layout": copy.deepcopy(self._state["layout"]), "config": config,
                "workspace": copy.deepcopy(self._state.get("workspace", {})),
                "live_view": {"enabled": self._live_view.enabled},
                "redemption_summary": _redemption_summary(self._state["redemptions"]),
            }

    def publish(self, *, connected=None, state=None, invite=None):
        with self._lock:
            if invite is not None and not self._explicit_invite:
                self._invite = self._validated_invite(invite)
            if connected is not None:
                self._connected = bool(connected)
            if state is not None:
                if state not in BOT_STATES:
                    raise ValueError("Invalid dashboard bot state")
                self._bot_state = state

    def log_event(self, event, site=None):
        """Record an explicitly allowed app event, not a raw log line."""
        self._live_log.record(event, site)

    @staticmethod
    def _claim_timestamp(value):
        if not isinstance(value, dt.datetime) or value.tzinfo is None:
            return None
        return value.astimezone(dt.timezone.utc).isoformat(timespec="seconds")

    def _load_claim_outcomes(self, stored):
        # History is optional; malformed legacy entries cannot disable the bot.
        if not isinstance(stored, list):
            return []
        records = []
        seen = set()
        for row in reversed(stored[-MAX_CLAIM_OUTCOMES:]):
            if not isinstance(row, dict):
                continue
            message_id, site_id, status, timestamp = (
                row.get("id"), row.get("site_id"), row.get("status"), row.get("timestamp"),
            )
            if (not isinstance(message_id, str) or not CLAIM_MESSAGE_ID.fullmatch(message_id)
                    or message_id in seen or not isinstance(site_id, str) or site_id not in self._claim_labels
                    or not isinstance(status, str) or status not in STATUSES
                    or not isinstance(timestamp, str) or len(timestamp) > 32):
                continue
            try:
                utc_timestamp = self._claim_timestamp(dt.datetime.fromisoformat(timestamp))
            except (ValueError, OverflowError):
                continue
            if utc_timestamp is not None:
                records.append({"id": message_id, "site_id": site_id, "status": status, "timestamp": utc_timestamp})
                seen.add(message_id)
        return sorted(records, key=lambda row: (row["timestamp"], int(row["id"])))

    def identify_claim_outcome(self, content):
        return self._claim_parser.parse(content)

    def record_claim_outcome(self, site_id, status, message_id, timestamp):
        if (not self._password or not isinstance(site_id, str) or site_id not in self._claim_labels
                or not isinstance(status, str) or status not in STATUSES):
            return
        key = str(message_id)
        if not CLAIM_MESSAGE_ID.fullmatch(key):
            return
        utc_timestamp = self._claim_timestamp(timestamp)
        if utc_timestamp is None:
            return

        def update(candidate):
            rows = candidate["claim_outcomes"]
            if any(row["id"] == key for row in rows):
                return
            rows.append({"id": key, "site_id": site_id, "status": status, "timestamp": utc_timestamp})
            rows.sort(key=lambda row: (row["timestamp"], int(row["id"])))
            del rows[:-MAX_CLAIM_OUTCOMES]

        if self._mutate(update):
            self.log_event(STATUS_LOG_EVENT[status], site_id)

    def recent_claims_snapshot(self):
        with self._lock:
            return {
                "entries": [
                    {**entry, "site": self._claim_labels[entry["site_id"]]}
                    for entry in reversed(self._state["claim_outcomes"])
                ],
            }

    def log_snapshot(self, query):
        try:
            params = parse_qs(query, keep_blank_values=True, strict_parsing=True, max_num_fields=2)
        except ValueError:
            raise RequestError("Invalid log cursor.") from None
        if any(key not in {"after", "stream"} or len(values) != 1 for key, values in params.items()):
            raise RequestError("Invalid log cursor.")
        after = params.get("after", ["0"])[0]
        stream = params.get("stream", [None])[0]
        if not re.fullmatch(r"[0-9]{1,16}", after) or (stream is not None and not LEDGER_ID.fullmatch(stream)):
            raise RequestError("Invalid log cursor.")
        return self._live_log.snapshot(int(after), stream)

    def record_countdown(self, id, available_at, *, kind="unlock"):
        if not self._password or kind not in {"unlock", "expiry"} or (kind == "expiry" and id != "funrize"):
            return
        timestamp = None if available_at is None else _epoch_seconds(available_at)
        field = "reward_expires_at" if kind == "expiry" else "available_at"
        def update(candidate):
            try:
                site = self._find_site(candidate, id)
            except RequestError:
                return
            if id == "funrize" and kind == "unlock":
                site.pop("reward_expires_at", None)
            previous = site.get(field)
            if isinstance(previous, (float, int)) and timestamp is not None and abs(previous - timestamp) < 3:
                return
            site[field] = timestamp
        if self._mutate(update):
            self.log_event("reward_expiry_recorded" if kind == "expiry" else "countdown_recorded", id)

    def _save_daily(self, candidate):
        date = dt.datetime.now(self._timezone).date().isoformat()
        def total(field):
            unit_key = f"{BALANCE_FIELDS[field]}_unit"
            samples = [Decimal(str(s[field])) for s in candidate["sites"]
                       if s.get(field) is not None and
                       (s["id"] != NATIVE_FC_SITE or s.get(unit_key) == "FC")]
            return float(sum(samples)) if samples else None
        row = {"date": date, "total_balance": total("recorded_balance"), "total_redeemable": total("recorded_redeemable")}
        if row["total_balance"] is not None or row["total_redeemable"] is not None:
            history = [old for old in candidate["history"] if old["date"] != date]
            history.append(row)
            candidate["history"] = sorted(history, key=lambda item: item["date"])[-MAX_HISTORY:]

    def _record_balance_fields(self, site, values, source, recorded_at=None):
        if recorded_at is None:
            recorded_at = int(time.time())
        for field, value in values.items():
            measure = BALANCE_FIELDS[field]
            site[field] = value
            site[f"{measure}_recorded_at"] = recorded_at if value is not None else None
            site[f"{measure}_source"] = source if value is not None else None
            if site["id"] == NATIVE_FC_SITE:
                site[f"{measure}_unit"] = "FC" if value is not None else None

    def record_balance(self, id, balance=None, redeemable=None):
        """Save verified observations; None leaves an unobserved measure untouched."""
        if not self._password or (balance is None and redeemable is None):
            return False
        values = {field: _balance(value) for field, value in (
            ("recorded_balance", balance), ("recorded_redeemable", redeemable)
        ) if value is not None}
        accepted = False

        def record(candidate):
            nonlocal accepted
            try:
                site = self._find_site(candidate, id)
            except RequestError:
                return
            now = int(time.time())
            if "recorded_balance" in values:
                if id == NATIVE_FC_SITE:
                    if (site.get("balance_unit") != "FC" or
                            site.get(WHEELZ_FC_MOVEMENT_BASELINE) is not True):
                        site.pop(MOVEMENT_ACCOUNT_BASELINE, None)
                    site[WHEELZ_FC_MOVEMENT_BASELINE] = True
                self._track_account_movement(candidate, site, values["recorded_balance"], now)
            self._record_balance_fields(site, values, "auto", now)
            self._save_daily(candidate)
            accepted = True

        self._mutate(record)
        return accepted

    def _sites(self, body):
        action, key = body.get("action"), body.get("id")
        def update(candidate):
            sites = candidate["sites"]
            if action == "add":
                if len(sites) >= MAX_SITES:
                    raise RequestError("The dashboard site limit has been reached.")
                if isinstance(key, str) and key in self._catalog:
                    if any(site["id"] == key for site in sites):
                        raise RequestError("That site is already on the dashboard.")
                    item = self._catalog[key].copy()
                else:
                    item = {
                        "id": "custom-" + uuid.uuid4().hex[:16], "name": _normalize_name(body.get("name")),
                        "url": _https_url(body.get("url")), "supported": False, "mode": "tracker",
                    }
                    item["credential_key"] = self._keys_for(item)[0]
                sites.append(item)
                return
            if action == "reorder":
                ids = body.get("ids")
                lookup = {site["id"]: site for site in sites}
                if (not isinstance(ids, list) or len(ids) != len(lookup) or
                        not all(isinstance(site_id, str) for site_id in ids) or set(ids) != set(lookup)):
                    raise RequestError("Reorder must include every current site exactly once.")
                candidate["sites"] = [lookup[site_id] for site_id in ids]
                return
            if action not in ("remove", "move"):
                raise RequestError("Select a valid site action.")
            index = sites.index(self._find_site(candidate, key))
            if action == "remove":
                sites.pop(index)
            else:
                direction = body.get("direction")
                if direction not in ("up", "down"):
                    raise RequestError("Select a valid site direction.")
                new_index = index - 1 if direction == "up" else index + 1
                if 0 <= new_index < len(sites):
                    sites[index], sites[new_index] = sites[new_index], sites[index]
        self._mutate(update)

    def _credentials(self, body):
        action = body.get("action", "save")
        if action not in ("save", "clear"):
            raise RequestError("Select a valid credential action.")
        if action == "save":
            username = _credential_value(body.get("username"), username=True)
            password = _credential_value(body.get("password"))
        with self._lock:
            site = self._find_site(self._state, body.get("id"))
            keys = self._keys_for(site)
            if not keys:
                raise RequestError("This site does not have a dashboard-managed credential entry.")
            if action == "clear":
                values = ("",) * len(keys)
            else:
                values = (f"{username}:{password}",) if len(keys) == 1 else (username, password)
            _replace_env_keys(self._env_path, dict(zip(keys, values)))

    def _balances(self, body):
        # Accept requests from open tabs running the previous UI, but never create
        # another sticky override. Both sources write the latest observed measure.
        if body.get("action") not in ("record", "override"):
            raise RequestError("Select a valid balance action.")
        values = {field: _balance(body[measure]) for field, measure in BALANCE_FIELDS.items() if measure in body}
        if not values:
            raise RequestError("Enter or clear at least one balance.")

        def update(candidate):
            site = self._find_site(candidate, body.get("id"))
            if "recorded_balance" in values:
                site.pop(MOVEMENT_ACCOUNT_BASELINE, None)
            self._record_balance_fields(site, values, "manual")
            self._save_daily(candidate)

        if self._mutate(update):
            self.log_event("wallet_manual", body.get("id"))

    def _layout(self, body):
        layout = body.get("layout")
        if not isinstance(layout, list) or len(layout) > MAX_CHARTS:
            raise RequestError("The chart layout is invalid.")
        clean = []
        ids = set()
        for row in layout:
            if not isinstance(row, dict):
                raise RequestError("The chart layout is invalid.")
            key, kind = row.get("id"), row.get("type")
            zone, pinned = row.get("zone", "main"), row.get("pinned", False)
            include_overrides = row.get("include_overrides", False)
            if (not isinstance(key, str) or not CHART_ID.fullmatch(key) or key in ids or
                    kind not in ("balance", "redeemable", "trend", "countdowns") or zone not in ("top", "main", "bottom") or
                    type(pinned) is not bool or type(include_overrides) is not bool):
                raise RequestError("The chart layout is invalid.")
            clean.append({"id": key, "type": kind, "zone": zone, "pinned": pinned,
                          "include_overrides": include_overrides})
            ids.add(key)

        def update(candidate):
            candidate["layout"] = clean
            workspace = candidate.get("workspace", {})
            if "home" in workspace:
                # Removing a chart also removes only that chart's geometry.
                workspace["home"] = [
                    widget for widget in workspace["home"]
                    if not widget["id"].startswith("chart:") or widget["id"][6:] in ids
                ]
        self._mutate(update)

    def _workspace(self, body):
        if set(body) != {"page", "widgets"}:
            raise RequestError("The workspace layout is invalid.")
        page, widgets = body["page"], body["widgets"]
        with self._lock:
            clean = _workspace_widgets(page, widgets, self._state["layout"])
            candidate = copy.deepcopy(self._state)
            candidate.setdefault("workspace", {})[page] = clean
            was_present = self._layout_has_live_view(self._state)
            will_be_present = self._layout_has_live_view(candidate)
            turning_on = page == "home" and will_be_present and not self._live_view.enabled
            turning_off = page == "home" and was_present and not will_be_present

            if turning_on:
                try:
                    self._save_live_view_setting(True)
                except (OSError, UnicodeError, RequestError):
                    raise RequestError(
                        "Could not enable Live Browser. The dashboard settings file must be writable."
                    ) from None

            if candidate != self._state:
                self._write_state(candidate)

            if turning_off:
                # Removing the widget revokes view access even if an operator
                # made the settings file read-only after enabling Live Browser.
                self._live_view.set_enabled(False)
                try:
                    self._save_live_view_setting(False)
                except (OSError, UnicodeError, RequestError):
                    LOG.warning("Live Browser was disabled, but the dashboard settings file could not be updated.")
            elif turning_on:
                self._live_view.set_enabled(True)

    def redemption_snapshot(self):
        with self._lock:
            entries = sorted(reversed(self._state["redemptions"]), key=lambda row: row["date"], reverse=True)
            return {"entries": copy.deepcopy(entries),
                    "sites": [{"id": site["id"], "name": site["name"]} for site in self._state["sites"]]}

    def projection_snapshot(self, month):
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}", month):
            raise RequestError("Use a calendar month in YYYY-MM format.")
        try:
            first = dt.date.fromisoformat(month + "-01")
        except ValueError:
            raise RequestError("Use a valid calendar month.") from None
        totals = [None] * calendar.monthrange(first.year, first.month)[1]
        with self._lock:
            for entry in self._state["redemptions"]:
                if entry["status"] != "cleared" or entry["date"][:7] != month:
                    continue
                index = int(entry["date"][-2:]) - 1
                totals[index] = (totals[index] or 0) + _signed_ledger_cents(entry)
        # No notes, site names, transaction rows, or balance data leave this endpoint.
        return {"month": month, "net_cents_by_day": totals}

    def _redemptions(self, body):
        action = body.get("action")
        if action not in ("add", "update", "remove"):
            raise RequestError("Select a valid ledger action.")
        entry_id = body.get("id")
        if action != "add" and (not isinstance(entry_id, str) or not LEDGER_ID.fullmatch(entry_id)):
            raise RequestError("Select a ledger entry.")
        values = _ledger_values(body) if action != "remove" else None

        def update(candidate):
            entries = candidate["redemptions"]
            if action == "add":
                if len(entries) >= MAX_LEDGER:
                    raise RequestError("The ledger has reached 3,000 entries.")
                entries.append({"id": uuid.uuid4().hex, **values})
                return
            for index, entry in enumerate(entries):
                if entry["id"] == entry_id:
                    if action == "remove":
                        entries.pop(index)
                    else:
                        entries[index] = {"id": entry_id, **values}
                    return
            raise RequestError("That ledger entry no longer exists.")

        self._mutate(update)
        return self.redemption_snapshot()

    def _dispatch(self, path, body, after_reply=None):
        if path == "/api/teach":
            try:
                return teach_store_for(self._state_path).apply(body)
            except ValueError as error:
                raise RequestError(str(error)) from None
        if path == "/api/font-library":
            if set(body) != {"id"}:
                raise RequestError("Choose one font from the library.")
            try:
                install_font(self._state_path.parent, body["id"])
            except FontLibraryError as error:
                raise RequestError(str(error)) from None
            return {"installed": body["id"]}
        if path == "/api/update":
            try:
                return queue_update(self._state_path.parent, body)
            except UpdateRequestError as error:
                raise RequestError(str(error)) from None
        if path == "/api/redemptions":
            return self._redemptions(body)
        if path == "/api/sites":
            self._sites(body)
        if path == "/api/credentials":
            self._credentials(body)
        if path == "/api/balance":
            self._balances(body)
        if path == "/api/layout":
            self._layout(body)
        if path == "/api/workspace":
            self._workspace(body)
        if path == "/api/control":
            action = body.get("action")
            if not isinstance(action, str) or action not in CONTROL:
                raise RequestError("Select Start, Pause, Stop or Restart.")
            if action == "restart" and set(body) != {"action"}:
                raise RequestError("Restart takes no additional options.")
            with self._action_lock:
                try:
                    if action == "restart":
                        if after_reply is None:
                            raise ValueError("The scheduler did not confirm the action. Check its status.")
                        # Treat an authorized restart as a receipt, not an HTTP retry.
                        # Reserve it only after constructing a valid response.
                        snapshot = self.snapshot()
                        complete = self._request_control(action)
                        after_reply.append(complete)
                        return snapshot
                    self._request_control(action)
                except ValueError as error:
                    label = str(error)
                    raise ControlError(label if label in _CONTROL_ERRORS else
                                       "The scheduler could not run that action. Check its status.") from None
        if path == "/api/config":
            with self._action_lock:
                current = _public_config(self._config_read())
                submitted = _config_submission(body.get("config"), current)
                try:
                    self._config_write(submitted)
                except ValueError:
                    raise RequestError("The bot rejected the settings. Reload and try again.") from None
        return self.snapshot()

    def start(self):
        """Start an optional background HTTP server; the caller keeps the bot loop."""
        if not self._password:
            return False
        if len(self._password) < 16 or not self._password.isprintable():
            raise ValueError("Set DASHBOARD_PASSWORD to at least 16 printable characters")
        if not self._username or not self._username.isprintable() or ":" in self._username:
            raise ValueError("Set DASHBOARD_USERNAME to a nonempty name without colons")
        if self._server is None:
            self._server = ThreadingHTTPServer((self._host, self._port), self._handler_class())
            self._thread = threading.Thread(target=self._server.serve_forever, name="dashboard-http", daemon=True)
            self._thread.start()
            self.log_event("dashboard_started")
        return True

    def stop(self):
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._thread.join(timeout=2)
            self._server = self._thread = None

    def _handler_class(self):
        dashboard = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "CasinoClaimDashboard/1"
            sys_version = ""

            def setup(self):
                self.request.settimeout(10)
                super().setup()

            def log_message(self, *_args):
                # No paths, credentials, authorization headers or payloads in the logs.
                pass

            def send_error(self, code, message=None, explain=None):
                self._json(code, {"error": "Request could not be handled."})

            def _reply(self, code, payload, kind, *, challenge=False, head=False):
                self.send_response(code)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(payload)))
                self.send_header("Cache-Control", "no-store, private, max-age=0")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Referrer-Policy", "same-origin")
                self.send_header("X-Frame-Options", "DENY")
                if kind == "image/jpeg":
                    self.send_header("Cross-Origin-Resource-Policy", "same-origin")
                self.send_header("Content-Security-Policy", CSP)
                if dashboard._origin.startswith("https:"):
                    self.send_header("Strict-Transport-Security", "max-age=31536000")
                if challenge:
                    self.send_header("WWW-Authenticate", 'Basic realm="CasinoClaim dashboard", charset="UTF-8"')
                self.end_headers()
                if not head and self.command != "HEAD":
                    self.wfile.write(payload)

            def _json(self, code, payload, *, challenge=False):
                data = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
                self._reply(code, data, "application/json; charset=utf-8", challenge=challenge)

            def _gate(self):
                if (self.headers.get("Host") or "").lower() != dashboard._expected_host:
                    self._json(403, {"error": "Host is not configured for this dashboard."})
                    return False
                auth = self.headers.get("Authorization", "").split(None, 1)
                verified = False
                if len(auth) == 2 and auth[0].lower() == "basic" and len(auth[1]) <= 4096:
                    try:
                        # Basic auth sends credentials on every request. Compare
                        # directly with the configured secret, without keeping
                        # a separate, fast password hash on the server.
                        supplied = base64.b64decode(auth[1], validate=True)
                        expected = f"{dashboard._username}:{dashboard._password}".encode("utf-8")
                        verified = hmac.compare_digest(expected, supplied)
                    except (ValueError, binascii.Error):
                        pass
                if not verified:
                    self._json(401, {"error": "Sign in to CasinoClaim."}, challenge=True)
                return verified

            def do_HEAD(self):
                return self.do_GET()

            def do_GET(self):
                try:
                    if not self._gate():
                        return
                    if self.path == "/api/state":
                        self._json(200, dashboard.snapshot())
                    elif self.path == "/api/teach":
                        if not _live_view_from_dashboard(self.headers, dashboard._origin):
                            self._json(403, {"error": "Request did not originate from this dashboard."})
                        else:
                            self._json(200, teach_store_for(dashboard._state_path).snapshot())
                    elif self.path.startswith("/api/teach/visual?"):
                        if not _live_view_from_dashboard(self.headers, dashboard._origin):
                            self._json(403, {"error": "Request did not originate from this dashboard."})
                        elif self.command != "GET":
                            self._json(405, {"error": "Teach screenshots require GET."})
                        else:
                            match = re.fullmatch(r"/api/teach/visual\?capture_id=([a-f0-9]{32})", self.path)
                            image = (teach_store_for(dashboard._state_path).visual(match[1]) if match else None)
                            if image is None:
                                self._json(404, {"error": "This screenshot is not available."})
                            else:
                                self._reply(200, image, "image/jpeg")
                    elif self.path == "/api/font-library":
                        self._json(200, catalog_payload())
                    elif font_slug := parse_font_path(self.path):
                        font = read_cached_font(dashboard._state_path.parent, font_slug)
                        if font is None:
                            self._json(404, {"error": "Install this font from Appearance settings first."})
                        else:
                            self._reply(200, font, "font/woff2")
                    elif self.path == "/api/recent-claims":
                        self._json(200, dashboard.recent_claims_snapshot())
                    elif self.path == "/api/live-view/frame":
                        if not _live_view_from_dashboard(self.headers, dashboard._origin):
                            self._json(403, {"error": "Request did not originate from this dashboard."})
                        elif self.command != "GET":
                            self._json(405, {"error": "Live frames require GET."})
                        elif not dashboard._live_view.enabled:
                            self._json(404, {"error": "Live view is disabled on this host."})
                        elif (frame := dashboard._live_view.frame()) is None:
                            if not dashboard._live_view.enabled:
                                self._json(404, {"error": "Live view is disabled on this host."})
                            else:
                                self._json(503, {"error": "The bot display is not ready. Retrying is safe."})
                        else:
                            self._reply(200, frame, "image/jpeg")
                    elif self.path in ("/api/performance", "/api/public-feeds"):
                        if (self.headers.get("Origin", dashboard._origin) != dashboard._origin or
                                self.headers.get("Sec-Fetch-Site") not in (None, "same-origin", "none")):
                            self._json(403, {"error": "Request did not originate from this dashboard."})
                        else:
                            sample = dashboard._performance.snapshot() if self.path == "/api/performance" else public_feed_state()
                            self._json(200, sample)
                    elif self.path == "/api/logs" or self.path.startswith("/api/logs?"):
                        try:
                            self._json(200, dashboard.log_snapshot(self.path.partition("?")[2]))
                        except RequestError as error:
                            self._json(400, {"error": str(error)})
                    elif self.path == "/api/update":
                        self._json(200, update_status(dashboard._state_path.parent))
                    elif self.path == "/api/redemptions":
                        self._json(200, dashboard.redemption_snapshot())
                    elif self.path == "/api/balance-movement" or self.path.startswith("/api/balance-movement?"):
                        try:
                            self._json(200, dashboard.balance_movement_snapshot(self.path.partition("?")[2]))
                        except RequestError as error:
                            self._json(400, {"error": str(error)})
                    elif self.path.startswith("/api/projection?month="):
                        try:
                            self._json(200, dashboard.projection_snapshot(self.path.split("=", 1)[1]))
                        except RequestError as error:
                            self._json(400, {"error": str(error)})
                    elif self.path in STATIC:
                        name, kind = STATIC[self.path]
                        self._reply(200, (STATIC_DIR / name).read_bytes(), kind)
                    else:
                        self._json(404, {"error": "Not found."})
                except (BrokenPipeError, ConnectionResetError):
                    pass
                except Exception:
                    LOG.error("Dashboard could not read requested data")
                    self._json(500, {"error": "Dashboard could not load. Check the bot log."})

            def do_POST(self):
                try:
                    if not self._gate():
                        return
                    if (self.headers.get("Origin") != dashboard._origin or
                            self.headers.get("X-Dashboard-Request") != "1"):
                        self._json(403, {"error": "Request did not originate from this dashboard."})
                        return
                    if self.path not in MUTATIONS:
                        self._json(404, {"error": "Not found."})
                        return
                    if self.headers.get_content_type() != "application/json" or self.headers.get("Transfer-Encoding"):
                        self._json(415, {"error": "Expected JSON."})
                        return
                    lengths = self.headers.get_all("Content-Length", [])
                    size_header = lengths[0] if len(lengths) == 1 else ""
                    size = int(size_header) if size_header.isascii() and size_header.isdecimal() and len(size_header) <= 8 else -1
                    if size > MAX_BODY:
                        self._json(413, {"error": "Request was too large."})
                        return
                    if size < 1:
                        raise RequestError("Expected a JSON request body.")
                    try:
                        raw = self.rfile.read(size)
                        if len(raw) != size:
                            raise ValueError
                        body = json.loads(raw, parse_constant=_reject_constant)
                    except (UnicodeError, ValueError, RecursionError):
                        raise RequestError("Expected a JSON request body.") from None
                    if not isinstance(body, dict):
                        raise RequestError("Expected a JSON request body.")
                    after_reply = []
                    try:
                        self._json(200, dashboard._dispatch(self.path, body, after_reply))
                        self.wfile.flush()
                    finally:
                        # A client disconnect must not strand an accepted reservation.
                        for complete in after_reply:
                            complete()
                except ControlError as error:
                    self._json(409, {"error": str(error)})
                except RequestError as error:
                    self._json(400, {"error": str(error)})
                except (BrokenPipeError, ConnectionResetError, TimeoutError):
                    pass
                except Exception:
                    LOG.error("Dashboard request failed")
                    self._json(500, {"error": "Dashboard could not apply that change. Check the bot log."})

        return Handler
