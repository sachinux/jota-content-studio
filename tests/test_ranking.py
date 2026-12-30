from datetime import datetime, timedelta, timezone

import pytest

from jota.ranking import INSUFFICIENT, Candidate, observed_change, percentiles, rank_cohort

NOW = datetime(2026, 12, 29, tzinfo=timezone.utc)


def cand(i, views, hours=48, likes=10, comments=2, subs=1000, fit=None, platform="youtube"):
    return Candidate(f"v{i}", platform, views, NOW - timedelta(hours=hours), likes, comments, subs, fit)


def test_percentiles_average_ties():
    p = percentiles({"a": 1, "b": 2, "c": 2, "d": 3})
    assert p == {"a": 0.0, "b": pytest.approx(0.5), "c": pytest.approx(0.5), "d": 1.0}


def test_ranking_orders_and_reports_coverage():
    cands = [cand(i, 1000 * (i + 1), likes=10 * (i + 1)) for i in range(6)]
    out = rank_cohort(cands, NOW, 30 * 24)
    assert out[0].key == "v5" and out[0].score > out[-1].score
    assert all(r.status == "ranked" for r in out)
    assert out[0].coverage == pytest.approx(0.7)  # no JOTA fit (10%) and no YouTube engagement (20%, policy)
    assert all(r.raw["engagement"] is None for r in out)  # likes never feed a YouTube metric
    assert out[0].raw["views_per_hour"] == pytest.approx(6000 / 48)


def test_small_cohort_gives_no_score():
    out = rank_cohort([cand(i, 100 * (i + 1)) for i in range(4)], NOW, 720)
    assert all(r.score is None and r.status == INSUFFICIENT for r in out)


def test_missing_views_unranked_but_present():
    cands = [cand(i, 100 * (i + 1)) for i in range(6)] + [cand(9, None)]
    out = {r.key: r for r in rank_cohort(cands, NOW, 720)}
    assert out["v9"].score is None and out["v9"].status == INSUFFICIENT


def test_zero_denominators_are_unknown_not_zero():
    cands = [cand(i, 100 * (i + 1)) for i in range(5)] + [cand(8, 0, subs=0)]
    out = {r.key: r for r in rank_cohort(cands, NOW, 720)}
    assert out["v8"].raw["views_per_subscriber"] is None and out["v8"].raw["engagement"] is None
    assert out["v8"].raw["views_per_hour"] == 0.0  # zero views is a real zero


def test_hidden_likes_leave_engagement_out():
    cands = [cand(i, 100 * (i + 1)) for i in range(5)] + [cand(7, 900, likes=None)]
    out = {r.key: r for r in rank_cohort(cands, NOW, 720)}
    assert out["v7"].raw["engagement"] is None and "engagement" not in out["v7"].parts


def test_platforms_never_mixed():
    with pytest.raises(ValueError):
        rank_cohort([cand(1, 10), cand(2, 20, platform="instagram")], NOW, 720)


def test_age_under_one_hour_uses_one_hour():
    c = Candidate("x", "youtube", 120, NOW - timedelta(minutes=10))
    from jota.ranking import raw_metrics
    assert raw_metrics(c, NOW, 168)["views_per_hour"] == 120


def test_observed_change_separate_and_needs_an_hour():
    t0 = NOW
    assert observed_change([(t0, 100)]) is None
    assert observed_change([(t0, 100), (t0 + timedelta(minutes=30), 150)]) is None
    assert observed_change([(t0, 100), (t0 + timedelta(hours=2), 300), (t0 + timedelta(hours=1), None)]) == 100
