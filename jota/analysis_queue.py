"""Automatic analysis queue. SQLite-backed, so a rerun or a restart never doubles or loses work.

enqueue() is called when Discover finishes. A single background thread (started once per process) claims jobs one at a time,
so the interface never waits. A unique index allows one active job per video. A job is claimed with a compare-and-set update.
Limits and retries come from governance_config.yaml. No paid fallback exists.
"""
from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import analysis_engine, config, connectors, db, governance, learn
from .db import now_utc

ACTIVE = ("queued", "analysing", "validating")
LABEL = {"queued": "Queued", "analysing": "Analysing", "validating": "Validating", "ready": "Ready", "partial": "Partial analysis",
         "failed": "Failed", "quota_reached": "Quota reached", "skipped": "Skipped"}
RETRYABLE = ("network", "server", "incomplete")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _iso(t: datetime) -> str:
    return t.isoformat(timespec="seconds")


def _next_india_midnight(now: datetime) -> datetime:
    tz = ZoneInfo(config.DISPLAY_TZ)
    local = now.astimezone(tz)
    return (local.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)).astimezone(timezone.utc)


# ------------------------------------------------------------------ enqueue

def enqueue(conn, items: list[dict], *, cfg: dict | None = None, now: datetime | None = None, source: str = "auto",
            limit: int | None = None) -> dict:
    """items: [{"video_id", "url", "duration", "public"}] in the order they are shown. Returns what happened, in numbers and reasons."""
    cfg = cfg or governance.load_config()
    now = now or _now()
    out = {"queued": 0, "reused": 0, "skipped": [], "pilot": False, "disabled": False, "ids": []}
    if source == "auto" and not governance.enabled(conn, cfg):
        out["disabled"] = True
        return out
    a = cfg["automation"]
    cap = int(limit if limit is not None else a["per_discovery"])
    if a.get("require_verified_pilot") and not governance.verified(conn) and source == "auto":
        cap, out["pilot"] = min(cap, 1), True
    pending = conn.execute("SELECT COUNT(*) FROM analysis_jobs WHERE status IN ('queued','analysing','validating') AND called_on IS NULL").fetchone()[0]
    room = max(int(a["per_day"]) - governance.used_today(conn, now) - pending, 0)
    ph = analysis_engine.prompt_hash()
    for it in items:
        vid = it["video_id"]
        gate = governance.pre_checks(conn, content_id=vid, platform="youtube", prompt_hash=ph, cfg=cfg, video=it, now=now, count_budget=False)
        if gate.reuse:
            ref_id = _ref(conn, it["url"], auto=source == "auto")
            _job(conn, vid, ref_id, "ready", source, now, analysis_id=gate.reuse, reason="Reused an existing analysis.")
            out["reused"] += 1
            out["ids"].append(vid)
            continue
        if not gate.ok:
            out["skipped"].append((vid, gate.why))
            continue
        last = conn.execute("SELECT status, attempts FROM analysis_jobs WHERE content_id=? ORDER BY id DESC LIMIT 1", (vid,)).fetchone()
        if last and last["status"] == "failed" and last["attempts"] >= int(a["max_attempts"]) and source == "auto":
            out["skipped"].append((vid, "failed earlier; retry it from the Notebook"))
            continue
        if out["queued"] >= cap:
            out["skipped"].append((vid, "over the per-discovery limit"))
            continue
        if room <= 0:
            out["skipped"].append((vid, "daily limit reached"))
            continue
        ref_id = _ref(conn, it["url"], auto=source == "auto")
        if _job(conn, vid, ref_id, "queued", source, now):
            out["queued"] += 1
            room -= 1
            out["ids"].append(vid)
    return out


def _ref(conn, url: str, auto: bool) -> int:
    ref_id, created = learn.save_ref(conn, url, "discover")
    if created and auto:
        with conn:
            conn.execute("UPDATE lib_refs SET kept=0 WHERE id=?", (ref_id,))
    return ref_id


