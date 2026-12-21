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
import teach_adapter_policy
import teach_annotations
import teach_claim_fallback
import teach_visual
import teach_search
from teach_capture import SITES, _label, catalog_rows, safe_page
from teach_popup_rules import (decide as decide_popup, finish as finish_popup,
                               recover_interrupted, reserve as reserve_popup,
                               revoke as revoke_popup, rules_list, summary as popup_summary)
from teach_review import (ack_notice, classify, record_notice, resolve_covered_gap,
                          resolve_shadow_repair, snapshot_notices)


MAX_STATE = 8 * 1024 * 1024
MAX_SNAPSHOTS = 10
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
    cached = _STORES.get(path)
    if cached is not None:
        return cached
    with _STORE_LOCK:
        if path not in _STORES:
            _STORES[path] = TeachStore(path)
        return _STORES[path]


def _blank():
    return {"version": 1, "capture_enabled": False, "visual_enabled": False, "annotations": {}, "close_searches": {}, "claim_fallbacks": {}, "adapter_policy": teach_adapter_policy.initial(), "profiles": {},
            "observations": {}, "fixtures": {}, "suggestions": {}, "reports": {}, "history": {}, "review": {}, "popup_rules": {}}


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
        if isinstance(data, dict):
            data.setdefault("popup_rules", {})
            data.setdefault("visual_enabled", False)
            data.setdefault("annotations", {})
            data.setdefault("close_searches", {})
            data.setdefault("claim_fallbacks", {})
            data.setdefault("adapter_policy", teach_adapter_policy.initial(data))
        migrate_review = isinstance(data, dict) and "review" not in data
        if migrate_review:
            data["review"] = {}
        if (not isinstance(data, dict) or data.get("version") != 1 or
                not teach_adapter_policy.valid(data.get("adapter_policy")) or
                type(data.get("capture_enabled")) is not bool or type(data.get("visual_enabled")) is not bool or
                any(not isinstance(data.get(k), dict) for k,v in baseline.items() if isinstance(v,dict))):
            raise ValueError
        if migrate_review:
            for site, history in data["observations"].items():
                if site not in SITES or not isinstance(history, list):
                    continue
                for snapshot in reversed(history[:MAX_SNAPSHOTS]):
                    if not isinstance(snapshot, dict) or not snapshot.get("id"):
                        continue
                    evidence = snapshot.get("sample", snapshot)
                    if not isinstance(evidence, dict):
                        continue
                    kind = classify(evidence,
                        {"status":snapshot.get("worker_status"),"decision":snapshot.get("decision")},
                        snapshot.get("legacy_outcome"))
                    record_notice(data,site,kind,now=snapshot.get("observed_at",0),observation=snapshot,
                                  state=(snapshot.get("decision") or {}).get("state"))
        recover_interrupted(data)
        teach_search.recover(data)
        teach_claim_fallback.recover(data)
        return data, None
    except (ValueError, OSError, RecursionError, TypeError, KeyError, AttributeError):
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
        self._fallback_ledger = None
        self._transient_popup_holds = set()
        self._search_seen = {}
        self._visual_dir = self.path.with_name("teach-screenshots")
        self._visual_epoch = 0
        if not self._error:
            self._visual_ids(self._data)
            if self._data["visual_enabled"]:
                self._start_consumer()

    def _start_consumer(self):
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._consume, name="teach-shadow", daemon=True)
            self._thread.start()

    def _visual_ids(self, data):
        if self._error:
            return set()
        return teach_visual.prune(self._visual_dir, clear=not data["visual_enabled"], live_ids={
            obs["id"] for rows in data["observations"].values() for obs in rows
        })

    def visual_ticket(self):
        # No lock or I/O on the browser thread. Writes validate this
        # generation again after the job gets to the head of the queue.
        return self._visual_epoch if self.capture_enabled and self._data["visual_enabled"] else None

    def visual(self, capture_id):
        with self._lock:
            if (self._error or not self._data["visual_enabled"] or not any(
                    obs["id"] == capture_id for rows in self._data["observations"].values() for obs in rows)):
                return None
            return teach_visual.get(self._visual_dir, capture_id)

    @property
    def capture_enabled(self):
        # Commits replace the entire immutable state reference; the browser
        # can read the toggle without waiting for an unrelated fsync.
        return not self._error and self._data["capture_enabled"]

    def snapshot(self):
        with self._lock:
            data = self._data
            review = snapshot_notices(data)
            visuals = self._visual_ids(data)
            notes = teach_annotations.snapshot(data)
            active_note_ids = {note["id"] for rows in notes.values() for note in rows}
            return copy.deepcopy({
                "mode": "shadow",
                "capture_enabled": self.capture_enabled,
                "adapter_policy": data["adapter_policy"],
                "visual_enabled": data["visual_enabled"],
                "annotations": notes,
                "storage_error": self._error,
                "sites": catalog_rows(),
                "review": review,
                "review_count": sum(not item["acknowledged"] for item in review),
                "popup_decisions": rules_list(data),
                "close_searches": teach_search.public(data),
                "live_claim_fallback": teach_claim_fallback.state(data),
                "profiles": data["profiles"],
                "observations": {site: [{k:v for k,v in capture.items() if k not in {"sample","previous","run","matched_annotations","boxes","matched_elements"}}
                                         | {"has_previous":"previous" in capture, "visual": capture["id"] in visuals,
                                            "boxes": capture.get("boxes", {}) if capture["id"] in visuals else {},
                                            "can_search_close": teach_search.identity(site,capture) is not None,
                                            "dialog_title": (teach_search.identity(site,capture) or (None,None))[1],
                                            "matched_elements": {i:e for i,e in capture.get("matched_elements",{}).items()
                                                                 if i in active_note_ids},
                                            "matched_annotations":[i for i in capture.get("matched_annotations",[]) if i in active_note_ids]}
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

    def enqueue(self, site, stage, observed, legacy_outcome=None, run=None, visual=None):
        # Browser hooks must not block behind a disk write or manual replay.
        if not self._lock.acquire(blocking=False):
            return False
        try:
            if not self.capture_enabled:
                return False
            self._start_consumer()
            try:
                self._jobs.put_nowait((site, stage, observed, legacy_outcome, run, visual))
                return True
            except queue.Full:
                # Observation is optional. Never queue up legacy browser work.
                return False
        finally:
            self._lock.release()

    def note_popup(self, site, sample, run):
        try:
            popup, _ = popup_summary(site, sample)
            return self.enqueue(site, "popup_candidate", popup, run=run)
        except ValueError:
            return False

    def note_popup_outcome(self, site, sample, result):
        if result not in {"stale","unverified","not_sent"}:
            return False
        try:
            popup, key = popup_summary(site, sample)
            if result == "stale":
                # No action was sent. Preserve the stop even if the async
                # reporting queue is currently full.
                self._transient_popup_holds.add((site,key))
                self.record(site,"popup_action",popup,legacy_outcome=result)
                return True
            return self.enqueue(site, "popup_action", popup, legacy_outcome=result)
        except (ValueError,OSError):
            return False

    def teach_actions_allowed(self,site):
        return self.capture_enabled and teach_adapter_policy.allows(self._data,site)

    def popup_dispatch_allowed(self,site,decision_id,token,*,search=False):
        if not self.teach_actions_allowed(site):
            return False
        if search:
            row=self._data["close_searches"].get(decision_id)
        else:
            row=next((rule for rule in self._data["popup_rules"].get(site,{}).values()
                      if rule["id"]==decision_id),None)
        return bool(row and row["site"]==site and row["status"]=="reserved" and row.get("token")==token)

    def get_popup_rule(self, site, key):
        # Reads from the atomic in-memory snapshot; never exposes the reservation token.
        row = self._data.get("popup_rules", {}).get(site, {}).get(key)
        if not self.capture_enabled or not row:
            return None
        if (site,key) in self._transient_popup_holds:
            return {"id":row["id"],"decision":row["decision"],"status":"held"}
        return {k:v for k,v in row.items() if k not in {"token","issued_at_ns","run"}}

    def reserve_popup_action(self, site, key, decision_id, run):
        if not self._lock.acquire(blocking=False):
            return None
        try:
            if not self.teach_actions_allowed(site) or (site,key) in self._transient_popup_holds:
                return None
            data = copy.deepcopy(self._data)
            token = reserve_popup(data, site, key, decision_id, run)
            if token:
                self._commit(data)
            return token
        finally:
            self._lock.release()

    def finish_popup_action(self, site, decision_id, token, result):
        with self._lock:
            data = copy.deepcopy(self._data)
            done = finish_popup(data, site, decision_id, token, result)
            if done:
                self._commit(data)
            return done

    def has_close_search(self, site, run):
        return self.teach_actions_allowed(site) and teach_search.pending(self._data,site,run)

    def match_close_search(self, site, observed, popup, run, *, superseded=False):
        with self._lock:
            if not self.teach_actions_allowed(site):
                return None
            row,key = teach_search.match(self._data,site,observed,popup,run)
            if not row:
                return None
            self._search_seen[(site,run,row["id"])] = (key, superseded)
            return dict(row) if key and not superseded else None

    def reserve_close_search(self, site, key, decision_id, run):
        if not self._lock.acquire(blocking=False):
            return None
        try:
            if not self.teach_actions_allowed(site) or self._search_seen.get((site,run,decision_id)) != (key,False):
                return None
            # A previously explicit popup decision, including Keep, wins.
            if self._data["popup_rules"].get(site,{}).get(key):
                return None
            data = copy.deepcopy(self._data)
            token = teach_search.reserve(data,site,decision_id,run,key)
            if token:
                self._commit(data)
            return token
        finally:
            self._lock.release()

    def _close_search_notice(self, data, site, row):
        captures = data["observations"].get(site,[])
        evidence = next((o for o in captures if teach_search.identity(site,o)==(row["url"],row["title"])),None)
        record_notice(data,site,"close_search",now=int(time.time()),observation=evidence,
                      state=row["last_result"],annotation_id=row["annotation_id"])

    def finish_close_search(self, site, decision_id, token, result):
        with self._lock:
            data = copy.deepcopy(self._data)
            row = teach_search.finish(data,site,decision_id,token,result)
            if row:
                if result != "closed":
                    self._close_search_notice(data,site,row)
                self._commit(data)
            return bool(row)

    def finish_close_search_run(self, site, run):
        with self._lock:
            entries = [(ident, key, superseded) for (owner,r,ident),(key,superseded) in self._search_seen.items()
                       if (owner,r) == (site,run)]
            if not entries:
                return
            data = copy.deepcopy(self._data)
            changed = False
            for ident,key,superseded in entries:
                del self._search_seen[(site,run,ident)]
                if not self.teach_actions_allowed(site):
                    continue
                reason = "existing_decision" if superseded else (
                    "close_not_sent" if key else "no_verified_close")
                row = teach_search.hold(data,site,ident,run,reason)
                if row:
                    self._close_search_notice(data,site,row)
                    changed = True
            if changed:
                self._commit(data)

    def _claim_ledger(self):
        if self._fallback_ledger is None:
            path = self.path.with_name("teach-live-claim.sqlite3")
            if path.is_symlink() or (path.exists() and not path.is_file()):
                raise OSError("Invalid Teach fallback ledger path.")
            self._fallback_ledger = AttemptLedger(path)
        return self._fallback_ledger

    def claim_fallback_profile(self, site, run):
        if not self.teach_actions_allowed(site) or site not in teach_claim_fallback.ELIGIBLE:
            return None
        return teach_claim_fallback.current(self._data,site,run)

    def reserve_claim_fallback(self,site,run,approval):
        if not self._lock.acquire(blocking=False):
            return None
        try:
            current = self.claim_fallback_profile(site,run)
            if not current or current[0]!=approval:
                return None
            ledger=self._claim_ledger()
            token=ledger.reserve(site,approval)
            if token is None:
                return None
            try:
                data=copy.deepcopy(self._data)
                if teach_claim_fallback.reserve(data,site,run,approval,token):
                    self._commit(data)
                    return token
            except Exception:
                pass
            # Nothing has been dispatched on this branch.
            ledger.finish(site,token,"verified_not_sent")
            return None
        finally:
            self._lock.release()

    def claim_fallback_dispatch_allowed(self,site,token):
        return self.teach_actions_allowed(site) and teach_claim_fallback.dispatch_valid(self._data,site,token)

    def finish_claim_fallback(self,site,token,result):
        with self._lock:
            data=copy.deepcopy(self._data)
            if not teach_claim_fallback.finish(data,site,token,result):
                return False
            status={"claimed":"verified_claimed","unverified":"uncertain",
                    "changed_before_click":"verified_not_sent"}[result]
            if not self._claim_ledger().finish(site,token,status):
                return False
            if result!="claimed":
                evidence=next(iter(data["observations"].get(site,[])),None)
                record_notice(data,site,"live_fallback",now=int(time.time()),observation=evidence,state=result)
            self._commit(data)
            return True

    def _consume(self):
        while True:
            try:
                item = self._jobs.get(timeout=300)
            except queue.Empty:
                with self._lock:
                    self._visual_ids(self._data)
                continue
            try:
                self.record(*item)
            except Exception:
                # Don't expose third-party text or impact the scheduler.
                pass
            finally:
                self._jobs.task_done()

    def record(self, site, stage, observed, legacy_outcome=None, run=None, visual=None):
        if stage in {"popup_candidate", "popup_action"}:
            popup, key = popup_summary(site, observed)
            with self._lock:
                if not self.capture_enabled:
                    return
                data = copy.deepcopy(self._data)
                rule = data["popup_rules"].get(site, {}).get(key)
                if stage == "popup_candidate" and rule and self.teach_actions_allowed(site):
                    if rule.get("run") == run or (rule["status"] == "active" and rule["decision"] != "review"):
                        return
                    if rule.get("last_flag_run") == run:
                        return
                    rule["last_flag_run"] = run
                    for existing in data["review"].values():
                        if existing["site"]==site and existing["kind"]==stage and existing.get("popup")==popup:
                            existing["acknowledged"] = False
                if stage == "popup_action" and legacy_outcome == "stale" and rule and rule["status"] == "active" and rule["decision"].startswith("close_"):
                    rule.update(status="held",last_result="stale",updated_at=int(time.time()))
                scope = (popup["url"],_label(popup["title"].strip().rstrip("!")))
                evidence = next((obs for obs in data["observations"].get(site,[]) if run and obs.get("run")==run
                                 and obs["stage"]=="popup" and teach_search.identity(site,obs)==scope),None)
                record_notice(data, site, stage, now=int(time.time()), popup=popup, state=legacy_outcome, observation=evidence)
                self._commit(data)
            return
        if stage == "gap" and observed is None:
            with self._lock:
                if self.capture_enabled and site in SITES and SITES[site][1]:
                    data = copy.deepcopy(self._data)
                    record_notice(data, site, "no_capture", now=int(time.time()))
                    self._commit(data)
            return
        if not isinstance(observed, dict):
            return
        with self._lock:
            if not self.capture_enabled or not safe_page(site, observed.get("url")):
                return
            history = self._data["observations"].get(site, [])
            same_run = [x for x in history if run and x.get("run")==run and not x.get("blocked")
                        and x["url"]==observed["url"]]
            prior = next((x for x in same_run if x["stage"]=="before"),None)
            if prior is None and stage=="finish":
                prior = next((x for x in same_run if x["stage"]=="sample" and x.get("elements")),None)
            if stage=="finish" and legacy_outcome is None:
                detail = next((x for x in history if run and x.get("run")==run and x["stage"] in {"after","locked","unknown"}
                               and x.get("legacy_outcome") in {"claimed","unavailable","unverified"}),None)
                legacy_outcome = detail["legacy_outcome"] if detail else None
            profile = copy.deepcopy(self._data["profiles"].get(site))
        previous = prior["sample"] if prior and stage in {"after","finish"} else None
        # Paid/manual and access observations are evidence of a stop, never a
        # teachable candidate. Do not send them to the candidate matcher.
        evaluation = ({"status":"blocked","decision":{"state":"blocked","reason":"No action permitted on this surface."}}
                      if observed.get("blocked") else self._evaluate(site, profile, observed, previous))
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
            duplicate = next((x for x in trail if stage == "popup" and run and not observed.get("blocked") and x.get("run") == run and
                              x["stage"] == stage and x["sample"] == observed), None)
            visual_ok = (visual and data["visual_enabled"] and self._visual_epoch == visual[0] and
                         (not observed.get("blocked") or (stage=="popup" and observed.get("review_code")=="paid")))
            if visual_ok and len(visual) == 3:
                result["boxes"] = visual[2]
            if duplicate:
                if visual_ok and teach_visual.get(self._visual_dir, duplicate["id"]) is None:
                    duplicate["boxes"] = result.get("boxes", {})
                    self._commit(data)
                    teach_visual.save(self._visual_dir, duplicate["id"], visual[1])
                    self._visual_ids(data)
                return
            matches = teach_annotations.learn(data, site, result)
            result["matched_annotations"] = [row["id"] for row in matches]
            result["matched_elements"] = {row["id"]: row["matched_element_id"] for row in matches
                                          if row.get("matched_element_id")}
            trail.insert(0, result)
            del trail[MAX_SNAPSHOTS:]
            resolve_covered_gap(data, site)
            kind = classify(observed, evaluation, legacy_outcome)
            if stage == "popup" and not observed.get("blocked"):
                kind = "observed_popup"
            record_notice(data, site, kind, now=result["observed_at"], observation=result,
                          state=(evaluation.get("decision") or {}).get("state"))
            self._commit(data)
            if visual_ok:
                teach_visual.save(self._visual_dir, result["id"], visual[1])
            if data["visual_enabled"]:
                self._visual_ids(data)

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
                if body["enabled"] and not data.get("visual_opt_out"):
                    data["visual_enabled"] = True
                    self._start_consumer()
                self._commit(data)
                self._visual_epoch += 1
                self._search_seen.clear()
                return {"message": "Observation capture enabled." if body["enabled"] else "Observation capture paused.",
                        "state": self.snapshot()}
            if action == "set_visual":
                if set(body) != {"action","enabled"} or type(body["enabled"]) is not bool:
                    raise ValueError("Choose whether to keep private screenshots.")
                if body["enabled"] and not self.capture_enabled:
                    raise ValueError("Enable read-only captures before enabling screenshots.")
                data["visual_enabled"] = body["enabled"]
                data["visual_opt_out"] = not body["enabled"]
                self._commit(data)
                self._visual_epoch += 1
                if body["enabled"]:
                    self._start_consumer()
                self._visual_ids(data)
                return {"message": ("Private screenshots enabled for new eligible captures."
                                    if body["enabled"] else "Screenshots disabled and retained images cleared."),
                        "state": self.snapshot()}
            if action == "set_adapter_policy":
                teach_adapter_policy.update(data,body)
                self._commit(data)
                self._search_seen = {key:value for key,value in self._search_seen.items()
                                     if teach_adapter_policy.allows(data,key[0])}
                return {"message":"Adapter mode saved. It does not start a run or approve any taught action.",
                        "state":self.snapshot()}
            site = body.get("site")
            if not isinstance(site,str) or site not in SITES:
                raise ValueError("Choose a supported Teach Mode site.")
            observations = data["observations"].get(site, [])
            obs_id = body.get("observation_id")
            sample = next((x for x in observations if x["id"] == obs_id), None)
            profile = data["profiles"].get(site)
            fixtures = data["fixtures"].setdefault(site, [])
            if action in ("train_page", "label", "fixture", "preview", "label_finish"):
                if not sample or not safe_page(site, sample["url"]):
                    raise ValueError("Choose a recent observation from this site.")
                if action not in {"fixture","preview","label_finish"} and sample["blocked"]:
                    raise ValueError("Access or verification screens can only be negative replay cases.")
            if action == "set_claim_fallback":
                if (set(body) - {"action","site","enabled","confirm"} or type(body.get("enabled")) is not bool
                        or (body["enabled"] and body.get("confirm") is not True)):
                    raise ValueError("Confirm one fallback for this taught free daily reward.")
                if body["enabled"] and not self.teach_actions_allowed(site):
                    raise ValueError("Switch this site to Adapter + Teach with captures on before approving a fallback.")
                if body["enabled"] and site in teach_claim_fallback.ELIGIBLE:
                    try:
                        if self._claim_ledger().pending(site):
                            raise ValueError("A fallback may already have been sent. No new attempt is authorized.")
                    except (OSError,sqlite3.Error) as error:
                        raise ValueError("The durable fallback ledger could not be checked.") from error
                teach_claim_fallback.set_enabled(data,site,body["enabled"])
                message = ("One fallback is enabled for a later run that misses Collect without clicking."
                           if body["enabled"] else "Collect fallback disabled.")
            elif action == "save_annotation":
                if set(body) - {"action","site","capture_id","category","note","pin","annotation_id","future_action","confirm","element_id","intent"}:
                    raise ValueError("Choose a captured screen and an owner label or note.")
                note_id = body.get("annotation_id")
                capture_id = body.get("capture_id")
                existing = next((row for row in teach_annotations.snapshot(data).get(site, [])
                                 if row["id"] == note_id), None)
                if note_id is not None and existing is None:
                    raise ValueError("This owner flag is no longer available.")
                if existing:
                    if capture_id is not None and capture_id != existing["observation_id"]:
                        raise ValueError("Edit this flag on its original capture.")
                    capture_id = existing["observation_id"]
                source = next((obs for obs in observations if obs["id"] == capture_id), None)
                if source is None and not existing:
                    raise ValueError("Choose a recent observation from this site.")
                pin = body.get("pin", existing["pin"] if existing else None)
                if pin is not None and (not existing or pin != existing["pin"]) and self.visual(capture_id) is None:
                    raise ValueError("A new pin requires the original screenshot.")
                mark = teach_annotations.save(data, site, source, category=body.get("category"),
                              note=body.get("note"), pin=pin, annotation_id=note_id,
                              element_id=body.get("element_id", existing.get("element_id") if existing else None),
                              intent=body.get("intent", existing.get("intent") if existing else None))
                record_notice(data,site,"owner_flag",now=int(time.time()),observation=source,
                              annotation_id=mark["id"])
                if "future_action" in body or "confirm" in body:
                    if (body.get("future_action") != "search_close" or body.get("confirm") is not True
                            or source is None or not self.teach_actions_allowed(site)):
                        raise ValueError("Confirm the one-time Close search on a recent named popup while captures are enabled.")
                    teach_search.plan(data,site,source,mark["id"])
                    message = "Flag saved. A verified Close will be searched for on a later matching run."
                else:
                    message = "Flag saved to Learn. The note itself never authorizes a click."
            elif action == "revoke_close_search":
                if set(body) != {"action","site","decision_id"}:
                    raise ValueError("Choose a pending Close search.")
                teach_search.revoke(data,site,body["decision_id"])
                message = "Close search revoked."
            elif action == "delete_annotation":
                if set(body) != {"action","site","annotation_id"}:
                    raise ValueError("Choose a saved owner flag.")
                note_id = body["annotation_id"]
                for row in teach_search.public(data):
                    if row["site"]==site and row["annotation_id"]==note_id and row["status"] in {"active","reserved"}:
                        teach_search.revoke(data,site,row["id"])
                teach_annotations.delete(data,site,note_id)
                for key,row in list(data["review"].items()):
                    if row.get("annotation_id") == note_id:
                        del data["review"][key]
                message = "Owner flag removed."
            elif action == "ack_review":
                if set(body) != {"action","site","review_id"} or not isinstance(body["review_id"],str):
                    raise ValueError("Choose a review flag.")
                ack_notice(data,site,body["review_id"])
                message = "Review acknowledged. This does not authorize or start any site action."
            elif action == "judge_popup":
                if set(body) != {"action","site","review_id","decision"}:
                    raise ValueError("Choose a verified popup from Review.")
                flag = next((r for r in data["review"].values() if r.get("id")==body["review_id"]
                             and r.get("site")==site and r.get("kind")=="popup_candidate"), None)
                if not flag or int(time.time()) - flag.get("last_seen",0)>7*86400:
                    raise ValueError("Capture the popup again before saving a decision.")
                if body["decision"] in ("close_once","close_always") and not self.teach_actions_allowed(site):
                    raise ValueError("Switch this site to Adapter + Teach with captures on before approving a Close.")
                rule = decide_popup(data,site,flag.get("popup"),body["decision"])
                flag["acknowledged"] = rule["decision"] != "review"
                message = ("Close rule saved for the next exact matching run."
                           if rule["decision"] in {"close_once","close_always"} else
                           "Decision saved. Teach Mode will not close this popup.")
            elif action == "revoke_popup":
                if set(body) != {"action","site","decision_id"} or not isinstance(body["decision_id"],str):
                    raise ValueError("Choose a saved popup decision.")
                revoke_popup(data,site,body["decision_id"])
                message = "Popup decision revoked. No new Teach Mode close is authorized."
            elif action == "label_finish":
                state = body.get("state")
                if (set(body) - {"action","site","observation_id","state","element_id"} or
                        sample["stage"]!="finish" or not isinstance(state,str) or
                        state not in {"claimed","unavailable","unverified","blocked","wrong_page"}):
                    raise ValueError("Choose a finish state for an adapter finish capture.")
                item_id = body.get("element_id")
                owner = {"state":state}
                if item_id is not None:
                    element = next((v for v in sample["elements"] if v["id"]==item_id and not v.get("unsafe")),None)
                    if element is None:
                        raise ValueError("Choose evidence visible in this finish capture.")
                    owner.update(element_id=element["id"],label=element["label"])
                sample["owner_finish"] = owner
                message = "Finish state labeled. This does not change the legacy result or authorize a claim."
            elif action == "train_page":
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
                if not e or e.get("unsafe") is True:
                    raise ValueError("Choose a safe element from this observation.")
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
                    record_notice(data, site, "repair", now=int(time.time()), observation=sample, suggestion=pending[0])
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
                resolve_shadow_repair(data, site, suggestion["id"])
                message = "Approved for the shadow profile. Live claims are unchanged."
            elif action == "reset_profile":
                if set(body) != {"action","site","confirm"} or body.get("confirm") is not True:
                    raise ValueError("Confirm before resetting this shadow profile.")
                for key in ("profiles","fixtures","suggestions","reports","history"):
                    data[key].pop(site,None)
                resolve_shadow_repair(data, site)
                message = "Shadow profile reset. Recent observations and live claims are unchanged."
            elif action == "rollback":
                versions = data["history"].get(site, [])
                if not versions:
                    raise ValueError("No approved repair to roll back.")
                data["profiles"][site] = versions.pop(0)
                data["reports"].pop(site,None)
                data["suggestions"].pop(site,None)
                resolve_shadow_repair(data, site)
                message = "Previous shadow profile restored."
            else:
                raise ValueError("Choose a supported Teach Mode action.")
            self._commit(data)
            if action == "judge_popup":
                self._transient_popup_holds.discard((site,rule["key"]))
            return {"message":message, "state":self.snapshot()}


def _known_id(value, ids):
    return isinstance(value,str) and value in ids


def _known_list(value, ids):
    return isinstance(value,list) and len(value)<=len(ids) and all(_known_id(i,ids) for i in value)
