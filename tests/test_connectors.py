"""The supplied adapter's own tests, ported, plus extra cases. All fixture-based: no network."""
import pytest

from jota import connectors as c

IDS = ["a" * 11, "b" * 11, "c" * 11]


def fake_ok(url, p, h):
    if url.endswith("/search"):
        return {"items": [{"id": {"videoId": v}} for v in IDS]}
    return {"items": [dict(id=v, contentDetails={"duration": d}, status={"privacyStatus": s},
                           snippet={"title": "t", "channelTitle": "ch", "publishedAt": "2026-12-28T00:00:00Z"})
                      for v, d, s in zip(IDS, ["PT1M", "PT4M", "PT55S"], ["public", "public", "private"])]}


def test_length():
    assert c.seconds("PT3M") == 180 and c.seconds("PT1H") == 0


def test_filter_and_hidden_counts_stay_none():
    r = c.discover(fetch=fake_ok, key="fixture")
    assert len(r["rows"]) == 1 and r["rows"][0]["metrics"]["likeCount"] is None
    assert r["rows"][0]["video_id"] == "a" * 11


def test_error_is_reported_and_stops_further_searches():
    calls = []

    def fail(*a):
        calls.append(a)
        raise RuntimeError("denied")
    r = c.discover(fetch=fail, key="fixture")
    assert r["errors"] == ["denied"] and r["rows"] == [] and len(calls) == 1


def test_partial_failure_keeps_earlier_lanes():
    state = {"n": 0}

    def flaky(url, p, h):
        if url.endswith("/search"):
            state["n"] += 1
            if state["n"] == 2:
                raise RuntimeError("HTTP 429. Check API access, key restrictions and quota.")
            return {"items": [{"id": {"videoId": IDS[0]}}]}
        return fake_ok(url, p, h)
    r = c.discover(fetch=flaky, key="fixture")
    assert len(r["rows"]) == 1 and len(r["errors"]) == 1


def test_three_lanes_mix_three_topics_and_rotate():
    seen = []
    c.discover(fetch=lambda u, p, h: (seen.append(p) or {"items": []}) if u.endswith("/search") else {"items": []}, key="x", rotation=1)
    qs = [p["q"] for p in seen]
    assert qs == [c.FAMILIAR[1], c.ADJACENT[1], c.WILDCARD[1]]
    assert [p["order"] for p in seen] == ["viewCount", "viewCount", "date"]
    assert not any("food" in q for q in qs[:2])
    assert c.starter_queries(0) != c.starter_queries(1)


def test_language_and_topic_options():
    seen = []
    c.discover(queries=["chai"], modes=["viewCount"], language="hi", key="x",
               fetch=lambda u, p, h: (seen.append(p) or {"items": []}) if u.endswith("/search") else {"items": []})
    assert len(seen) == 1 and seen[0]["relevanceLanguage"] == "hi" and seen[0]["regionCode"] == "IN"


def test_interleaves_and_dedupes_across_queries():
    order = {}

    def f(url, p, h):
        if url.endswith("/search"):
            ids = {"q1": ["a" * 11, "b" * 11], "q2": ["c" * 11, "a" * 11], "q3": ["d" * 11]}[p["q"]]
            return {"items": [{"id": {"videoId": i}} for i in ids]}
        order["ids"] = p["id"].split(",")
        return {"items": []}
    c.discover(queries=["q1", "q2", "q3"], fetch=f, key="x")
    assert order["ids"] == ["a" * 11, "c" * 11, "d" * 11, "b" * 11]


def test_bad_window_and_missing_key(monkeypatch, tmp_path):
    with pytest.raises(ValueError):
        c.discover(days=3, key="x", fetch=fake_ok)
    monkeypatch.delenv("YOUTUBE_API_KEY", raising=False)
    monkeypatch.setattr(c.config, "ROOT", tmp_path)
    with pytest.raises(RuntimeError, match="YOUTUBE_API_KEY"):
        c.discover(fetch=fake_ok)
    assert c.has_secret("YOUTUBE_API_KEY") is False


def test_instagram_dataset_dedupes_and_labels_unverified(monkeypatch):
    monkeypatch.setattr(c, "secret", lambda name, env_file=None: "fixture")
    recs = [{"url": "https://www.instagram.com/reel/abc/?igsh=x"}, {"url": "https://instagram.com/reel/abc/"},
            {"url": "https://instagram.com/p/xyz/"}, "junk"]
    rows = c.instagram_dataset(fetch=lambda *a: recs)
    assert len(rows) == 1 and "unverified" in rows[0]["kind"] and rows[0]["url"].endswith("/reel/abc/")


def test_get_sanitises_http_errors(monkeypatch):
    from urllib.error import HTTPError
    import io

    class Boom:
        def open(self, *a, **k):
            raise HTTPError("https://x?key=SECRET", 403, "no", {}, io.BytesIO())
    monkeypatch.setattr(c, "build_opener", lambda *a: Boom())
    with pytest.raises(RuntimeError) as e:
        c.get("https://x", {"key": "SECRET"}, {})
    assert "SECRET" not in str(e.value) and "403" in str(e.value)


def test_fetch_comments_uses_header_key_and_returns_plain_text():
    seen = {}

    def fake(url, params, headers):
        seen.update(url=url, params=params, headers=headers)
        return {"items": [{"snippet": {"topLevelComment": {"snippet": {"textDisplay": "Looks tasty"}}}},
                          {"snippet": {"topLevelComment": {"snippet": {"textDisplay": "  "}}}}, {"snippet": {}}]}
    out = c.fetch_comments("4G8GPhvmvkI", fetch=fake, key="k-123")
    assert out == ["Looks tasty"]
    assert seen["headers"] == {"X-Goog-Api-Key": "k-123"} and "k-123" not in str(seen["params"]) and seen["url"].endswith("commentThreads")
    with pytest.raises(RuntimeError):
        c.fetch_comments("../bad", fetch=fake, key="k")


def test_provider_titles_are_decoded_once_and_still_escaped_by_the_ui():
    x = {"contentDetails": {"duration": "PT30S"}, "status": {"privacyStatus": "public"},
         "snippet": {"title": "POV: boss says &quot;Nobody leaves!&quot; &amp; more &lt;b&gt;", "channelTitle": "Khaane &amp; Baat"},
         "statistics": {}}
    row = c._row(x, "abcdefghijk", "q", "Popular")
    assert row["title"] == 'POV: boss says "Nobody leaves!" & more <b>' and row["creator"] == "Khaane & Baat"
    from ui.common import safe
    assert "<b>" not in safe(row["title"]) and "&amp;amp;" not in safe(row["title"]).replace("\\", "")
