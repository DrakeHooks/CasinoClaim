#!/usr/bin/env python3
"""Create one age-encrypted .env backup on the host, never in the bot."""

import argparse
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tempfile


_MAX_ENV_BYTES = 256 * 1024
_AGE_MAGIC = b"age-encryption.org/v1\n"
_RECIPIENT = re.compile(r"age1[023456789acdefghjklmnpqrstuvwxyz]{58}\Z")


class BackupError(Exception):
    pass


def backup(source, destination, recipient):
    if not _RECIPIENT.fullmatch(recipient):
        raise BackupError("Supply a native age public recipient (age1…), not a private key.")
    if destination.suffix != ".age":
        raise BackupError("The backup destination must end in .age.")
    if os.path.lexists(destination):
        raise BackupError("The backup path already exists; choose a new filename.")
    age = shutil.which("age")
    if not age:
        raise BackupError("Install age on the host before making a backup.")

    temporary = None
    try:
        fd = os.open(source, os.O_RDONLY | os.O_NONBLOCK | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(fd, "rb") as plaintext:
            info = os.fstat(plaintext.fileno())
            if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= _MAX_ENV_BYTES:
                raise BackupError("The source must be a nonempty regular .env file no larger than 256 KiB.")
            # The suggested source is updated by atomic rename, so this open
            # descriptor captures one complete version. No plaintext temp file.
            with tempfile.NamedTemporaryFile(mode="w+b", prefix=".casinoclaim-age-",
                                             dir=destination.parent, delete=False) as encrypted:
                temporary = Path(encrypted.name)
                result = subprocess.run(
                    [age, "--encrypt", "--recipient", recipient], stdin=plaintext,
                    stdout=encrypted, stderr=subprocess.DEVNULL, timeout=20, check=False,
                )
                encrypted.seek(0)
                if result.returncode or encrypted.read(len(_AGE_MAGIC)) != _AGE_MAGIC:
                    raise BackupError("age could not produce an encrypted backup. Check the recipient and source.")
                os.fsync(encrypted.fileno())
            # An atomic no-overwrite publication, including a racing creation
            # or symlink at the destination. The file was created mode 0600.
            os.link(temporary, destination)
    except FileExistsError:
        raise BackupError("The backup path already exists; choose a new filename.") from None
    except (OSError, subprocess.TimeoutExpired):
        raise BackupError("Could not finish the encrypted backup. Check paths, permissions, and age.") from None
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--source", required=True, type=Path, help="the runtime .env file to back up")
    cli.add_argument("--output", required=True, type=Path, help="new .age file in a private backup directory")
    cli.add_argument("--recipient", required=True, help="native age public key; keep the private key off-host")
    args = cli.parse_args()
    try:
        backup(args.source, args.output, args.recipient)
    except BackupError as error:
        cli.exit(1, f"Backup not saved: {error}\n")
    print("Encrypted credential backup saved.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
