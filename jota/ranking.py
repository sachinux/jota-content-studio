"""Explainable reference ranking from Discovery.md. It chooses what to inspect, never which idea wins."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

WEIGHTS = {"views_per_hour": 0.30, "views_per_subscriber": 0.25, "engagement": 0.20, "recency": 0.15, "jota_fit": 0.10}
PERCENTILE_METRICS = ("views_per_hour", "views_per_subscriber", "engagement")
MIN_OBSERVATIONS = 5
INSUFFICIENT = "Insufficient comparison data"
INDEPENDENT = ("These figures and the score are calculated by JOTA Content Studio on its own, independently of YouTube, "
               "from public counts at fetch time. YouTube does not provide them.")


@dataclass
class Candidate:
    key: str
    platform: str
    views: int | None
    published_at: datetime | None
    likes: int | None = None
    comments: int | None = None
    subscribers: int | None = None
    jota_fit: int | None = None  # 0..5, human rating


@dataclass
class Ranked:
    key: str
    score: float | None
    coverage: float
    status: str
    raw: dict = field(default_factory=dict)
    parts: dict = field(default_factory=dict)


def age_hours(published_at: datetime | None, now: datetime) -> float | None:
    if published_at is None:
        return None
    return max((now - published_at).total_seconds() / 3600, 0.0)


def raw_metrics(c: Candidate, now: datetime, window_hours: float) -> dict:
    age = age_hours(c.published_at, now)
    m: dict = {"views_per_hour": None, "views_per_subscriber": None, "engagement": None, "recency": None, "jota_fit": None}
    if c.views is not None and age is not None:
        m["views_per_hour"] = c.views / max(age, 1.0)  # lifetime average
    if c.views is not None and c.subscribers is not None and c.subscribers > 0:
        m["views_per_subscriber"] = c.views / c.subscribers
    # YouTube API Services Developer Policies III.E.4.h: likes from the API must not feed another metric.
    # Engagement is therefore computed for other platforms only (owner-reported figures), never for YouTube.
    if c.platform != "youtube" and c.views is not None and c.views > 0 and c.likes is not None and c.comments is not None:
        m["engagement"] = (c.likes + c.comments) / c.views
    if age is not None and window_hours > 0:
        m["recency"] = max(0.0, 1 - age / window_hours)
    if c.jota_fit is not None:
        m["jota_fit"] = c.jota_fit / 5
    return m


def percentiles(values: dict[str, float]) -> dict[str, float]:
    """(average rank - 1) / (n - 1), ascending, ties share the average rank."""
    items = sorted(values.items(), key=lambda kv: kv[1])
    n = len(items)
    out: dict[str, float] = {}
    i = 0
    while i < n:
        j = i
        while j + 1 < n and items[j + 1][1] == items[i][1]:
            j += 1
        avg_rank = (i + 1 + j + 1) / 2
        for k in range(i, j + 1):
            out[items[k][0]] = (avg_rank - 1) / (n - 1)
        i = j + 1
    return out


def rank_cohort(cands: list[Candidate], now: datetime, window_hours: float) -> list[Ranked]:
    """One cohort = one platform, topic and time window. Mixed platforms are refused."""
    if len({c.platform for c in cands}) > 1:
        raise ValueError("Never compare platforms on one leaderboard.")
    raws = {c.key: raw_metrics(c, now, window_hours) for c in cands}
    pct: dict[str, dict[str, float]] = {}
    for metric in PERCENTILE_METRICS:
        valid = {k: r[metric] for k, r in raws.items() if r[metric] is not None}
        if len(valid) >= MIN_OBSERVATIONS:
            pct[metric] = percentiles(valid)
    out: list[Ranked] = []
    total_w = sum(WEIGHTS.values())
    for c in cands:
        r = raws[c.key]
        parts: dict[str, float] = {}
        for metric in PERCENTILE_METRICS:
            if metric in pct and c.key in pct[metric]:
                parts[metric] = pct[metric][c.key]
        for metric in ("recency", "jota_fit"):
            if r[metric] is not None:
                parts[metric] = r[metric]
        avail = sum(WEIGHTS[m] for m in parts)
        has_core = "views_per_hour" in parts and any(m in parts for m in ("views_per_subscriber", "engagement"))
        if not has_core:
            out.append(Ranked(c.key, None, avail / total_w, INSUFFICIENT, r, parts))
            continue
        score = 100 * sum(WEIGHTS[m] * v for m, v in parts.items()) / avail
        out.append(Ranked(c.key, round(score, 1), avail / total_w, "ranked", r, parts))
    return sorted(out, key=lambda x: (x.score is None, -(x.score or 0)))


def observed_change(snaps: list[tuple[datetime, int | None]]) -> float | None:
    """Views per hour between the first and last snapshot, only if at least an hour apart."""
    pts = sorted((t, v) for t, v in snaps if v is not None)
    if len(pts) < 2:
        return None
    hours = (pts[-1][0] - pts[0][0]).total_seconds() / 3600
    if hours < 1:
        return None
    return (pts[-1][1] - pts[0][1]) / hours
