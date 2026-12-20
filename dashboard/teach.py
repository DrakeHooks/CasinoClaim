"""Private, versioned Teach Mode storage and shadow comparisons."""
import copy
import json
import os
import queue
import stat
import sqlite3
import tempfile
import threading
import time
from pathlib import Path
from uuid import uuid4

from claim_engine import KINDS, STATES, propose_alias, replay, validate_profile, validate_rule
from claim_worker import AttemptLedger, run_evaluation
from teach_capture import SITES, safe_page


MAX_STATE = 1024 * 1024
MAX_SNAPSHOTS = 18
MAX_FIXTURES = 15
MAX_SUGGESTIONS = 8
_STORE_LOCK = threading.Lock()
_STORES = {}


def _private_write(path, data):
    raw = (json.dumps(data, ensure_ascii=True, separators=(",", ":")) + "\n").encode()
    if len(raw) > MAX_STATE:
        raise ValueError("Teach Mode storage is full. Remove an old replay case.")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise OSError("Teach Mode storage must be a regular file.")
    fd, temp = tempfile.mkstemp(prefix=".teach-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, path)
        dirfd = os.open(path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(dirfd)
        finally:
            os.close(dirfd)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def store_for(state_path):
    path = Path(state_path).absolute().with_name("teach-mode.json")
    with _STORE_LOCK:
        if path not in _STORES:
            _STORES[path] = TeachStore(path)
        return _STORES[path]


def _blank():
    return {"version": 1, "capture_enabled": False, "profiles": {},
            "observations": {}, "fixtures": {}, "suggestions": {}, "reports": {}, "history": {}}


def _load(path):
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0))
    except FileNotFoundError:
        return _blank(), None
    try:
        with os.fdopen(fd, "rb") as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                raise ValueError
            raw = f.read(MAX_STATE + 1)
        data = json.loads(raw) if len(raw) <= MAX_STATE else None
        baseline = _blank()
        if (not isinstance(data, dict) or data.get("version") != 1 or
                type(data.get("capture_enabled")) is not bool or
                any(not isinstance(data.get(k), dict) for k,v in baseline.items() if isinstance(v,dict))):
            raise ValueError
        return data, None
    except (ValueError, OSError, RecursionError):
        return _blank(), "Teach Mode data could not be read. Existing claims are unaffected."


def _fingerprint(element):
    return {field: element[field] for field in ("role", "label", "scope")
            if element.get(field)}