def _job(conn, vid: str, ref_id: int, status: str, source: str, now: datetime, analysis_id=None, reason="") -> int | None:
    try:
        with conn:
            cur = conn.execute("INSERT INTO analysis_jobs (content_id, ref_id, status, source, reason, analysis_id, queued_at, finished_at) "
                               "VALUES (?,?,?,?,?,?,?,?)",
                               (vid, ref_id, status, source, reason, analysis_id, _iso(now), _iso(now) if status == "ready" else None))
        return cur.lastrowid
    except db.sqlite3.IntegrityError:  # a job for this video is already active
        return None


# ------------------------------------------------------------------ state changes

def recover(conn, now: datetime | None = None) -> int:
    """After a restart: jobs left analysing or validating go back to the queue (no attempt lost)."""
    now = now or _now()
    with conn:
        cur = conn.execute("UPDATE analysis_jobs SET status='queued', reason='Recovered after a restart', attempts=MAX(attempts-1,0) "
                           "WHERE status IN ('analysing','validating')")
    return cur.rowcount


def release_quota(conn, now: datetime | None = None) -> int:
    now = now or _now()
    if governance.quota_blocked_until(conn, now):
        return 0
    with conn:
        cur = conn.execute("UPDATE analysis_jobs SET status='queued', reason='Resumed after the pause' "
                           "WHERE status='quota_reached' AND (next_attempt_at IS NULL OR next_attempt_at<=?)", (_iso(now),))
    return cur.rowcount


def _set(conn, jid: int, status: str, reason: str = "", **extra) -> None:
    cols = ", ".join(f"{k}=?" for k in extra)
    with conn:
        conn.execute(f"UPDATE analysis_jobs SET status=?, reason=?{', ' + cols if cols else ''} WHERE id=?",
                     (status, reason[:300], *extra.values(), jid))


def claim(conn, now: datetime | None = None):
    now = now or _now()
    row = conn.execute("SELECT id FROM analysis_jobs WHERE status='queued' AND (next_attempt_at IS NULL OR next_attempt_at<=?) "
                       "ORDER BY id LIMIT 1", (_iso(now),)).fetchone()
    if row is None:
        return None
    with conn:
        cur = conn.execute("UPDATE analysis_jobs SET status='analysing', started_at=?, attempts=attempts+1 WHERE id=? AND status='queued'",
                           (_iso(now), row["id"]))
    return conn.execute("SELECT * FROM analysis_jobs WHERE id=?", (row["id"],)).fetchone() if cur.rowcount == 1 else None


def process(conn, job, *, client=None, now: datetime | None = None, cfg: dict | None = None, fetch=None) -> str:
    """Runs one claimed job. Returns its final status. Never raises for an expected failure."""
    cfg = cfg or governance.load_config()
    now = now or _now()
    jid, vid = job["id"], job["content_id"]
    ref = learn.get_ref(conn, job["ref_id"]) if job["ref_id"] else None
    if ref is None:
        _set(conn, jid, "failed", "The saved video entry no longer exists.", finished_at=_iso(now))
        return "failed"
    gate = governance.pre_checks(conn, content_id=vid, platform=ref["platform"], prompt_hash=analysis_engine.prompt_hash(), cfg=cfg,
                                 job_id=jid, now=now)
    if gate.reuse:
        _set(conn, jid, "ready", "Reused an existing analysis.", analysis_id=gate.reuse, finished_at=_iso(now))
        return "ready"
    if not gate.ok:
        budget = any(c.name == "daily budget" and c.outcome == "fail" for c in gate.checks)
        model = any(c.name == "model availability" and c.outcome == "fail" for c in gate.checks)
        if budget:
            _set(conn, jid, "quota_reached", gate.why, next_attempt_at=_iso(_next_india_midnight(now)))
            return "quota_reached"
        if model and governance.quota_blocked_until(conn, now):
            _set(conn, jid, "quota_reached", gate.why, next_attempt_at=_iso(governance.quota_blocked_until(conn, now)))
            return "quota_reached"
        _set(conn, jid, "failed" if model else "skipped", gate.why, finished_at=_iso(now))
        return "failed" if model else "skipped"
    with conn:
        conn.execute("UPDATE analysis_jobs SET called_on=?, calls=calls+1 WHERE id=?", (governance.india_day(now), jid))
    comments: list[str] = []
    if cfg["automation"].get("fetch_comments"):
        try:
            comments = connectors.fetch_comments(vid, fetch=fetch)
        except RuntimeError as exc:
            governance.log(conn, jid, "pre", "comments", "warn", str(exc))
    try:
        aid, status = analysis_engine.analyse(conn, ref, comments, cfg, job_id=jid, client=client,
                                              on_stage=lambda s: _set(conn, jid, s, job["reason"]))
    except analysis_engine.EngineError as exc:
        if exc.kind == "quota":
            until = governance.block_quota(conn, cfg, now)
            _set(conn, jid, "quota_reached", "Gemini quota reached. Paused.", next_attempt_at=_iso(until))
            return "quota_reached"
        if exc.kind in RETRYABLE and job["attempts"] < int(cfg["automation"]["max_attempts"]):
            back = now + timedelta(minutes=int(cfg["automation"]["retry_backoff_minutes"]))
            _set(conn, jid, "queued", f"Retrying after {exc.kind}", next_attempt_at=_iso(back))
            return "queued"
        _set(conn, jid, "failed", "; ".join([str(exc)] + exc.details[:2]), finished_at=_iso(now))
        return "failed"
    _set(conn, jid, status, "", analysis_id=aid, finished_at=_iso(now))
    return status


