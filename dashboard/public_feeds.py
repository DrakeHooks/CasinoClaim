"""Read-only public feeds for the dashboard. No account or promo interactions."""

import copy
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
import http.client
import ipaddress
import json
import re
import socket
import ssl
import threading
import time
from urllib.parse import urlsplit, urlunsplit
from xml.etree import ElementTree


MAX_BYTES = 512 * 1024
REQUEST_TIMEOUT = 5
REFRESH_SECONDS = 15 * 60
RETRY_SECONDS = 120
ANNOUNCEMENT_AGE = 14 * 24 * 60 * 60
USER_AGENT = "CasinoClaimDashboard/1.0 (+https://github.com/DrakeHooks/CasinoClaim)"


@dataclass(frozen=True)
class Source:
    name: str
    url: str
    format: str
    link_pattern: str


SOURCES = (
    Source("The Sweeps Report · Casimo", "https://casimo.org/sweeps-report/rss.xml", "rss",
           r"/sweeps-report/\d{4}-w\d{2}/?"),
    # The official sites expose public post feeds via the WordPress API.
    # Their /feed paths are not public RSS feeds. No authenticated endpoints.
    Source("RealPrize Blog",
           "https://blog.realprize.com/wp-json/wp/v2/posts?per_page=12&_fields=date_gmt,link,title,excerpt",
           "operator-json", r"/[a-z0-9]+(?:-[a-z0-9]+)*/"),
    Source("Lone Star Casino Blog",
           "https://blog.lonestarcasino.com/wp-json/wp/v2/posts?per_page=12&_fields=date_gmt,link,title,excerpt",
           "operator-json", r"/[a-z0-9]+(?:-[a-z0-9]+)*/"),
)

# Official instructions, not a feed of active or approved offers.
GUIDES = (
    ("RealPrize daily bonus and free Gold Coin wheel",
     "https://blog.realprize.com/how-realprize-daily-challenges-work/",
     "RealPrize", "The official guide describes the daily login reward and the separate free Gold Coin wheel."),
    ("Yay Casino free daily login bonus",
     "https://support.yaycasino.com/portal/en/kb/articles/yay-how-to-get-free-bonus-coins",
     "Yay Casino Support", "The operator documents a free daily login bonus. Check the current account and location terms."),
    ("Spree daily login rewards",
     "https://support.spree.com/hc/en-us/articles/17908731792018-How-do-you-get-Sweeps-Coins",
     "Spree Help Center", "The operator lists a free daily login reward. See the Daily Login Rewards section, not the purchase options."),
    ("Lone Star Casino daily bonus rules",
     "https://lonestarcasino.com/pages/ssr",
     "Lone Star Casino", "The official rules document a daily login bonus and eligibility requirements."),
    ("Sportzino daily login bonus",
     "https://sportzino.com/promotions/promo/daily-login-bonus",
     "Sportzino", "The official promotion lists a daily login reward. Check its eligibility terms."),
)


class _TextOnly(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden_depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "template"):
            self.hidden_depth += 1
        elif not self.hidden_depth and tag in ("p", "br", "li", "div", "h1", "h2", "h3"):
            self.parts.append(" ")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "template") and self.hidden_depth:
            self.hidden_depth -= 1
        elif not self.hidden_depth and tag in ("p", "li", "div"):
            self.parts.append(" ")

    def handle_data(self, data):
        if not self.hidden_depth:
            self.parts.append(data)


def _plain(value, limit):
    if not isinstance(value, str):
        return ""
    parser = _TextOnly()
    parser.feed(value[:8192])
    parser.close()
    cleaned = " ".join("".join(parser.parts).split())
    cleaned = "".join(c for c in cleaned if c.isprintable())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[:limit - 1].rstrip() + "…"


def _safe_link(value, source):
    if not isinstance(value, str) or len(value) > 2048 or any(not c.isprintable() for c in value):
        return None
    try:
        link = urlsplit(value)
        host = urlsplit(source.url).hostname
        if (link.scheme != "https" or link.netloc != host or
                not re.fullmatch(source.link_pattern, link.path)):
            return None
        return urlunsplit(("https", host, link.path, "", ""))
    except ValueError:
        return None


def _public_addresses(host):
    addresses = []
    for family, _, _, _, addr in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM):
        if family not in (socket.AF_INET, socket.AF_INET6):
            continue
        address = ipaddress.ip_address(addr[0])
        if (not address.is_global or address.is_multicast or address.is_reserved or
                address.is_loopback or address.is_unspecified or
                getattr(address, "ipv4_mapped", None) is not None):
            raise ValueError("nonpublic DNS answer")
        if str(address) not in addresses:
            addresses.append(str(address))
    if not addresses:
        raise OSError("no public address")
    return addresses


