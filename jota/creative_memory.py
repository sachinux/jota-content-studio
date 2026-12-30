"""Creative memory: seven separate stores, and a hard line between what the AI said and what the user decided.

Stored here (table memory_items): observed techniques, psychological hypotheses, storytelling patterns, rejected recommendations.
Read from the tables that already own them: personal preferences (learn.taste_summary), approved learnings (approved lessons),
published content performance (performance.summary).

An AI item starts as status 'ai'. The user can approve or reject it. Approval records the user's judgement, nothing more:
no status means "verified", and a psychological hypothesis stays a hypothesis whatever happens to it.
"""
from __future__ import annotations

import json
import sqlite3

from . import learn, performance
from .db import now_utc

KINDS = ("observed_technique", "psychological_hypothesis", "storytelling_pattern", "rejected_recommendation")
KIND_LABEL = {"observed_technique": "Observed technique", "psychological_hypothesis": "Psychological hypothesis",
              "storytelling_pattern": "Storytelling pattern", "rejected_recommendation": "Rejected recommendation"}
STATUS_LABEL = {"ai": "AI suggestion, not verified", "approved": "Approved by you (your judgement, not verified fact)", "rejected": "Rejected by you"}
# section -> kind, and which classifications may enter. Observed techniques need something actually seen or evidenced.
ROUTES = {
    "opening_hook": ("observed_technique", {"OBSERVED", "EVIDENCED"}),
    "attention_mechanisms": ("observed_technique", {"OBSERVED", "EVIDENCED"}),
    "cinematography_composition": ("observed_technique", {"OBSERVED", "EVIDENCED"}),
    "editing_pacing": ("observed_technique", {"OBSERVED", "EVIDENCED"}),
    "music_sound": ("observed_technique", {"OBSERVED", "EVIDENCED"}),
    "psychological_triggers": ("psychological_hypothesis", {"INFERRED", "EVIDENCED"}),
    "sharing_motivation": ("psychological_hypothesis", {"INFERRED", "EVIDENCED"}),
    "emotional_journey": ("psychological_hypothesis", {"INFERRED", "EVIDENCED"}),
    "storytelling_framework": ("storytelling_pattern", {"OBSERVED", "INFERRED", "EVIDENCED"}),
}


class MemoryError_(RuntimeError):
    pass


def record_analysis(conn, analysis_id: int) -> int:
    """Copies the validated insights of one analysis into memory as AI suggestions. Idempotent."""
    row = conn.execute("SELECT * FROM analyses WHERE id=? AND schema_version=2", (analysis_id,)).fetchone()
    if row is None:
        return 0
    data = json.loads(row["payload_json"])
    n = 0
    for sec, (kind, allowed) in ROUTES.items():
        for x in data["sections"].get(sec, []):
            if x["classification"] not in allowed:
                continue
            text = x["insight"] + (f" Takeaway: {x['creative_takeaway']}" if x["creative_takeaway"] else "")
            try:
                with conn:
                    conn.execute("INSERT INTO memory_items (kind, text, classification, confidence, section, analysis_id, ref_id, created_at) "
                                 "VALUES (?,?,?,?,?,?,?,?)", (kind, text, x["classification"], x["confidence"], sec, analysis_id, row["ref_id"], now_utc()))
                n += 1
            except sqlite3.IntegrityError:
                pass
    return n


def decide(conn, item_id: int, verdict: str, note: str = "") -> None:
    if verdict not in ("approved", "rejected"):
        raise MemoryError_("Choose approve or reject.")
    it = conn.execute("SELECT * FROM memory_items WHERE id=?", (item_id,)).fetchone()
    if it is None:
        raise MemoryError_("Item not found.")
    if it["kind"] == "rejected_recommendation":
        raise MemoryError_("A rejected recommendation is already a decision.")
    with conn:
        conn.execute("UPDATE memory_items SET status=?, note=?, decided_at=? WHERE id=?", (verdict, (note or "")[:300], now_utc(), item_id))


def reject_recommendation(conn, text: str, analysis_id: int | None = None, section: str = "recommendation", note: str = "") -> None:
    """The user said 'not for JOTA'. Remembered, shown as rejected, and used to steer later suggestions away."""
    text = " ".join((text or "").split())[:300]
    if not text:
        raise MemoryError_("Nothing to reject.")
    ref = conn.execute("SELECT ref_id FROM analyses WHERE id=?", (analysis_id,)).fetchone() if analysis_id else None
    try:
        with conn:
            conn.execute("INSERT INTO memory_items (kind, text, section, analysis_id, ref_id, status, note, created_at, decided_at) "
                         "VALUES ('rejected_recommendation',?,?,?,?,'rejected',?,?,?)",
                         (text, section, analysis_id, ref["ref_id"] if ref else None, note[:300], now_utc(), now_utc()))
    except sqlite3.IntegrityError:
        pass


def items(conn, kind: str | None = None, status: str | None = None, analysis_id: int | None = None) -> list[sqlite3.Row]:
    q, args = "SELECT * FROM memory_items WHERE 1=1", []
    for col, val in (("kind", kind), ("status", status), ("analysis_id", analysis_id)):
        if val is not None:
            q += f" AND {col}=?"
            args.append(val)
    return conn.execute(q + " ORDER BY id DESC", args).fetchall()


def rejected_texts(conn, limit: int = 20) -> list[str]:
    return [r["text"] for r in conn.execute("SELECT text FROM memory_items WHERE kind='rejected_recommendation' ORDER BY id DESC LIMIT ?", (limit,))]


def snapshot(conn) -> dict:
    """All seven stores, side by side, with where each one comes from."""
    mine = {k: [dict(r) for r in items(conn, kind=k)] for k in KINDS}
    approved = [r for r in learn.current_lessons(conn) if r["status"] == "lesson" and r["verdict"] in learn.APPROVED]
    perf = performance.summary(conn)
    return {
        "observed_techniques": mine["observed_technique"],
        "psychological_hypotheses": mine["psychological_hypothesis"],
        "storytelling_patterns": mine["storytelling_pattern"],
        "personal_preferences": learn.taste_summary(conn),
        "approved_learnings": [{"id": r["id"], "lesson": learn.lesson_text(r), "tags": json.loads(r["tags_json"])} for r in approved],
        "rejected_recommendations": mine["rejected_recommendation"],
        "published_performance": perf,
    }
