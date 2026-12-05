"""Narrow file protocol between the authenticated dashboard and host updater."""
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import time
import uuid

REQUEST = ".casinoclaim-update-request.json"
STATUS = ".casinoclaim-update-status.json"
IMAGE = re.compile(r"sha256:[a-f0-9]{64}\Z")
BUILD = re.compile(r"testing [a-f0-9]{8}\Z")
JOB = re.compile(r"[a-f0-9]{32}\Z")
PHASES = {"idle", "checking", "ready", "current", "installing", "installed", "rolled_back", "recovery_needed", "error"}
WORKING = {"checking", "installing"}


class UpdateRequestError(ValueError):
    pass


def match(pattern, value):
    return value if isinstance(value, str) and pattern.fullmatch(value) else None


def _read_small(path):
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
        with os.fdopen(fd, "rb") as reader:
            info = os.fstat(reader.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > 4096:
                return {}
            result = json.loads(reader.read(4097))
        return result if isinstance(result, dict) else {}
    except (OSError, ValueError):
        return {}


def _occupied(path):
    try:
        path.lstat()
        return True
    except FileNotFoundError:
        return False


def update_status(folder, now=None):
    folder = Path(folder)
    now = int(time.time()) if now is None else now
    status = _read_small(folder / STATUS)
    phase = status.get("phase")
    heartbeat = status.get("heartbeat")
    if (not isinstance(phase, str) or phase not in PHASES or type(heartbeat) is not int or
            not 0 <= now - heartbeat <= (610 if phase in WORKING else 30)):
        return {"enabled": False, "phase": "offline"}
    pending = _read_small(folder / REQUEST)
    job = match(JOB, status.get("job"))
    pending_job = match(JOB, pending.get("job"))
    target = match(IMAGE, status.get("image"))
    available = match(BUILD, status.get("available"))
    if phase == "ready" and not (target and available):
        phase = "error"
    if pending_job and pending_job != job:
        phase = "queued"
        job = pending_job
    return {"enabled": True, "phase": phase, "job": job, "current": match(BUILD, status.get("current")),
            "available": available, "image": target if phase == "ready" else None}


def queue_update(folder, body):
    if not isinstance(body, dict):
        raise UpdateRequestError("Choose Check or Install.")
    action = body.get("action")
    if action == "check" and set(body) == {"action"}:
        target = None
    elif action == "install" and set(body) == {"action", "image"} and match(IMAGE, body.get("image")):
        target = body["image"]
    else:
        raise UpdateRequestError("Choose Check or Install.")
    folder = Path(folder)
    now = int(time.time())
    status = update_status(folder, now)
    final = folder / REQUEST
    if not status["enabled"]:
        raise UpdateRequestError("The optional host updater is not running.")
    if status["phase"] in WORKING | {"queued"} or _occupied(final):
        raise UpdateRequestError("An update request is already running.")
    if action == "install" and (status["phase"] != "ready" or status["image"] != target):
        raise UpdateRequestError("Check for an update again before installing.")
    job = uuid.uuid4().hex
    fd, temporary = tempfile.mkstemp(prefix=".casinoclaim-update-", dir=folder)
    try:
        with os.fdopen(fd, "w") as writer:
            json.dump({"action": action, "image": target, "job": job, "created": now}, writer)
        try:
            # Publish a complete request in one step, without overwriting a
            # job submitted simultaneously by another dashboard tab.
            os.link(temporary, final, follow_symlinks=False)
        except FileExistsError:
            raise UpdateRequestError("An update request is already running.") from None
    finally:
        os.unlink(temporary)
    return {"enabled": True, "phase": "queued", "job": job, "available": status["available"],
            "current": status["current"], "image": None}