class _PinnedHTTPS(http.client.HTTPSConnection):
    """Connect to an already-vetted IP but verify the publisher's TLS name."""

    def __init__(self, host, ip):
        super().__init__(host, timeout=REQUEST_TIMEOUT, context=ssl.create_default_context())
        self._feed_ip = ip

    def connect(self):
        raw = socket.create_connection((self._feed_ip, self.port), self.timeout)
        try:
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
        except Exception:
            raw.close()
            raise


def _fetch(source):
    if source not in SOURCES:
        raise ValueError("source is not allowlisted")
    parts = urlsplit(source.url)
    if parts.scheme != "https" or not parts.hostname or parts.hostname != parts.netloc:
        raise ValueError("invalid feed endpoint")
    # Prefer IPv4 on hosts with DNS AAAA records but no IPv6 uplink.
    addresses = sorted(_public_addresses(parts.hostname), key=lambda addr: ":" in addr)
    # One bounded attempt. No redirects, cookies, origin login, or configured URLs.
    connection = _PinnedHTTPS(parts.hostname, addresses[0])
    try:
        path = parts.path + ("?" + parts.query if parts.query else "")
        accept = "application/json" if source.format == "operator-json" else "application/rss+xml, application/atom+xml, application/xml, text/xml"
        connection.request("GET", path, headers={
            "User-Agent": USER_AGENT,
            "Accept": accept,
            "Accept-Encoding": "identity",
        })
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError("feed was unavailable")
        encoding = response.getheader("Content-Encoding", "identity").strip().lower()
        if encoding != "identity":
            raise ValueError("unsupported feed encoding")
        ctype = response.getheader("Content-Type", "").split(";", 1)[0].strip().lower()
        allowed = ("application/json",) if source.format == "operator-json" else (
            "application/rss+xml", "application/atom+xml", "application/xml", "text/xml",
        )
        if ctype not in allowed:
            raise ValueError("unexpected feed content type")
        length = response.getheader("Content-Length")
        if length is not None and (not length.isdecimal() or int(length) > MAX_BYTES):
            raise ValueError("feed exceeds size limit")
        blocks = []
        size = 0
        deadline = time.monotonic() + REQUEST_TIMEOUT
        while size <= MAX_BYTES and time.monotonic() < deadline:
            chunk = response.read1(min(32768, MAX_BYTES + 1 - size))
            if not chunk:
                return b"".join(blocks)
            blocks.append(chunk)
            size += len(chunk)
        raise ValueError("feed exceeds time or size limit")
    finally:
        connection.close()


def _date(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 96:
        return None
    try:
        try:
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            parsed = parsedate_to_datetime(value)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        stamp = int(parsed.timestamp())
        return stamp if stamp > 0 else None
    except (OSError, OverflowError, TypeError, ValueError):
        return None


def _item(title, url, published, summary, source, kind):
    title = _plain(title, 180)
    url = _safe_link(url, source)
    if not title or not url:
        return None
    return {
        "title": title, "url": url, "source": source.name, "published_at": _date(published),
        "summary": _plain(summary, 240), "kind": kind,
    }


def _tag(elem):
    return elem.tag.rsplit("}", 1)[-1]


def _child(node, *names):
    for name in names:
        for child in node:
            if _tag(child) == name:
                return "".join(child.itertext()) or child.attrib.get("href", "")
    return ""


def _parse_rss(data, source):
    # Use only bounded UTF-8 data; do not accept declarations that define or
    # reference entities (including encodings that can disguise the declaration).
    raw = data.decode("utf-8-sig")
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)\b", raw, re.I) or "\0" in raw:
        raise ValueError("unsafe feed XML")
    root = ElementTree.fromstring(raw)
    if _tag(root) not in ("rss", "feed", "RDF"):
        raise ValueError("not an RSS or Atom feed")
    items = []
    for entry in root.iter():
        if _tag(entry) not in ("item", "entry"):
            continue
        result = _item(
            _child(entry, "title"), _child(entry, "link"), _child(entry, "pubDate", "published", "updated", "date"),
            _child(entry, "description", "summary"), source, "news",
        )
        if result:
            items.append(result)
        if len(items) >= 20:
            break
    return items


_FREE_REWARD = re.compile(
    r"\b(?:free (?:daily )?(?:gold coins?|sweeps? coins?|bonus coins?|spins?)|"
    r"(?:spin|coin|no[- ]purchase) giveaway|daily (?:free reward|login bonus))\b",
    re.I,
)
_NO_PURCHASE = re.compile(r"\b(?:no purchase (?:is )?(?:necessary|required)|without (?:a )?purchase)\b", re.I)
_NO_PLAY = re.compile(r"\b(?:no (?:wagering|playthrough|play) (?:is )?(?:necessary|required)|"
                     r"without (?:wagering|playthrough|playing))\b", re.I)
