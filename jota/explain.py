"""Explainable ranking for Explore. Chooses what to inspect. Never decides which JOTA idea wins.

Uses jota/ranking.py (Discovery.md formula). A cohort is one search and lane, so videos are only
compared with videos found by the same query in the same window. Nothing here is stored.
"""
from __future__ import annotations

from datetime import datetime, timezone

from . import ranking

LABEL = {
    "views_per_hour": "views per hour (lifetime average, not growth)",
    "views_per_subscriber": "views compared with the channel\u2019s subscribers",
    "engagement": "likes and comments per view",
    "recency": "how recently it was published",
}
ALWAYS = ("Public counts at fetch time. Compared only with the other results of this same search.",
          "This points to what is worth watching. It does not show why people liked it or what they felt.")


def _int(v):
    return int(v) if isinstance(v, str) and v.isdigit() else None


def _dt(s):
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None


def _reliability(r: ranking.Ranked, cohort_n: int) -> tuple[str, str]:
    present = [m for m in ranking.PERCENTILE_METRICS if m in r.parts]
    if r.status != "ranked":
        return "Not enough data", (f"Only {cohort_n} comparable result(s) in this search, or the video lacks views or a second public indicator.")
    # One fetch shows no growth over time, so the best possible level here is Medium.
    # YouTube likes may not feed a derived metric (developer policy III.E.4.h), so two indicators is the most YouTube can give.
    if r.coverage >= 0.65 and cohort_n >= 10 and len(present) >= 2:
        level = "Medium"
    elif r.coverage >= 0.5:
        level = "Low"
    else:
        level = "Very low"
    return level, (f"{len(present)} of 2 comparison indicators available, {cohort_n} results compared, "
                   f"{round(r.coverage * 100)}% of the formula covered. One search is not a trend, "
                   f"and Medium is the highest possible from a single fetch because growth over time is not observed.")


def _why(row: dict, r: ranking.Ranked, cohort_n: int, hours: float | None) -> tuple[list[str], list[str]]:
    used, missing = [], []
    for m in ("views_per_hour", "views_per_subscriber", "engagement"):
        if m in r.parts:
            used.append(f"{LABEL[m]}: {r.raw[m]:,.3f}".rstrip("0").rstrip(".") + f" \u2014 ahead of {round(r.parts[m] * 100)}% of {cohort_n} results")
        elif m == "engagement":
            missing.append(f"{LABEL[m]}: not used for YouTube (its developer policy bars turning likes into another metric)")
        elif r.raw[m] is None:
            why = {"views_per_hour": "views or date missing",
                   "views_per_subscriber": "subscriber count hidden or unavailable",
                   "engagement": "likes or comments hidden, or no views"}[m]
            missing.append(f"{LABEL[m]}: not available ({why})")
        else:
            missing.append(f"{LABEL[m]}: left out because fewer than {ranking.MIN_OBSERVATIONS} results had it")
    if "recency" in r.parts:
        used.append(f"{LABEL['recency']}: about {hours:,.0f} hours ago")
    missing.append("Your JOTA fit rating: not rated in Explore")
    missing.append("Shares, saves, retention and growth over time: not provided by YouTube or not tracked")
    return used, missing


def rank_explore(rows: list[dict], days: int, now: datetime | None = None) -> list[dict]:
    """Returns one dict per row with rank, score, reliability and plain-language reasons."""
    now = now or datetime.now(timezone.utc)
    cohorts: dict[tuple, list[dict]] = {}
    for row in rows:
        cohorts.setdefault((row["query"], row["lane"]), []).append(row)
    out = []
    for (query, lane), members in cohorts.items():
        cands = [ranking.Candidate(m["video_id"], "youtube", _int(m["metrics"].get("viewCount")), _dt(m["published"]),
                                   _int(m["metrics"].get("likeCount")), _int(m["metrics"].get("commentCount")),
                                   m.get("subscribers")) for m in members]
        ranked = ranking.rank_cohort(cands, now, days * 24)
        by_id = {m["video_id"]: m for m in members}
        pos = 0
        for r in ranked:
            row = by_id[r.key]
            hours = ranking.age_hours(_dt(row["published"]), now)
            level, level_why = _reliability(r, len(members))
            used, missing = _why(row, r, len(members), hours)
            if r.status == "ranked":
                pos += 1
            out.append({"row": row, "query": query, "lane": lane, "cohort_size": len(members),
                        "rank": pos if r.status == "ranked" else None, "score": r.score, "coverage": r.coverage,
                        "reliability": level, "reliability_why": level_why, "because": used, "missing": missing,
                        "caveats": list(ALWAYS), "ranked": r.status == "ranked"})
    return out
