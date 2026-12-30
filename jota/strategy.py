"""Which marketing goals fit JOTA (release 1.5). Evidence only, never a choice.

Each goal is shown with (a) what Brand.md itself says, quoted, and (b) counts from the user's own saved lessons,
reported reactions and measured results. Nothing is selected for the user: a suggestion is a suggestion until clicked.
"""
from __future__ import annotations

import json

from . import config, learn, performance

# Phrases that appear verbatim in context/Brand.md (a test checks this).
BRAND_BASIS = {
    "awareness": "repeat a recognisable cue",
    "attention": "Start with a recognisable moment",
    "product_promotion": "Promotion can show a choice, a habit or a craving",
    "emotion": "Create emotion, tell a small story, build connection",
}
REACTION_GOAL = {"wanted_product": "product_promotion", "got_emotional": "emotion", "stopped_scrolling": "attention",
                 "got_curious": "attention", "watched_again": "awareness"}
WORDS = learn._GOAL_WORDS


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def evidence(conn) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {g: [] for g in config.GOALS}
    pointing = {g: 0 for g in config.GOALS}
    for les in learn.current_lessons(conn):
        if les["status"] != "lesson" or les["verdict"] not in learn.APPROVED:
            continue
        seen = set()
        for text in json.loads(les["payload_json"]).get("possible_goals", []):
            low = text.casefold()
            seen |= {g for g, words in WORDS.items() if any(w in low for w in words)}
        for g in seen:
            pointing[g] += 1
    for g, n in pointing.items():
        if n:
            out[g].append(f"{_plural(n, 'approved lesson')} point to this goal.")
    refs: dict[str, set] = {}
    for r in conn.execute("SELECT ref_id, reactions_json FROM learn_sessions"):
        for k in json.loads(r["reactions_json"]):
            if k in REACTION_GOAL:
                refs.setdefault(k, set()).add(r["ref_id"])
    for k, ids in refs.items():
        out[REACTION_GOAL[k]].append(f"{_plural(len(ids), 'reference')} where you said: {learn.REACTIONS[k]}.")
    for f in performance.summary(conn)["findings"]:
        out[f["best_goal"]].append(f"Your best post on {f['metric']} used this goal ({f['note']})")
    return out


def rank(conn) -> list[dict]:
    """All four goals, most evidence first. `recommended` marks goals with evidence only. None is ever selected."""
    ev = evidence(conn)
    order = list(config.GOALS)
    items = [{"goal": g, "label": config.GOAL_LABEL[g], "help": config.GOAL_HELP[g], "brand": BRAND_BASIS[g],
              "evidence": ev[g], "count": len(ev[g])} for g in order]
    items.sort(key=lambda x: (-x["count"], order.index(x["goal"])))
    for it in items:
        it["recommended"] = it["count"] > 0
    return items
