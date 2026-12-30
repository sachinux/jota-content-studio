"""Central governance layer. Runs before and after every Gemini request and writes each check to governance_log.

Pre-analysis: source eligibility, platform permissions, duplicates, video accessibility, daily budget, model availability, privacy.
Post-analysis: schema, timestamps, evidence, unsupported claims, contradictions, repetition, brand compatibility
(the checks themselves live in evidence_validator.py; this module decides ready, partial or failed).
A failed check is recorded and shown. It is never replaced with dummy content.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from . import config, gemini_client
from .db import now_utc
from .evidence_validator import SECTIONS, Validation

CONFIG_FILE = "governance_config.yaml"
VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")


# ------------------------------------------------------------------ config (a strict YAML subset: two levels, scalars and [lists])

def _scalar(v: str):
    v = v.strip()
    if v.startswith("[") and v.endswith("]"):
        return [x.strip().strip("'\"") for x in v[1:-1].split(",") if x.strip()]
    if v.lower() in ("true", "false"):
        return v.lower() == "true"
    for cast in (int, float):
        try:
            return cast(v)
        except ValueError:
            pass
    return v.strip("'\"")


def parse_config(text: str) -> dict:
    out: dict = {}
    section = None
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0].rstrip()
        if not line.strip():
            continue
        key, sep, val = line.strip().partition(":")
        if not sep:
            raise ValueError(f"governance_config.yaml line {n}: expected key: value")
        if not line.startswith(" "):
            if val.strip():
                raise ValueError(f"governance_config.yaml line {n}: top-level keys hold sections")
            section = out.setdefault(key, {})
        else:
            if section is None:
                raise ValueError(f"governance_config.yaml line {n}: value outside a section")
            section[key] = _scalar(val)
    return out


def load_config(context_dir: Path | None = None) -> dict:
    cfg = parse_config(((context_dir or config.CONTEXT_DIR) / CONFIG_FILE).read_text(encoding="utf-8"))
    for env, key in (("JOTA_ANALYSIS_PER_DISCOVERY", "per_discovery"), ("JOTA_ANALYSIS_PER_DAY", "per_day")):
        raw = os.environ.get(env, "").strip()
        if raw.isdigit():
            cfg["automation"][key] = int(raw)
    return cfg


# ------------------------------------------------------------------ small state kept in app_meta

def _meta(conn, key: str):
    r = conn.execute("SELECT value FROM app_meta WHERE key=?", (key,)).fetchone()
    return r["value"] if r else None


def _set_meta(conn, key: str, value: str) -> None:
    with conn:
        conn.execute("INSERT INTO app_meta (key, value, updated_at) VALUES (?,?,?) "
                     "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at", (key, value, now_utc()))


def india_day(now: datetime | None = None) -> str:
    return (now or datetime.now(timezone.utc)).astimezone(ZoneInfo(config.DISPLAY_TZ)).date().isoformat()


def enabled(conn, cfg: dict) -> bool:
    saved = _meta(conn, "auto_analysis")
    return (saved == "on") if saved in ("on", "off") else bool(cfg["automation"]["enabled"])


def set_enabled(conn, on: bool) -> None:
    _set_meta(conn, "auto_analysis", "on" if on else "off")


def verified(conn) -> bool:
    """True once one real Gemini analysis has passed every check. Until then only a single pilot video is queued."""
    return _meta(conn, "pipeline_verified") == "yes"


def mark_verified(conn) -> None:
    _set_meta(conn, "pipeline_verified", "yes")


def quota_blocked_until(conn, now: datetime | None = None) -> datetime | None:
    v = _meta(conn, "quota_blocked_until")
    if not v:
        return None
    t = datetime.fromisoformat(v)
    return t if t > (now or datetime.now(timezone.utc)) else None


def block_quota(conn, cfg: dict, now: datetime | None = None) -> datetime:
    until = (now or datetime.now(timezone.utc)) + timedelta(minutes=int(cfg["automation"]["quota_pause_minutes"]))
    _set_meta(conn, "quota_blocked_until", until.isoformat(timespec="seconds"))
    return until


def used_today(conn, now: datetime | None = None) -> int:
    return conn.execute("SELECT COUNT(*) FROM analysis_jobs WHERE called_on=?", (india_day(now),)).fetchone()[0]


def budget_left(conn, cfg: dict, now: datetime | None = None) -> int:
    return max(int(cfg["automation"]["per_day"]) - used_today(conn, now), 0)


# ------------------------------------------------------------------ log

def log(conn, job_id: int | None, stage: str, name: str, outcome: str, detail: str = "") -> None:
    with conn:
        conn.execute("INSERT INTO governance_log (job_id, stage, check_name, outcome, detail, at) VALUES (?,?,?,?,?,?)",
                     (job_id, stage, name, outcome, detail[:900], now_utc()))


@dataclass
class Check:
    name: str
    outcome: str  # pass | warn | fail
    detail: str = ""


@dataclass
class Gate:
    checks: list[Check]
    reuse: int | None = None  # analysis id that already answers this request

    @property
    def ok(self) -> bool:
        return not any(c.outcome == "fail" for c in self.checks)

    @property
    def why(self) -> str:
        return "; ".join(f"{c.name}: {c.detail}" for c in self.checks if c.outcome == "fail")


def existing_analysis(conn, content_id: str, prompt_hash: str, cfg: dict, now: datetime | None = None):
    """A permitted earlier analysis: same video and prompt, ready or partial, inside the reuse window. Legacy ones count if allowed."""
    cutoff = ((now or datetime.now(timezone.utc)) - timedelta(days=int(cfg["automation"]["reuse_days"]))).isoformat(timespec="seconds")
    row = conn.execute("SELECT id FROM analyses WHERE content_id=? AND schema_version=2 AND prompt_hash=? AND status IN ('ready','partial') "
                       "AND created_at>=? ORDER BY id DESC", (content_id, prompt_hash, cutoff)).fetchone()
    if row is None and cfg["automation"].get("reuse_legacy"):
        row = conn.execute("SELECT id FROM analyses WHERE content_id=? AND schema_version=1 AND created_at>=? ORDER BY id DESC",
                           (content_id, cutoff)).fetchone()
    return row["id"] if row else None


def pre_checks(conn, *, content_id: str, platform: str, prompt_hash: str, cfg: dict, job_id: int | None = None,
               video: dict | None = None, now: datetime | None = None, count_budget: bool = True) -> Gate:
    """`video` is what Discover already knew: {"duration": s, "public": bool}. Missing facts are not assumed."""
    video = video or {}
    cs: list[Check] = []
    a = cfg["automation"]
    cs.append(Check("source eligibility", "pass" if VIDEO_ID.fullmatch(content_id or "") else "fail",
                    "" if VIDEO_ID.fullmatch(content_id or "") else "not a valid platform video ID"))
    ok_platform = platform in cfg["video"]["platforms"]
    cs.append(Check("platform permissions", "pass" if ok_platform else "fail",
                    "" if ok_platform else f"{platform} has no permitted video route (YouTube only)"))
    dur = video.get("duration")
    if dur is None:
        cs.append(Check("video accessibility", "pass", "duration not known yet; Gemini will confirm access"))
    elif not 0 < dur <= int(cfg["video"]["max_seconds"]):
        cs.append(Check("video accessibility", "fail", f"{dur} s is outside 1 to {cfg['video']['max_seconds']} s"))
    else:
        cs.append(Check("video accessibility", "pass"))
    cs.append(Check("privacy restrictions", "pass" if video.get("public", True) else "fail",
                    "" if video.get("public", True) else "the video is not public"))
    reuse = existing_analysis(conn, content_id, prompt_hash, cfg, now) if content_id else None
    if reuse:
        cs.append(Check("duplicate detection", "pass", f"reusing analysis #{reuse}; no new request"))
        gate = Gate(cs, reuse)
    else:
        busy = conn.execute("SELECT id FROM analysis_jobs WHERE content_id=? AND status IN ('queued','analysing','validating') AND id IS NOT ?",
                            (content_id, job_id)).fetchone()
        cs.append(Check("duplicate detection", "fail" if busy else "pass", "already queued or running" if busy else ""))
        if count_budget:
            left = budget_left(conn, cfg, now)
            cs.append(Check("daily budget", "pass" if left > 0 else "fail",
                            f"{left} of {a['per_day']} left today" if left > 0 else f"daily limit of {a['per_day']} reached"))
        ok, why = gemini_client.available(cfg)
        cs.append(Check("model availability", "pass" if ok else "fail", why))
        until = quota_blocked_until(conn, now)
        if ok and until:
            cs.append(Check("model availability", "fail", "quota reached; paused until " + until.astimezone(ZoneInfo(config.DISPLAY_TZ)).strftime("%H:%M")))
        gate = Gate(cs)
    for c in cs:
        log(conn, job_id, "pre", c.name, c.outcome, c.detail)
    return gate


# ------------------------------------------------------------------ after the model answered

@dataclass
class Verdict:
    status: str                # ready | partial | failed
    reasons: list[str]
    sections_ok: int = 0


def judge(v: Validation, cfg: dict, job_id: int | None = None, conn=None) -> Verdict:
    """Ready needs every insight to pass. Partial keeps what passed and says what did not. Failed keeps nothing."""
    val = cfg["validation"]
    if not v.usable:
        reasons = v.schema_errors[:8] or ["no usable answer"]
        verdict = Verdict("failed", reasons)
    elif v.data["status"] == "unavailable":
        verdict = Verdict("failed", ["Gemini could not watch this video: " + (v.data["unavailable_reason"] or "no reason given")])
    else:
        ok_sections = sum(1 for s in SECTIONS if any((s, i) not in v.bad for i in range(len(v.data["sections"][s]))))
        reasons = v.messages()
        lessons_ok = sum(1 for i in range(len(v.data["sections"]["creative_lessons"])) if ("creative_lessons", i) not in v.bad)
        core = ("content_summary", "opening_hook")
        core_ok = all(any((s, i) not in v.bad for i in range(len(v.data["sections"][s]))) for s in core)
        if v.clean and ok_sections >= int(val["min_ready_sections"]):
            verdict = Verdict("ready", [], ok_sections)
        elif core_ok and lessons_ok >= 1 and ok_sections >= int(val["min_partial_sections"]) and not any("contradicts" in n or "UNKNOWN, so nothing" in n for n in v.notes):
            verdict = Verdict("partial", reasons, ok_sections)
        else:
            verdict = Verdict("failed", reasons or ["too little of the analysis passed the checks"], ok_sections)
    if conn is not None:
        log(conn, job_id, "post", "evidence validation", {"ready": "pass", "partial": "warn", "failed": "fail"}[verdict.status],
            "; ".join(verdict.reasons[:8]))
        for w in v.warnings[:5]:
            log(conn, job_id, "post", "brand compatibility", "warn", w)
    return verdict
