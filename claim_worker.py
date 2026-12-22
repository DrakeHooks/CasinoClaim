"""Bounded local claim evaluation and crash-safe future attempt bookkeeping.

The worker accepts observations, never browsers or executable client input.
The ledger does not dispatch clicks; legacy integrations are not enrolled.
"""

from contextlib import contextmanager
import json
import os
from pathlib import Path
import secrets
import sqlite3
import subprocess
import sys
import time


MAX_PAYLOAD_BYTES = 512 * 1024


def _result(status, reason="", decision=None):
    return {"status": status, "decision": decision, "reason": reason}


def run_evaluation(profile, observation, previous=None, *, timeout=5.0):
    """Evaluate one read-only observation in a process that cannot block the queue.

    A local trusted module is the only job type. Never fall back to in-process
    execution after a timeout. No raw input or child stderr is returned.
    """
    if (
        isinstance(timeout, bool) or not isinstance(timeout, (int, float))
        or not 0 < timeout <= 30
    ):
        raise ValueError("evaluation timeout must be in (0, 30] seconds")
    try:
        payload = json.dumps(
            {"profile": profile, "observation": observation, "previous": previous},
            allow_nan=False, ensure_ascii=True, separators=(",", ":"),
        ).encode("ascii")
    except (TypeError, ValueError, OverflowError, RecursionError):
        return _result("error", "Evaluation input is not valid JSON.")
    if len(payload) > MAX_PAYLOAD_BYTES:
        return _result("error", "Evaluation input exceeds the size limit.")
    try:
        # subprocess.run kills and reaps the child on timeout. The only child
        # operation is pure evaluation, with no browser or descendant process.
        completed = subprocess.run(
            [sys.executable, "-E", "-s", "-B", str(Path(__file__).resolve()), "--evaluate"],
            input=payload,
            env={k: os.environ[k] for k in ("SYSTEMROOT","WINDIR","PATH","LANG","LC_ALL") if k in os.environ},
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return _result("timeout", "Read-only evaluation exceeded its deadline.")
    except OSError:
        return _result("error", "Could not start the read-only evaluator.")
    if completed.returncode != 0 or len(completed.stdout) > MAX_PAYLOAD_BYTES:
        return _result("error", "Read-only evaluation failed.")
    try:
        decision = json.loads(completed.stdout)
        if not isinstance(decision, dict) or not isinstance(decision.get("state"), str):
            raise ValueError("decision missing state")
    except (ValueError, RecursionError):
        return _result("error", "Read-only evaluator returned an invalid decision.")
    return _result("ok", decision=decision)


def _evaluate_child():
    from claim_engine import evaluate

    data = sys.stdin.buffer.read(MAX_PAYLOAD_BYTES + 1)
    if len(data) > MAX_PAYLOAD_BYTES:
        return 1
    try:
        job = json.loads(data)
        result = evaluate(job["profile"], job["observation"], job["previous"])
        wire = json.dumps(result, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
        if len(wire) > MAX_PAYLOAD_BYTES:
            return 1
    except (ValueError, TypeError, KeyError, RecursionError):
        return 1
    sys.stdout.write(wire)
    return 0


class AttemptLedger:
    """SQLite transactions protect attempt reservation across process restarts.

    `reserve` commits before returning. Unknown attempts block even a different
    window until reconciled. A confirmed claim or unavailable state consumes a
    window. Only definite proof the action was not sent allows the window to
    be retried. A browser reconnect or elapsed time alone is not such proof.
    Callers must supply a stable, verified reward window, not a run/random ID.
    """

    _RESOLVED = {"verified_claimed", "verified_unavailable", "verified_not_sent"}

    def __init__(self, path, *, clock=time.time, initial_backoff=30, max_backoff=3600):
        self.path = Path(path)
        if not all(
            not isinstance(n, bool) and isinstance(n, (int, float))
            and 0 < n <= 86400 for n in (initial_backoff, max_backoff)
        ) or max_backoff < initial_backoff:
            raise ValueError("invalid backoff bounds")
        self._clock = clock
        self._initial_backoff = initial_backoff
        self._max_backoff = max_backoff
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Restrict permissions for a freshly created file without changing any
        # permissions inherited from a pre-existing installation.
        fd = os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600)
        os.close(fd)
        with self._transaction(write=True) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS attempts (
                profile_id TEXT NOT NULL,
                window_key TEXT NOT NULL,
                token TEXT NOT NULL,
                outcome TEXT NOT NULL,
                reserved_at REAL NOT NULL,
                updated_at REAL NOT NULL,
                witness TEXT,
                PRIMARY KEY (profile_id, window_key)
            )""")
            if "witness" not in {row["name"] for row in db.execute("PRAGMA table_info(attempts)")}:
                db.execute("ALTER TABLE attempts ADD COLUMN witness TEXT")
            db.execute("""CREATE UNIQUE INDEX IF NOT EXISTS attempts_one_pending
                ON attempts(profile_id) WHERE outcome IN ('reserved', 'uncertain')""")
            db.execute("""CREATE TABLE IF NOT EXISTS backoff (
                profile_id TEXT PRIMARY KEY,
                consecutive INTEGER NOT NULL,
                retry_at REAL NOT NULL
            )""")

    @contextmanager
    def _transaction(self, *, write=False):
        db = sqlite3.connect(self.path, timeout=5.0, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            if write:
                db.execute("PRAGMA synchronous=FULL")
                db.execute("BEGIN IMMEDIATE")
            yield db
            if write:
                db.commit()
        except BaseException:
            if write:
                db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def _key(value):
        if (
            not isinstance(value, str) or not value or len(value) > 128
            or not value.isprintable() or value != value.strip()
        ):
            raise ValueError("invalid ledger key")
        return value

    def reserve(self, profile_id, window_key, *, witness=None):
        """Reserve one attempt, or return None if locked, pending or cooling off."""
        profile_id, window_key = self._key(profile_id), self._key(window_key)
        if witness is not None:
            if not isinstance(witness, str) or len(witness.encode("utf-8")) > 16384:
                raise ValueError("invalid reservation witness")
        now = self._clock()
        token = secrets.token_urlsafe(24)
        with self._transaction(write=True) as db:
            if db.execute(
                """SELECT 1 FROM attempts WHERE profile_id = ? AND
                (outcome IN ('reserved', 'uncertain') OR
                 (window_key = ? AND outcome != 'verified_not_sent')) LIMIT 1""",
                (profile_id, window_key),
            ).fetchone():
                return None
            if db.execute(
                "SELECT 1 FROM backoff WHERE profile_id = ? AND retry_at > ?",
                (profile_id, now),
            ).fetchone():
                return None
            db.execute(
                """INSERT INTO attempts
                   (profile_id, window_key, token, outcome, reserved_at, updated_at, witness)
                   VALUES (?, ?, ?, 'reserved', ?, ?, ?)
                   ON CONFLICT(profile_id, window_key) DO UPDATE SET
                   token = excluded.token, outcome = excluded.outcome,
                   reserved_at = excluded.reserved_at, updated_at = excluded.updated_at,
                   witness = excluded.witness""",
                (profile_id, window_key, token, now, now, witness),
            )
        return token

    def finish(self, profile_id, token, outcome):
        """Record an uncertain or verified outcome for the matching pending token.

        `verified_not_sent` must never be inferred from a missing receipt.
        Superseded and completed tokens cannot change a record.
        """
        profile_id, token = self._key(profile_id), self._key(token)
        if not isinstance(outcome, str) or (outcome not in self._RESOLVED and outcome != "uncertain"):
            raise ValueError("invalid attempt outcome")
        with self._transaction(write=True) as db:
            row = db.execute(
                """UPDATE attempts SET outcome = ?, updated_at = ?,
                   witness = CASE WHEN ? = 'uncertain' THEN witness ELSE NULL END
                   WHERE profile_id = ? AND token = ?
                   AND outcome IN ('reserved', 'uncertain')""",
                (outcome, self._clock(), outcome, profile_id, token),
            )
            return row.rowcount == 1

    def pending(self, profile_id):
        """Return a pending attempt for read-only reconciliation, or None."""
        profile_id = self._key(profile_id)
        with self._transaction() as db:
            row = db.execute(
                """SELECT window_key, token, outcome, reserved_at, updated_at, witness
                FROM attempts WHERE profile_id = ?
                AND outcome IN ('reserved', 'uncertain')""",
                (profile_id,),
            ).fetchone()
            return dict(row) if row else None

    def record_failure(self, profile_id):
        """Increment per-profile backoff and return the cooldown in seconds."""
        profile_id = self._key(profile_id)
        with self._transaction(write=True) as db:
            row = db.execute(
                "SELECT consecutive FROM backoff WHERE profile_id = ?", (profile_id,),
            ).fetchone()
            count = min(row["consecutive"] + 1, 64) if row else 1
            delay = min(self._max_backoff, self._initial_backoff * (2 ** (count - 1)))
            db.execute(
                """INSERT INTO backoff VALUES (?, ?, ?)
                   ON CONFLICT(profile_id) DO UPDATE SET
                   consecutive = excluded.consecutive, retry_at = excluded.retry_at""",
                (profile_id, count, self._clock() + delay),
            )
            return delay

    def record_success(self, profile_id):
        """Reset per-profile worker backoff without resolving an attempt."""
        profile_id = self._key(profile_id)
        with self._transaction(write=True) as db:
            db.execute("DELETE FROM backoff WHERE profile_id = ?", (profile_id,))

    def backoff_remaining(self, profile_id):
        profile_id = self._key(profile_id)
        with self._transaction() as db:
            row = db.execute(
                "SELECT retry_at FROM backoff WHERE profile_id = ?", (profile_id,),
            ).fetchone()
            return max(0, row["retry_at"] - self._clock()) if row else 0


if __name__ == "__main__":
    if sys.argv[1:] != ["--evaluate"]:
        raise SystemExit(2)
    raise SystemExit(_evaluate_child())
