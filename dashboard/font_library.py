"""Opt-in, server-side cache for curated Google Fonts WOFF2 URLs.

Only the explicit install endpoint contacts Google. Page rendering, the
catalog itself, and cached font requests do not require internet access.
"""

import json
import os
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path
import re
import secrets
import stat
import threading
import time
from typing import NamedTuple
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


class _Font(NamedTuple):
    family: str
    category: str
    weight: str
    upstream: str
    filename: str


class _NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


@lru_cache(maxsize=1)
def _catalog():
    # Only the packaged catalog supplies filenames and download URLs. The
    # request ID is a lookup key and never becomes part of a filesystem path.
    return {
        key: _Font(family, category, weight, upstream, key + ".woff2")
        for key, family, category, weight, upstream in json.loads(_CATALOG_PATH.read_text(encoding="utf-8"))
        if _SLUG.fullmatch(key) and _UPSTREAM.fullmatch(upstream) and weight in ("400", "400 700")
    }


def catalog_payload():
    return {"fonts": [
        {"id": slug, "name": font.family, "category": font.category, "weight": font.weight}
        for slug, font in _catalog().items()
    ]}


def parse_font_path(path):
    match = _PATH.fullmatch(path)
    return match[1] if match else None


def _is_valid_woff2(payload):
    return (48 <= len(payload) <= _MAX_FONT_BYTES and payload.startswith(b"wOF2") and
            int.from_bytes(payload[8:12], "big") == len(payload))


def _lookup(slug):
    return _catalog().get(slug) if isinstance(slug, str) and _SLUG.fullmatch(slug) else None


@contextmanager
def _cache_directory(parent, *, create=False):
    # Keep operations anchored to the same directory even if it is renamed
    # or swapped for a symlink between opening it and publishing a font.
    if not hasattr(os, "O_DIRECTORY") or not hasattr(os, "O_NOFOLLOW") or os.open not in os.supports_dir_fd:
        raise OSError("Secure font caching requires directory descriptors")
    cache = Path(parent) / _CACHE_DIR
    if create:
        cache.mkdir(mode=0o700, exist_ok=True)
    directory = os.open(cache, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        yield directory
    finally:
        os.close(directory)


def read_cached_font(parent, slug):
    font = _lookup(slug)
    if font is None:
        return None
    try:
        with _cache_directory(parent) as directory:
            flags = os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW
            fd = os.open(font.filename, flags, dir_fd=directory)
            with os.fdopen(fd, "rb") as stream:
                if not stat.S_ISREG(os.fstat(fd).st_mode):
                    return None
                payload = stream.read(_MAX_FONT_BYTES + 1)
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


def _publish(directory, font, payload):
    temp = ".font-" + secrets.token_hex(16)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
    fd = os.open(temp, flags, 0o600, dir_fd=directory)
    try:
        with os.fdopen(fd, "wb") as target:
            target.write(payload)
        os.replace(temp, font.filename, src_dir_fd=directory, dst_dir_fd=directory)
    except BaseException:
        os.unlink(temp, dir_fd=directory)
        raise


def install_font(parent, slug):
    font = _lookup(slug)
    if font is None:
        raise FontLibraryError("Choose a font from the library.")
    if read_cached_font(parent, slug) is not None:
        return
    if not _INSTALL_LOCK.acquire(blocking=False):
        raise FontLibraryError("Another font is downloading. Try again in a moment.")
    try:
        if read_cached_font(parent, slug) is not None:
            return
        try:
            with _cache_directory(parent, create=True) as directory:
                _publish(directory, font, _download(font.upstream))
        except OSError as error:
            raise FontLibraryError("The dashboard host could not save the font. Built-in fonts are still available.") from error
    finally:
        _INSTALL_LOCK.release()
