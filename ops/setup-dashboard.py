#!/usr/bin/env python3
"""Initialize a fresh private CasinoClaim dashboard locally, without Discord."""

import getpass
import os
from pathlib import Path
import re
import stat
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
ORIGIN = "http://127.0.0.1:8787"
COMMAND = "docker compose -f docker-compose.yml -f docker-compose.dashboard.yml up -d --no-deps casino-bot"
SAFE_PASSWORD = re.compile(r"[A-Za-z0-9._~-]{20,128}")


def create_settings(root, read_password=getpass.getpass):
    target_dir = root / "dashboard-secrets"
    target = target_dir / ".env"
    if os.path.lexists(target) or os.path.lexists(root / ".env"):
        raise ValueError("An environment file already exists. Nothing was changed. Use the existing-install guide.")
    if os.path.lexists(target_dir):
        current = target_dir.lstat()
        if not stat.S_ISDIR(current.st_mode) or current.st_mode & 0o077 or current.st_uid != os.getuid():
            raise ValueError("The dashboard-secrets directory must be a private directory owned by you (mode 0700).")
    password = read_password("Dashboard password (20–128 letters, numbers or ._~-): ")
    if SAFE_PASSWORD.fullmatch(password) is None:
        raise ValueError("Use a unique password within the character set shown. No files were changed.")
    if read_password("Confirm dashboard password: ") != password:
        raise ValueError("Passwords did not match. No files were changed.")
    target_dir.mkdir(mode=0o700, exist_ok=True)
    # Link a complete 0600 file without ever replacing an existing environment.
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=target_dir, prefix=".setup-") as file:
        file.write("DASHBOARD_USERNAME=admin\n")
        file.write(f"DASHBOARD_PASSWORD={password}\n")
        file.write(f"DASHBOARD_ORIGIN={ORIGIN}\n")
        file.flush()
        os.fsync(file.fileno())
        os.link(file.name, target)
    return target


def main():
    if not sys.stdin.isatty():
        print("Run this setup helper in an interactive terminal on the bot host.", file=sys.stderr)
        return 1
    print("Set up a private, dashboard-only CasinoClaim install. Discord is optional.")
    try:
        create_settings(ROOT)
    except (EOFError, KeyboardInterrupt):
        print("\nSetup canceled.", file=sys.stderr)
        return 1
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    except OSError:
        print("Could not create the private settings file. No existing file was overwritten.", file=sys.stderr)
        return 1
    print("Private settings saved. From the CasinoClaim checkout, run:")
    print(COMMAND)
    print(f"Open {ORIGIN} on the host and sign in as admin. Use SSH forwarding for remote access.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
