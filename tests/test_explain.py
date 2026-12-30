from datetime import datetime, timezone

from jota import explain

NOW = datetime(2026, 12, 29, tzinfo=timezone.utc)


def row(i, views, likes="10", comments="2", subs=1000, q="topic", lane="Popular", hours=48):
    pub = datetime.fromtimestamp(NOW.timestamp() - hours * 3600, timezone.utc).isoformat().replace("+00:00", "Z")
    return dict(video_id=f"v{i:010d}", title="t", creator="c", url="u", query=q, lane=lane, published=pub, duration=20,
                subscribers=subs, metrics={"viewCount": None if views is None else str(views), "likeCount": likes, "commentCount": comments})


def test_ranked_with_reasons_and_reliability():
    rows = [row(i, 1000 * (i + 1), likes=str(10 * (i + 1))) for i in range(12)]
    out = explain.rank_explore(rows, 7, NOW)
    top = next(o for o in out if o["rank"] == 1)
    assert top["row"]["video_id"] == "v0000000011" and top["reliability"] == "Medium"  # YouTube: two indicators, no JOTA-fit rating
    assert any("ahead of" in b and "views per hour" in b for b in top["because"])
    assert any("JOTA fit" in m for m in top["missing"])
    assert "One search is not a trend" in top["reliability_why"] and "highest possible from a single fetch" in top["reliability_why"]
    assert "does not show why people liked it" in " ".join(top["caveats"])


def test_small_cohort_goes_to_review_queue_not_a_score():
    out = explain.rank_explore([row(i, 100 * (i + 1)) for i in range(4)], 7, NOW)
    assert all(o["score"] is None and o["rank"] is None and o["reliability"] == "Not enough data" for o in out)


def test_hidden_counts_are_explained_not_zeroed():
    rows = [row(i, 1000 * (i + 1)) for i in range(8)] + [row(99, 5000, likes=None, comments=None, subs=None)]
    o = next(x for x in explain.rank_explore(rows, 7, NOW) if x["row"]["video_id"] == "v0000000099")
    assert o["ranked"] is False or o["reliability"] in ("Very low", "Low")
    text = " ".join(o["missing"])
    assert "subscriber count hidden" in text and "not used for YouTube" in text


def test_cohorts_are_separate_per_search_and_lane():
    rows = [row(i, 100 * (i + 1), q="a") for i in range(6)] + [row(10 + i, 9999999 * (i + 1), q="b") for i in range(6)]
    out = explain.rank_explore(rows, 7, NOW)
    assert {o["query"] for o in out} == {"a", "b"}
    assert all(o["cohort_size"] == 6 for o in out)
    assert sorted(o["rank"] for o in out if o["query"] == "a") == [1, 2, 3, 4, 5, 6]


def test_missing_views_is_unranked():
    rows = [row(i, 100 * (i + 1)) for i in range(6)] + [row(50, None)]
    o = next(x for x in explain.rank_explore(rows, 7, NOW) if x["row"]["video_id"] == "v0000000050")
    assert o["score"] is None and any("views or date missing" in m for m in o["missing"])