_NO_COST_OR_PLAY = re.compile(
    r"\bno purchase (?:or|and) (?:wagering|playthrough|play) (?:is )?(?:necessary|required)\b",
    re.I,
)
_PAID_OR_PLAY = re.compile(
    r"\b(?:deposit|spend|pay|purchase|buy|wager|playthrough|bet|stake|cash entry|coin package|"
    r"paid|odds boost|promo code|tournament|vip tier|jackpot|casino review|sportsbook|expired|sold out)\b|\$\s*\d",
    re.I,
)
_DIGEST = re.compile(r"\b(?:how\s+to|guide|explained|ways to|what is)\b", re.I)


def _parse_operator(data, source):
    payload = json.loads(data)
    if not isinstance(payload, list):
        raise ValueError("unexpected operator feed")
    items = []
    for record in payload[:30]:
        if not isinstance(record, dict):
            continue
        title = record.get("title")
        excerpt = record.get("excerpt")
        if not isinstance(title, dict) or not isinstance(excerpt, dict):
            continue
        title = _plain(title.get("rendered"), 180)
        summary = _plain(excerpt.get("rendered"), 2000)
        combined = f"{title} {summary}"
        combined_terms = _NO_COST_OR_PLAY.search(combined)
        if not (_FREE_REWARD.search(title) and (combined_terms or
                (_NO_PURCHASE.search(combined) and _NO_PLAY.search(combined)))):
            continue
        remaining = _NO_PLAY.sub("", _NO_PURCHASE.sub("", _NO_COST_OR_PLAY.sub("", combined)))
        if _PAID_OR_PLAY.search(remaining) or _DIGEST.search(title):
            continue
        result = _item(title, record.get("link"), record.get("date_gmt"), summary, source, "announcement")
        if result and result["published_at"]:
            items.append(result)
    return items


def _parse(data, source):
    if not isinstance(data, bytes) or len(data) > MAX_BYTES:
        raise ValueError("invalid feed bytes")
    return _parse_operator(data, source) if source.format == "operator-json" else _parse_rss(data, source)


class PublicFeedCache:
    """Single background refresh; dated last-good entries survive upstream failure."""

    def __init__(self, *, fetch=None, now=None, sources=SOURCES, guides=GUIDES):
        self._fetch = fetch or _fetch
        self._now = now or time.time
        self._sources = sources
        self._guides = tuple(
            {"title": title, "url": url, "source": source, "published_at": None, "summary": summary,
             "kind": "guide"}
            for title, url, source, summary in guides
        )
        self._lock = threading.Lock()
        self._rows = {}
        self._source_state = {}
        self._updated_at = None
        self._next_refresh = 0
        self._refreshing = False

    def _refresh(self):
        any_failure = False
        try:
            for source in self._sources:
                try:
                    records = _parse(self._fetch(source), source)
                except (OSError, ValueError, RecursionError, http.client.HTTPException, ElementTree.ParseError):
                    with self._lock:
                        self._source_state[source] = "stale" if source in self._rows else "unavailable"
                    any_failure = True
                    continue
                with self._lock:
                    self._rows[source] = records
                    self._source_state[source] = "ready"
                    self._updated_at = int(self._now())
        finally:
            with self._lock:
                self._refreshing = False
                self._next_refresh = self._now() + (RETRY_SECONDS if any_failure else REFRESH_SECONDS)

    def snapshot(self):
        with self._lock:
            now = self._now()
            if now >= self._next_refresh and not self._refreshing:
                self._refreshing = True
                thread = threading.Thread(target=self._refresh, name="dashboard-public-feeds", daemon=True)
                try:
                    thread.start()
                except RuntimeError:
                    self._refreshing = False
                    self._next_refresh = now + RETRY_SECONDS

            news, freebies = {}, {}
            for source in self._sources:
                for item in self._rows.get(source, ()):
                    if item["kind"] == "news":
                        news.setdefault(item["url"], item)
                    elif now - ANNOUNCEMENT_AGE <= item["published_at"] <= now + 60:
                        freebies.setdefault(item["url"], item)
            newest = lambda items: sorted(items, key=lambda item: item["published_at"] or 0, reverse=True)
            sources = [
                {"name": source.name, "url": source.url, "state": self._source_state.get(source, "pending")}
                for source in self._sources
            ]
            return copy.deepcopy({
                "news": newest(news.values())[:10],
                "freebies": newest(freebies.values())[:8] + list(self._guides),
                "sources": sources,
                "updated_at": self._updated_at,
                "refreshing": self._refreshing,
            })


_CACHE = PublicFeedCache()


def public_feed_state():
    return _CACHE.snapshot()
