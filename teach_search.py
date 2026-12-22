"""One-shot owner authorization to find an independently verified popup Close."""
import re
import time
from uuid import uuid4

from teach_capture import _label, safe_page
from teach_popup_rules import RESULTS, summary

_RUN = re.compile(r"([0-9]{19})-[a-f0-9]{32}\Z")
_REJECT = re.compile(r"\b(?:receipt|reward received|already claimed|free daily|daily bonus|daily reward|collect|checkout|payment|verify|terms|security)\b", re.I)
_CUES = re.compile(r"\b(?:promo(?:tion)?s?|offer|sale|deal|news|event|wheel|gift trail)\b", re.I)
LIMIT = 120
LIFETIME = 7 * 86400


def identity(site, observed):
    if not isinstance(observed, dict) or observed.get("blocked") is not False or observed.get("dialog_count") != 1:
        return None
    url = observed.get("url")
    if not url or safe_page(site,url) != url:
        return None
    titles = [e["label"] for e in observed.get("elements",())
              if e.get("role") == "dialog" and not e.get("unsafe")]
    if len(titles) != 1 or not _CUES.search(titles[0]) or _REJECT.search(titles[0]):
        return None
    return url, titles[0]


def _rows(data):
    return data.setdefault("close_searches", {})


def _seen(row, run):
    matched = _RUN.fullmatch(run) if isinstance(run,str) else None
    return bool(matched and row["status"]=="active" and
                row["issued_ns"] < int(matched[1]) <= row["issued_ns"] + LIFETIME * 10**9)


def plan(data, site, observed, annotation_id):
    now = time.time_ns()
    scope = identity(site, observed)
    if scope is None or not 0 <= now//10**9 - observed["observed_at"] <= LIFETIME:
        raise ValueError("Choose a recent capture with one clearly named promotional dialog.")
    url,title = scope
    rows = _rows(data)
    for row in rows.values():
        if row["site"] == site and (row["url"], row["title"]) == scope:
            if row["status"]=="reserved":
                raise ValueError("A Close is already in flight.")
            if row["status"]=="active":
                row.update(status="revoked",updated_at=now//10**9)
    if len(rows) >= LIMIT:
        retired = sorted((r["updated_at"],r["id"]) for r in rows.values() if r["status"]!="reserved"
                         and (r["status"]!="active" or now-r["issued_ns"] > LIFETIME*10**9))
        if not retired:
            raise ValueError("Close searches are full. Revoke a pending search first.")
        rows.pop(retired[0][1])
    row = {"id":uuid4().hex,"site":site,"url":url,"title":title,
           "observation_id":observed["id"],"annotation_id":annotation_id,"status":"active",
           "last_result":None,"issued_ns":now,"updated_at":now//10**9}
    rows[row["id"]] = row
    return row


def pending(data, site, run):
    return any(row["site"]==site and _seen(row,run) for row in _rows(data).values())


def match(data, site, observed, popup, run):
    """Resolve only one exact hand-taught dialog and an independent trusted scan."""
    scope = identity(site, observed)
    if scope is None:
        return None,None
    row = next((r for r in _rows(data).values() if r["site"]==site and
                (r["url"],r["title"])==scope and _seen(r,run)),None)
    if row is None or popup is None:
        return row,None
    clean,key = summary(site,popup)
    label = _label(clean["title"].strip().rstrip("!"))
    return (row,key) if clean["url"]==scope[0] and label==scope[1] else (row,None)


def reserve(data,site,decision_id,run,verified_key):
    row = _rows(data).get(decision_id)
    if not row or row["site"]!=site or not _seen(row,run) or not verified_key:
        return None
    token=uuid4().hex
    row.update(status="reserved",token=token,run=run,updated_at=int(time.time()))
    return token


def hold(data,site,decision_id,run,reason):
    row = _rows(data).get(decision_id)
    if not row or row["site"]!=site or not _seen(row,run):
        return None
    row.update(status="held",last_result=reason,updated_at=int(time.time()))
    return row


def finish(data,site,decision_id,token,result):
    row = _rows(data).get(decision_id)
    if (result not in RESULTS or not row or row["site"]!=site or row["status"]!="reserved"
            or row.get("token")!=token):
        return None
    row.pop("token",None)
    row.update(status="closed" if result=="closed" else "held",last_result=result,updated_at=int(time.time()))
    return row


def revoke(data,site,decision_id):
    row = _rows(data).get(decision_id) if isinstance(decision_id,str) else None
    if row is None or row["site"]!=site or row["status"]=="reserved":
        raise ValueError("This search does not exist or its Close is in flight.")
    row.update(status="revoked",updated_at=int(time.time()))


def recover(data):
    for row in _rows(data).values():
        if row["status"]=="reserved":
            row.pop("token",None)
            row.update(status="held",last_result="unverified",updated_at=int(time.time()))


def public(data):
    rows=[]
    for r in sorted(_rows(data).values(),key=lambda row:row["updated_at"],reverse=True):
        row={k:r[k] for k in ("id","site","observation_id","annotation_id","title","status","last_result","updated_at")}
        if row["status"]=="active" and time.time_ns()-r["issued_ns"] > LIFETIME*10**9:
            row.update(status="held",last_result="expired")
        rows.append(row)
    return rows
