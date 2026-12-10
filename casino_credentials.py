"""Read managed login values at run time without reloading process settings."""

import io
import logging
import os
import stat
from pathlib import Path

from dotenv.parser import parse_stream

MAX_ENV_BYTES = 256 * 1024
LOG = logging.getLogger(__name__)


def credential_env_path():
    return Path(os.getenv("DASHBOARD_ENV_PATH", ".env"))


def _credential_snapshot(keys):
    """Read one atomic .env snapshot; don't expand literals or expose secrets."""
    env = {key: os.environ.get(key, "") for key in keys}
    try:
        path = credential_env_path()
        if path.is_symlink():
            raise OSError("Credential file must not be a symlink")
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(fd, "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                raise OSError("Not a regular credential file")
            data = stream.read(MAX_ENV_BYTES + 1)
        if len(data) > MAX_ENV_BYTES:
            raise OSError("Credential file exceeds size limit")
        saved = {binding.key: binding.value or "" for binding in
                 parse_stream(io.StringIO(data.decode("utf-8"))) if binding.key in env}
        return saved, env
    except FileNotFoundError:
        return {}, env
    except (OSError, UnicodeError):
        LOG.warning("[Credentials] Cannot read the configured .env; not using stale credentials.")
        return dict.fromkeys(keys, ""), {}


def read_login(primary, *aliases, split=()):
    """Return a combined login. An explicit empty primary disables old aliases.

    Prefer saved credentials over container startup values, and keep split
    pairs in the same snapshot. Split names are legacy fallbacks unless the
    integration uses read_login_pair as its main format.
    """
    all_keys = (primary, *aliases, *(key for pair in split for key in pair))
    saved, env = _credential_snapshot(all_keys)
    for source in (saved, env):
        if primary in source and (source is saved or source[primary]):
            return source[primary]
        for key in aliases:
            if source.get(key):
                return source[key]
        for user, password in split:
            if source is saved and (user in source or password in source):
                return f"{source[user]}:{source[password]}" if source.get(user) and source.get(password) else ""
            if source.get(user) and source.get(password):
                return f"{source[user]}:{source[password]}"
    return ""


def read_login_pair(primary, *aliases):
    """Return username and password from one snapshot for split-key sites."""
    saved, env = _credential_snapshot(tuple(key for pair in (primary, *aliases) for key in pair))
    for source in (saved, env):
        for user, password in (primary, *aliases):
            if source is saved and (user in source or password in source):
                return source.get(user, ""), source.get(password, "")
            if source.get(user) and source.get(password):
                return source[user], source[password]
    return "", ""