class TeachStore:
    def __init__(self, path):
        self.path = path
        self._lock = threading.RLock()
        try:
            self._data, self._error = _load(path)
        except OSError:
            self._data, self._error = _blank(), "Teach Mode data could not be opened."
        self._jobs = queue.Queue(maxsize=12)
        self._thread = None
        self._health = None

    @property
    def capture_enabled(self):
        with self._lock:
            return not self._error and self._data["capture_enabled"]

    def snapshot(self):
        with self._lock:
            data = self._data
            return copy.deepcopy({
                "mode": "shadow",
                "capture_enabled": self.capture_enabled,
                "storage_error": self._error,
                "sites": [{"id": key, "label": label} for key, (label, _) in SITES.items()],
                "profiles": data["profiles"],
                "observations": {site: [{k:v for k,v in capture.items() if k not in {"sample","previous","run"}} | {"has_previous":"previous" in capture}
                                        for capture in captures] for site,captures in data["observations"].items()},
                "fixture_counts": {site: len(v) for site, v in data["fixtures"].items()},
                "suggestions": {site: [{k:v for k,v in repair.items() if k not in {"profile","base"}}
                                       for repair in repairs] for site,repairs in data["suggestions"].items()},
                "rollback_available": {site: bool(versions) for site,versions in data["history"].items()},
                "reports": data["reports"],
            })

    def _commit(self, data):
        _private_write(self.path, data)
        self._data = data

    def enqueue(self, site, stage, observed, legacy_outcome=None, run=None):
        with self._lock:
            if not self.capture_enabled:
                return
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._consume, name="teach-shadow", daemon=True)
                self._thread.start()
            try:
                self._jobs.put_nowait((site, stage, observed, legacy_outcome, run))
            except queue.Full:
                # Observation is optional. Never queue up legacy browser work.
                return

    def _consume(self):
        while True:
            item = self._jobs.get()
            try:
                self.record(*item)
            except Exception:
                # Don't expose third-party text or impact the scheduler.
                pass
            finally:
                self._jobs.task_done()

    def record(self, site, stage, observed, legacy_outcome=None, run=None):
        with self._lock:
            if not self.capture_enabled or not safe_page(site, observed.get("url")):
                return
            history = self._data["observations"].get(site, [])
            prior = next((x for x in history if x.get("run") == run and run and x["stage"] == "before"), None)
            profile = copy.deepcopy(self._data["profiles"].get(site))
        previous = prior["sample"] if prior and stage == "after" else None
        evaluation = self._evaluate(site, profile, observed, previous)
        with self._lock:
            if not self.capture_enabled:
                return
            result = {
                **observed, "sample": observed, "id": uuid4().hex, "run": run,
                "stage": stage, "legacy_outcome": legacy_outcome,
                "observed_at": int(time.time()), "decision": evaluation.get("decision"),
                "worker_status": evaluation["status"],
                "worker_reason": evaluation.get("reason"),
            }
            if previous is not None:
                result["previous"] = previous
            data = copy.deepcopy(self._data)
            trail = data["observations"].setdefault(site, [])
            # Keep one popup capture per distinct visible layout in a run.
            if stage == "popup" and any(x.get("run") == run and x["stage"] == stage and
                                       x["sample"] == observed for x in trail):
                return
            trail.insert(0, result)
            del trail[MAX_SNAPSHOTS:]
            self._commit(data)

    def _evaluate(self, site, profile, observed, previous):
        try:
            validate_profile(profile)
        except ValueError:
            return {"status": "untrained", "decision": None, "reason": "Train the page, reward panel and claim control."}
        try:
            if self._health is None:
                self._health = AttemptLedger(self.path.with_name("teach-worker.sqlite3"))
            if self._health.backoff_remaining(site) > 0:
                return {"status": "cooldown", "decision": None, "reason": "Shadow worker will retry after its cooldown."}
            out = run_evaluation(profile, observed, previous, timeout=3.0)
            if out["status"] == "ok":
                self._health.record_success(site)
            else:
                self._health.record_failure(site)
            return out
        except (OSError, ValueError, RuntimeError, sqlite3.Error):
            return {"status": "error", "decision": None, "reason": "Shadow worker was unavailable."}

    def apply(self, body):
        with self._lock:
            if self._error:
                raise ValueError(self._error)
            data = copy.deepcopy(self._data)
            action = body.get("action")
            if action == "capture":
                if set(body) != {"action","enabled"} or type(body["enabled"]) is not bool:
                    raise ValueError("Choose whether to capture read-only observations.")
                data["capture_enabled"] = body["enabled"]
                self._commit(data)
                return {"message": "Observation capture enabled." if body["enabled"] else "Observation capture paused.",
                        "state": self.snapshot()}
            site = body.get("site")
            if not isinstance(site,str) or site not in SITES:
                raise ValueError("Choose a supported Teach Mode site.")
            observations = data["observations"].get(site, [])
            obs_id = body.get("observation_id")
            sample = next((x for x in observations if x["id"] == obs_id), None)
            profile = data["profiles"].get(site)
            fixtures = data["fixtures"].setdefault(site, [])
            if action in ("train_page", "label", "fixture", "preview"):
                if not sample or not safe_page(site, sample["url"]):
                    raise ValueError("Choose a recent observation from this site.")
                if action not in {"fixture","preview"} and sample["blocked"]:
                    raise ValueError("Access or verification screens can only be negative replay cases.")
            if action == "train_page":
                if profile and profile["url"] != sample["url"]:
                    raise ValueError("This profile already has a trained route. Its data must be reset before changing routes.")
                data["profiles"].setdefault(site, {"url": sample["url"], "rules": {}})
                message = "This exact HTTPS page is now the trained route."
            elif action == "label":
                if not profile or profile["url"] != sample["url"]:
                    raise ValueError("Train this page before labeling elements.")
                kind = body.get("role")
                if not isinstance(kind,str) or kind not in KINDS:
                    raise ValueError("Choose an available training label.")
                eid = body.get("element_id")
                e = next((element for element in sample["elements"] if element["id"] == eid), None)
                if not e:
                    raise ValueError("Choose an element from this observation.")
                rule = validate_rule(kind, _fingerprint(e))
                if kind in {"claim","dismiss"} and (e["role"] != "button" or not e.get("scope") or not e["enabled"]):
                    raise ValueError("Choose a uniquely reachable button inside a named panel.")
                if kind == "reward" and e["role"] not in {"heading","dialog","region"}:
                    raise ValueError("Choose the heading or panel that contains the free reward.")
                if kind == "claim" and not any(
                    r["label"].casefold() == e["scope"].casefold()
                    for r in profile["rules"].get("reward", [])
                ):
                    raise ValueError("Label this control's reward panel before training its claim button.")
                try:
                    canonical = validate_profile(profile)
                except ValueError:
                    canonical = None
                if canonical and any(all(str(r.get(k, "")).casefold()==v.casefold() for k,v in rule.items())
                                     for r in canonical["rules"].get(kind, [])):
                    message = "That element is already taught."
                elif canonical and fixtures:
                    proposal = propose_alias(profile, {"kind":kind, "observation":sample["sample"], "element_id":eid}, fixtures)
                    if not proposal["accepted"]:
                        raise ValueError(proposal["reason"])
                    pending = data["suggestions"].setdefault(site, [])
                    pending.insert(0, {"id":uuid4().hex, "kind":kind, "label":e["label"],
                                       "reason":proposal["reason"], "base":canonical,
                                       "profile":proposal["profile"],
                                       "cases_passed":len(proposal["replay"]["cases"])})
                    del pending[MAX_SUGGESTIONS:]
                    message = "A repair passed replay. Review it before applying it to the shadow profile."
                else:
                    records = profile["rules"].setdefault(kind, [])
                    if rule not in records:
                        if len(records) >= 12:
                            raise ValueError("This label has reached its training limit.")
                        records.append(rule)
                    if profile["rules"].get("claim") and profile["rules"].get("reward"):
                        data["profiles"][site] = validate_profile(profile)
                    message = "Label saved for shadow comparisons only."
            elif action == "fixture":
                expected = body.get("expected")
                if not isinstance(expected,dict) or not isinstance(expected.get("state"),str) or expected["state"] not in STATES:
                    raise ValueError("Choose the expected result for this observation.")
                state = expected["state"]
                ids = {e["id"] for e in sample["elements"]}
                id_keys = {"claim_id","dismiss_ids","wallet_ids"}
                if set(expected) - ({"state"} | id_keys):
                    raise ValueError("Unsupported replay expectation.")
                if state == "ready" and not _known_id(expected.get("claim_id"), ids):
                    raise ValueError("A ready case must identify the exact claim control.")
                if state == "needs_dismissal" and (not _known_list(expected.get("dismiss_ids"),ids)
                                                     or len(expected["dismiss_ids"]) != 1):
                    raise ValueError("A dismissal case must identify one exact control.")
                if state == "claimed" and "previous" not in sample:
                    raise ValueError("A claimed case needs the matching before observation.")
                for k in ("dismiss_ids","wallet_ids"):
                    if k in expected and not _known_list(expected[k], ids):
                        raise ValueError("Replay element IDs must come from this observation.")
                if "claim_id" in expected and expected["claim_id"] is not None and not _known_id(expected["claim_id"],ids):
                    raise ValueError("Replay element IDs must come from this observation.")
                if len(fixtures) >= MAX_FIXTURES and not any(f["id"]==sample["id"] for f in fixtures):
                    raise ValueError("This profile has reached its replay case limit.")
                fixtures[:] = [f for f in fixtures if f["id"] != sample["id"]]
                fixtures.append({"id":sample["id"], "observation":sample["sample"], "expected":expected,
                                 **({"previous":sample["previous"]} if "previous" in sample else {})})
                data["reports"].pop(site,None)
                message = "Replay expectation saved. No site action was taken."
            elif action == "preview":
                validate_profile(profile)
                outcome = run_evaluation(profile, sample["sample"], sample.get("previous"), timeout=3.0)
                if outcome["status"] != "ok":
                    raise ValueError(outcome["reason"])
                sample["preview"] = outcome["decision"]
                message = "Capture checked against the current rules. Nothing was clicked."
            elif action == "replay":
                if not fixtures:
                    raise ValueError("Save at least one verified replay expectation first.")
                data["reports"][site] = replay(profile, fixtures)
                message = ("All saved cases passed." if data["reports"][site]["passed"]
                           else "Some saved cases disagree with the current shadow profile.")
            elif action == "approve":
                pending = data["suggestions"].get(site, [])
                suggestion = next((s for s in pending if s["id"] == body.get("suggestion_id")), None)
                if not suggestion:
                    raise ValueError("This repair is no longer available.")
                if validate_profile(profile) != suggestion["base"]:
                    raise ValueError("The profile changed. Teach this repair again.")
                report = replay(suggestion["profile"], fixtures)
                if not report["passed"]:
                    raise ValueError("This repair no longer passes replay.")
                versions = data["history"].setdefault(site, [])
                versions.insert(0, profile)
                del versions[5:]
                data["profiles"][site] = suggestion["profile"]
                data["reports"][site] = report
                pending.remove(suggestion)
                message = "Approved for the shadow profile. Live claims are unchanged."
            elif action == "reset_profile":
                if set(body) != {"action","site","confirm"} or body.get("confirm") is not True:
                    raise ValueError("Confirm before resetting this shadow profile.")
                for key in ("profiles","fixtures","suggestions","reports","history"):
                    data[key].pop(site,None)
                message = "Shadow profile reset. Recent observations and live claims are unchanged."
            elif action == "rollback":
                versions = data["history"].get(site, [])
                if not versions:
                    raise ValueError("No approved repair to roll back.")
                data["profiles"][site] = versions.pop(0)
                data["reports"].pop(site,None)
                data["suggestions"].pop(site,None)
                message = "Previous shadow profile restored."
            else:
                raise ValueError("Choose a supported Teach Mode action.")
            self._commit(data)
            return {"message":message, "state":self.snapshot()}


def _known_id(value, ids):
    return isinstance(value,str) and value in ids


def _known_list(value, ids):
    return isinstance(value,list) and len(value)<=len(ids) and all(_known_id(i,ids) for i in value)