def run_pending(conn, *, client=None, now: datetime | None = None, max_jobs: int = 50, fetch=None) -> list[str]:
    """Synchronous loop used by the worker thread and by tests."""
    done = []
    cfg = governance.load_config()
    release_quota(conn, now)
    for _ in range(max_jobs):
        if governance.quota_blocked_until(conn, now):
            break
        job = claim(conn, now)
        if job is None:
            break
        done.append(process(conn, job, client=client, now=now, cfg=cfg, fetch=fetch))
    return done


# ------------------------------------------------------------------ reading state

def status_for(conn, content_ids: list[str]) -> dict[str, dict]:
    if not content_ids:
        return {}
    q = ",".join("?" * len(content_ids))
    rows = conn.execute(f"SELECT * FROM analysis_jobs WHERE id IN (SELECT MAX(id) FROM analysis_jobs WHERE content_id IN ({q}) GROUP BY content_id)",
                        content_ids).fetchall()
    return {r["content_id"]: dict(r) for r in rows}


def summary(conn, cfg: dict | None = None, now: datetime | None = None) -> dict:
    cfg = cfg or governance.load_config()
    counts = {r["status"]: r["n"] for r in conn.execute("SELECT status, COUNT(*) AS n FROM analysis_jobs GROUP BY status")}
    until = governance.quota_blocked_until(conn, now)
    return {"counts": counts, "active": sum(counts.get(s, 0) for s in ACTIVE), "used_today": governance.used_today(conn, now),
            "per_day": int(cfg["automation"]["per_day"]), "blocked_until": until, "enabled": governance.enabled(conn, cfg),
            "verified": governance.verified(conn)}


# ------------------------------------------------------------------ the background thread

_lock = threading.Lock()
_thread: threading.Thread | None = None
_stop = threading.Event()


def _lock_file(path):
    """Exclusive lock for the life of the worker. Another worker (a second thread, a second app on the same data) gets None."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fh = open(path, "a+")
    try:
        try:
            import fcntl
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except ImportError:  # Windows
            import msvcrt
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        fh.close()
        return None
    return fh


def _loop() -> None:
    lock = _lock_file(config.DB_PATH.parent / ".analysis-worker.lock")
    if lock is None:
        return  # another worker already owns this database
    conn = db.connect()
    recover(conn)
    while not _stop.is_set():
        try:
            if not run_pending(conn, max_jobs=1):
                _stop.wait(3)
        except Exception:  # a bad job must never kill the worker; the job is already marked
            _stop.wait(10)


def ensure_worker() -> bool:
    """Start the single worker for this process. Safe to call on every Streamlit rerun."""
    global _thread
    if not config.AUTO_WORKER:
        return False
    with _lock:
        if _thread is not None and _thread.is_alive():
            return False
        _stop.clear()
        _thread = threading.Thread(target=_loop, name="jota-analysis-worker", daemon=True)
        _thread.start()
        return True


def stop_worker() -> None:
    _stop.set()
