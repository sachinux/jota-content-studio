import json
from datetime import datetime, timezone

import httpx
import pytest

from jota.youtube import Cache, Client, DiscoveryError, load_key, parse_duration

KEY = "AIzaSECRET-never-log-me"
NOW = datetime(2026, 12, 29, tzinfo=timezone.utc)


def handler_factory(log, search_items=None, video_items=None, status=200, body=None, raise_exc=None):
    def handler(req: httpx.Request):
        log.append(req)
        if raise_exc:
            raise raise_exc
        if status != 200:
            return httpx.Response(status, json=body or {})
        p = req.url.path
        if p.endswith("/search"):
            return httpx.Response(200, json={"items": search_items if search_items is not None else [{"id": {"videoId": "dQw4w9WgXcQ"}}]})
        if p.endswith("/videos"):
            return httpx.Response(200, json={"items": video_items if video_items is not None else [{
                "id": "dQw4w9WgXcQ",
                "snippet": {"publishedAt": "2026-12-27T10:00:00Z", "title": "t", "channelId": "C1", "channelTitle": "Chan"},
                "contentDetails": {"duration": "PT45S"},
                "statistics": {"viewCount": "1200", "commentCount": "0"},
            }, {
                "id": "LONGVIDEO001", "snippet": {"publishedAt": "2026-12-27T10:00:00Z", "channelId": "C1"},
                "contentDetails": {"duration": "PT4M"}, "statistics": {"viewCount": "5"}}]})
        if p.endswith("/channels"):
            return httpx.Response(200, json={"items": [{"id": "C1", "statistics": {"hiddenSubscriberCount": True}}]})
        return httpx.Response(404)
    return handler


def client(log, **kw):
    return Client(KEY, transport=httpx.MockTransport(handler_factory(log, **kw)))


def test_request_shape_and_key_never_in_url():
    log = []
    vids = client(log).search("chai break", 7, NOW)
    s = log[0]
    assert s.url.path.endswith("/search")
    q = dict(s.url.params)
    assert q["type"] == "video" and q["videoDuration"] == "short" and q["regionCode"] == "IN" and q["order"] == "viewCount"
    assert q["maxResults"] == "25" and q["publishedAfter"] == "2026-12-22T00:00:00Z"
    assert all(KEY not in str(r.url) for r in log) and log[0].headers["x-goog-api-key"] == KEY
    assert len(log) == 3  # search, videos, channels


def test_filters_over_180s_and_keeps_hidden_counts_null():
    v = client([]).search("x", 7, NOW)
    assert [x.video_id for x in v] == ["dQw4w9WgXcQ"]
    assert v[0].likes is None and v[0].comments == 0 and v[0].subscribers is None and v[0].duration_s == 45


def test_missing_key():
    with pytest.raises(DiscoveryError) as e:
        Client(None, transport=httpx.MockTransport(lambda r: httpx.Response(200))).search("x", 7)
    assert e.value.kind == "no_key"


@pytest.mark.parametrize("status,body,kind", [
    (403, {"error": {"errors": [{"reason": "quotaExceeded"}]}}, "quota"),
    (400, {"error": {"errors": [{"reason": "keyInvalid"}]}}, "invalid_key"),
    (500, {}, "failed"),
])
def test_error_kinds_and_no_key_leak(status, body, kind):
    with pytest.raises(DiscoveryError) as e:
        client([], status=status, body=body).search("x", 7)
    assert e.value.kind == kind and KEY not in str(e.value)


def test_timeout_and_network_errors_do_not_leak_url():
    with pytest.raises(DiscoveryError) as e:
        client([], raise_exc=httpx.ReadTimeout("slow https://x?key=" + KEY)).search("x", 7)
    assert e.value.kind == "timeout" and KEY not in str(e.value)
    with pytest.raises(DiscoveryError) as e:
        client([], raise_exc=httpx.ConnectError("boom " + KEY)).search("x", 7)
    assert e.value.kind == "failed" and KEY not in str(e.value)


def test_empty_results():
    with pytest.raises(DiscoveryError) as e:
        client([], search_items=[]).search("x", 7)
    assert e.value.kind == "empty"
    with pytest.raises(DiscoveryError) as e:
        client([], video_items=[]).search("x", 7)
    assert e.value.kind == "empty"


def test_cache_prevents_repeat_requests_and_failures_are_not_cached():
    log = []
    c, cache = client(log), Cache()
    for _ in range(3):
        cache.get_or_fetch(("q", 7), lambda: c.search("q", 7, NOW))
    assert len(log) == 3
    cache2, calls = Cache(), []

    def flaky():
        calls.append(1)
        if len(calls) == 1:
            raise DiscoveryError("timeout", "t")
        return ["ok"]
    with pytest.raises(DiscoveryError):
        cache2.get_or_fetch("k", flaky)
    assert cache2.get_or_fetch("k", flaky)[1] == ["ok"] and len(calls) == 2


def test_refresh_known_ids_skips_search():
    log = []
    client(log).videos(["dQw4w9WgXcQ"])
    assert not any(r.url.path.endswith("/search") for r in log)


@pytest.mark.parametrize("iso,s", [("PT45S", 45), ("PT1M30S", 90), ("PT3M", 180), ("PT1H", 3600), ("P0D", None), ("junk", None)])
def test_parse_duration(iso, s):
    assert parse_duration(iso) == s


def test_key_loading(tmp_path, monkeypatch):
    monkeypatch.delenv("YOUTUBE_API_KEY", raising=False)
    env = tmp_path / ".env"
    assert load_key(env) is None
    env.write_text("# c\nYOUTUBE_API_KEY=\n")
    assert load_key(env) is None
    env.write_text('YOUTUBE_API_KEY="abc123"\n')
    assert load_key(env) == "abc123"
    monkeypatch.setenv("YOUTUBE_API_KEY", "fromenv")
    assert load_key(env) == "fromenv"
