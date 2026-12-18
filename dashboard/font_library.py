"""Opt-in, server-side cache for curated Google Fonts WOFF2 URLs.

Only the explicit install endpoint contacts Google. Page rendering, the
catalog itself, and cached font requests do not require internet access.
"""

import json
import os
from functools import lru_cache
from pathlib import Path
import re
import stat
import tempfile
import threading
import time
from urllib.error import URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener


_CATALOG_PATH = Path(__file__).with_name("font_catalog.json")
_SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
_UPSTREAM = re.compile(r"https://fonts\.gstatic\.com/s/[A-Za-z0-9/_-]+\.woff2")
_PATH = re.compile(r"/fonts/library/([a-z0-9][a-z0-9-]{0,63})\.woff2")
_MAX_FONT_BYTES = 192 * 1024
_FONT_TIMEOUT = 4
_CACHE_DIR = "dashboard-fonts"
_INSTALL_LOCK = threading.Lock()


class FontLibraryError(Exception):
    """A selected font is unknown, temporarily unavailable, or not cacheable."""


class _NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


@lru_cache(maxsize=1)
def _catalog():
    return {
        key: (family, category, weight, upstream)
        for key, family, category, weight, upstream in json.loads(_CATALOG_PATH.read_text(encoding="utf-8"))
        if _SLUG.fullmatch(key) and _UPSTREAM.fullmatch(upstream) and weight in ("400", "400 700")
    }


def catalog_payload():
    return {"fonts": [
        {"id": slug, "name": family, "category": category, "weight": weight}
        for slug, (family, category, weight, _) in _catalog().items()
    ]}


def parse_font_path(path):
    match = _PATH.fullmatch(path)
    return match[1] if match else None


def _is_valid_woff2(payload):
    return (48 <= len(payload) <= _MAX_FONT_BYTES and payload.startswith(b"wOF2") and
            int.from_bytes(payload[8:12], "big") == len(payload))


def _file(parent, slug):
    if not isinstance(slug, str) or slug not in _catalog():
        return None
    return Path(parent) / _CACHE_DIR / (slug + ".woff2")


def read_cached_font(parent, slug):
    file = _file(parent, slug)
    if file is None:
        return None
    try:
        # The cache may be a mounted regular directory, but not a symlink.
        if file.parent.is_symlink():
            return None
        fd = os.open(file, os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0))
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                return None
            with os.fdopen(fd, "rb", closefd=False) as stream:
                payload = stream.read(_MAX_FONT_BYTES + 1)
        finally:
            os.close(fd)
    except OSError:
        return None
    return payload if _is_valid_woff2(payload) else None


def _download(upstream):
    # No browser headers, referer, cookies, Authorization, or text leave this host.
    headers = {"Accept": "font/woff2,application/octet-stream", "User-Agent": "CasinoClaim-FontLibrary/1"}
    end = time.monotonic() + _FONT_TIMEOUT
    try:
        opener = build_opener(_NoRedirects())
        with opener.open(Request(upstream, headers=headers), timeout=_FONT_TIMEOUT) as response:
            if response.status != 200 or response.headers.get_content_type() not in ("font/woff2", "application/octet-stream"):
                raise FontLibraryError("This font is not available right now. Choose a built-in font or try again later.")
            length = response.headers.get("Content-Length")
            if length is not None and (not length.isascii() or not length.isdecimal() or
                                       len(length) > 8 or int(length) > _MAX_FONT_BYTES):
                raise FontLibraryError("This font is not available in a supported size.")
            payload = bytearray()
            while time.monotonic() < end:
                part = response.read1(min(32768, _MAX_FONT_BYTES + 1 - len(payload)))
                if not part:
                    break
                payload.extend(part)
                if len(payload) > _MAX_FONT_BYTES:
                    raise FontLibraryError("This font is not available in a supported size.")
            else:
                raise FontLibraryError("The font request timed out. Try again when the dashboard host is online.")
    except (OSError, URLError, ValueError) as error:
        raise FontLibraryError("The dashboard host could not reach Google Fonts. Built-in fonts are still available.") from error
    if not _is_valid_woff2(payload):
        raise FontLibraryError("Google Fonts did not return a supported font file.")
    return payload


def install_font(parent, slug):
    file = _file(parent, slug)
    if file is None:
        raise FontLibraryError("Choose a font from the library.")
    if read_cached_font(parent, slug) is not None:
        return
    if not _INSTALL_LOCK.acquire(blocking=False):
        raise FontLibraryError("Another font is downloading. Try again in a moment.")
    try:
        if read_cached_font(parent, slug) is not None:
            return
        payload = _download(_catalog()[slug][3])
        temp = None
        try:
            file.parent.mkdir(mode=0o700, exist_ok=True)
            if file.parent.is_symlink():
                raise OSError("Invalid font cache directory")
            with tempfile.NamedTemporaryFile(prefix=".font-", dir=file.parent, delete=False) as target:
                temp = Path(target.name)
                target.write(payload)
            os.replace(temp, file)
        except OSError as error:
            raise FontLibraryError("The dashboard host could not save the font. Built-in fonts are still available.") from error
        finally:
            if temp is not None:
                temp.unlink(missing_ok=True)
    finally:
        _INSTALL_LOCK.release()
