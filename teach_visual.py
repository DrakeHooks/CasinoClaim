"""Local-only screenshots. Pixels and pin positions never drive actions."""
import base64
from io import BytesIO
import os
from pathlib import Path
import re
import stat
import tempfile
import time


ID = re.compile(r"[a-f0-9]{32}\Z")
TTL = 48 * 60 * 60
MAX_IMAGES = 48
MAX_JPEG = 450 * 1024
MAX_SOURCE = 8 * 1024 * 1024
MAX_PIXELS = 5_000_000

# Read-only, run on both sides of the capture. A different document, page,
# viewport, or safety state discards the image rather than mislabeling it.
PROBE = r"""
const [expected, popupOnly, paidAd] = arguments;
if (location.href !== expected || document.visibilityState === 'hidden' ||
    !document.body || !innerWidth || !innerHeight ||
    innerWidth * innerHeight * (devicePixelRatio || 1) ** 2 > 5000000) return null;
const visible = el => {
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && r.right > 0 && r.bottom > 0 &&
        r.left < innerWidth && r.top < innerHeight &&
        !el.closest('[hidden],[inert],[aria-hidden=true]') &&
        getComputedStyle(el).visibility === 'visible' &&
        (!el.checkVisibility || el.checkVisibility({opacityProperty:true,visibilityProperty:true}));
};
const restricted = 'iframe,object,embed,video,canvas,input:not([type=hidden]),textarea,[contenteditable=true],#challenge-form,[data-wager-active=true],[data-game-active=true]';
const fields = document.querySelectorAll(restricted);
if (fields.length > 250 || Array.prototype.some.call(fields,visible)) return null;
const dialog = 'dialog[open],[role=dialog],[role=alertdialog],[aria-modal=true],.modal,.popup,.rag-popup,.promo-modal,.app-dialog,[class$="-dialog"]';
const layers = document.querySelectorAll(dialog);
if (layers.length > 150) return null;
const open = Array.from(layers).filter(visible);
if (popupOnly && !open.length) return null;
const guard = /\b(?:password|verification code|sign in|log in|verify (?:your|you are)|checking your browser|access denied|captcha|payment details|payment method|credit card|checkout|order summary|confirm purchase|place (?:a|your) bet|active wager|current bet|bet amount|spin cost|per spin|paylines|auto ?spin|remaining spins|spin again|game in progress|account (?:settings|details)|identity verification|age verification|location verification|responsible (?:gaming|play)|self.exclusion)\b/i;
if (paidAd && (open.length !== 1 ||
    !/\b(?:promotion|limited[ -]time|special (?:offer|deal)|exclusive offer|offer|save today)\b/i.test(open[0].innerText||''))) return null;
const headings = [...document.querySelectorAll('h1,h2,h3,[role=heading]')].slice(0,150);
if (open.concat(headings.filter(visible)).some(el=>guard.test((el.innerText||'').slice(0,1600)))) return null;
// Capture identity data only; never serialize text to storage. Ignore
// countdown digits so an ordinary ticking timer does not discard every frame.
const title = open.map(el => (el.innerText||'').slice(0,480).replace(/\d+/g,'#')).join('\n');
let hash = 2166136261;
for (let i=0;i<title.length;i++) hash = Math.imul(hash ^ title.charCodeAt(i), 16777619);
return [performance.timeOrigin, innerWidth, innerHeight, devicePixelRatio, scrollX, scrollY, hash];
"""


def _driver(browser):
    return getattr(browser, "driver", None) or browser


def screen(browser, canonical_url, *, popup_only=False, paid_ad=False):
    """Capture without changing the page; failing checks leave text evidence intact."""
    try:
        driver = _driver(browser)
        pose = driver.execute_script(PROBE, canonical_url, popup_only, paid_ad)
        if not isinstance(pose, list) or len(pose) != 7:
            return None
        try:
            encoded = driver.get_screenshot_as_base64()
            if not isinstance(encoded, str) or len(encoded) > (MAX_SOURCE * 4 // 3) + 4:
                return None
            source = base64.b64decode(encoded, validate=True)
        except Exception:
            source = driver.get_screenshot_as_png()
        if not isinstance(source, bytes) or driver.execute_script(PROBE, canonical_url, popup_only, paid_ad) != pose:
            return None
        if not source.startswith(b"\x89PNG\r\n\x1a\n") or len(source) > MAX_SOURCE:
            return None
        from PIL import Image
        with Image.open(BytesIO(source), formats=("PNG",)) as raw:
            if not 1 <= raw.width * raw.height <= MAX_PIXELS:
                return None
            raw.thumbnail((1200, 900), Image.Resampling.LANCZOS)
            # Allocate a fresh image so neither PNG metadata nor a profile is retained.
            clean = Image.new("RGB", raw.size)
            clean.paste(raw.convert("RGB"))
            for quality in (77, 60, 42):
                result = BytesIO()
                clean.save(result, "JPEG", quality=quality, optimize=True)
                if result.tell() <= MAX_JPEG:
                    return result.getvalue()
            return None
    except Exception:
        return None


def _directory(location):
    # Do not follow a configured screenshot subdirectory symlink or serve
    # images from a directory made public by hand.
    try:
        mode = location.lstat().st_mode
        return stat.S_ISDIR(mode) and not (mode & 0o077)
    except OSError:
        return False


def _candidates(location):
    if not _directory(location):
        return []
    result = []
    try:
        for file in location.iterdir():
            if file.name.startswith(".pending-"):
                try:
                    if stat.S_ISREG(file.lstat().st_mode):
                        file.unlink()
                except OSError:
                    pass
                continue
            if file.suffix != ".jpg" or not ID.fullmatch(file.stem):
                continue
            try:
                info = file.lstat()
                if stat.S_ISREG(info.st_mode) and not (info.st_mode & 0o077):
                    result.append((info.st_mtime, file))
            except OSError:
                continue
    except OSError:
        pass
    return sorted(result, reverse=True)


def prune(location, *, clear=False, live_ids=None, now=None):
    """Enforce age and size and return the IDs still available to the viewer."""
    now = time.time() if now is None else now
    active = set()
    for mtime, file in _candidates(Path(location)):
        if not clear and 0 <= now-mtime <= TTL and len(active) < MAX_IMAGES and (
                live_ids is None or file.stem in live_ids):
            active.add(file.stem)
        else:
            try:
                file.unlink()
            except OSError:
                pass
    return active


def save(location, capture_id, data):
    if not isinstance(capture_id, str) or not ID.fullmatch(capture_id):
        return False
    if not isinstance(data, bytes) or not data.startswith(b"\xff\xd8\xff") or len(data) > MAX_JPEG:
        return False
    location = Path(location)
    try:
        location.mkdir(mode=0o700, exist_ok=True)
        if not _directory(location):
            return False
        fd, pending = tempfile.mkstemp(prefix=".pending-", dir=location)
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
            os.replace(pending, location / f"{capture_id}.jpg")
        finally:
            if os.path.exists(pending):
                os.unlink(pending)
        return True
    except OSError:
        return False


def get(location, capture_id):
    if not isinstance(capture_id, str) or not ID.fullmatch(capture_id) or not _directory(Path(location)):
        return None
    try:
        path = Path(location) / f"{capture_id}.jpg"
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_mode & 0o077 or info.st_size > MAX_JPEG or
                    not 0 <= time.time()-info.st_mtime <= TTL):
                return None
            data = stream.read(MAX_JPEG+1)
        return data if data.startswith(b"\xff\xd8\xff") and len(data) <= MAX_JPEG else None
    except OSError:
        return None
