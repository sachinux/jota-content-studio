"""What your own posts measured (release 1.5). Reads post_results only. Never invents a trend.

Results are comparable only when metric, platform and denominator label match, so each such group is judged alone.
A group needs MIN_RESULTS results before anything is said. Small samples are labelled as such, never as proof.
"""
from __future__ import annotations

import json
from statistics import median

MIN_RESULTS = 3


def _rows(conn) -> list[dict]:
    q = """SELECT pr.id AS rid, pr.metric, pr.platform, pr.value, pr.denominator_label, pr.denominator_value,
                  i.id AS idea_row_id, i.title, i.format_id, i.medium, p.goal, p.product, b.lesson_id
           FROM post_results pr JOIN ideas i ON i.id = pr.idea_row_id JOIN packets p ON p.id = i.packet_id
           LEFT JOIN briefs b ON b.id = p.brief_id"""
    out = []
    for r in conn.execute(q):
        d = dict(r)
        d["score"] = d["value"] / d["denominator_value"] if d["denominator_value"] else d["value"]
        d["group"] = (d["metric"].strip().casefold(), d["platform"], (d["denominator_label"] or "").strip().casefold())
        out.append(d)
    return out


def _tags(conn, lesson_id) -> list[str]:
    if not lesson_id:
        return []
    r = conn.execute("SELECT tags_json FROM lessons WHERE id=?", (lesson_id,)).fetchone()
    return json.loads(r["tags_json"]) if r else []


def summary(conn) -> dict:
    """{"n": all results, "findings": [...], "tags": [...], "need": results still missing for the largest group}."""
    rows = _rows(conn)
    groups: dict[tuple, list[dict]] = {}
    for r in rows:
        groups.setdefault(r["group"], []).append(r)
    findings, tag_count = [], {}
    for (metric, platform, den), members in groups.items():
        if len(members) < MIN_RESULTS:
            continue
        mid = median(m["score"] for m in members)
        best = max(members, key=lambda m: m["score"])
        label = f"{metric} on {platform}" + (f" per {den}" if den else "")
        findings.append({"metric": label, "n": len(members), "best_title": best["title"], "best_goal": best["goal"],
                         "best_medium": best["medium"], "best_format": best["format_id"],
                         "note": f"{len(members)} posts. A small sample, not proof."})
        for m in members:
            if m["score"] >= mid and m["score"] > min(x["score"] for x in members):
                for t in _tags(conn, m["lesson_id"]):
                    tag_count[t] = tag_count.get(t, 0) + 1
    biggest = max((len(v) for v in groups.values()), default=0)
    return {"n": len(rows), "findings": findings, "need": max(MIN_RESULTS - biggest, 0),
            "tags": [t for t, _ in sorted(tag_count.items(), key=lambda kv: (-kv[1], kv[0]))][:3]}
