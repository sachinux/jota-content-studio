"""JOTA applicability after an analysis. Suggestions only: the user confirms any goal in Create.

Uses what the validated analysis said (possible marketing objectives and Gemini's jota_opportunities, each checked against the
50 formats and Brand.md), plus the user's own approved and rejected items. It never selects a goal and never writes ideas:
concepts are generated in Create, after the user confirms a goal and a product.
"""
from __future__ import annotations

import json

from . import config, creative_memory, strategy
from .formats import load_formats

GOAL_WORDS = {"awareness": ("awareness", "recall", "recogni", "recurring", "brand"), "attention": ("attention", "hook", "pause", "reveal", "stop"),
              "product_promotion": ("promotion", "product", "craving", "desire", "sell", "purchase"),
              "emotion": ("emotion", "feeling", "nostalgia", "affection", "warm", "care", "connection")}


def _goals_in(text: str) -> set[str]:
    low = text.casefold()
    return {g for g, ws in GOAL_WORDS.items() if any(w in low for w in ws)}


def opportunities(conn, analysis_id: int) -> list[dict]:
    row = conn.execute("SELECT payload_json FROM analyses WHERE id=? AND schema_version=2", (analysis_id,)).fetchone()
    if row is None:
        return []
    data = json.loads(row["payload_json"])
    formats = load_formats()
    rejected = {t.casefold() for t in creative_memory.rejected_texts(conn)}
    approved_goals = {}
    for r in creative_memory.items(conn, status="approved"):
        for g in _goals_in(r["text"]):
            approved_goals[g] = approved_goals.get(g, 0) + 1
    out = []
    for o in data.get("jota_opportunities", []):
        if o["format_id"] not in formats:
            continue
        key = f"{config.GOAL_LABEL[o['goal']]} / {formats[o['format_id']]}"
        if key.casefold() in rejected:
            continue
        out.append({"goal": o["goal"], "goal_label": config.GOAL_LABEL[o["goal"]], "format_id": o["format_id"], "format": formats[o["format_id"]],
                    "why": o["why_it_fits"], "caution": o["caution"], "key": key, "basis": "RECOMMENDED",
                    "liked_before": approved_goals.get(o["goal"], 0)})
    out.sort(key=lambda x: -x["liked_before"])
    return out


def suggest_goals(conn, analysis_id: int) -> list[dict]:
    """Goals this video points to, with plain reasons. Strategy evidence is shown beside them. Nothing is selected."""
    row = conn.execute("SELECT payload_json FROM analyses WHERE id=? AND schema_version=2", (analysis_id,)).fetchone()
    if row is None:
        return []
    data = json.loads(row["payload_json"])
    tally: dict[str, list[str]] = {}
    for o in opportunities(conn, analysis_id):
        tally.setdefault(o["goal"], []).append(f"Gemini suggests format {o['format_id']} {o['format']}: {o['why']}")
    for x in data["sections"].get("possible_marketing_objective", []):
        for g in _goals_in(x["insight"]):
            tally.setdefault(g, []).append(f"The video seems to aim at this ({x['classification']}, {x['confidence']} confidence): {x['insight']}")
    ev = strategy.evidence(conn)
    out = [{"goal": g, "label": config.GOAL_LABEL[g], "reasons": rs, "your_evidence": ev.get(g, []), "basis": "INFERRED"}
           for g, rs in tally.items()]
    out.sort(key=lambda x: (-len(x["reasons"]) - len(x["your_evidence"]), list(config.GOALS).index(x["goal"])))
    return out
