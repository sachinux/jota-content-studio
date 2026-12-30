"""Optional YouTube Data API v3 discovery. Official API only, on a deliberate click.

The API key travels in a header, never in a URL, and is never logged or put in an error message.
"""
from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

from . import config

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

BASE = "https://www.googleapis.com/youtube/v3"
SUGGESTED_QUERIES = ["Indian office humour", "gully cricket", "Indian household comedy", "street food", "chai break",
                     "friendships", "fitness", "food ASMR", "daily frustrations"]
WINDOWS = {"Last 7 days": 7, "Last 30 days": 30}
MAX_SECONDS = 180


class DiscoveryError(Exception):
    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind  # no_key | invalid_key | quota | timeout | failed | empty


def load_key(env_file: Path | None = None) -> str | None:
    key = os.environ.get("YOUTUBE_API_KEY", "").strip()
    if key:
        return key
    path = env_file or (config.ROOT / ".env")
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            m = re.match(r"\s*YOUTUBE_API_KEY\s*=\s*(.*?)\s*$", line)
            if m:
                return m.group(1).strip("\"'") or None
    return None


_DUR = re.compile(r"^P(?:\d+D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$")


def parse_duration(iso: str) -> int | None:
    m = _DUR.match(iso or "")
    if not m or not any(m.groups()):
        return None
    h, mi, s = (int(x or 0) for x in m.groups())
    return h * 3600 + mi * 60 + s


def _count(stats: dict, name: str) -> int | None:
    v = stats.get(name)
    return int(v) if isinstance(v, str) and v.isdigit() else None  # hidden or absent stays None


@dataclass
class Video:
    video_id: str
    title: str
    channel_id: str
    channel_title: str
    published_at: datetime
    duration_s: int | None
    views: int | None
    likes: int | None
    comments: int | None
    subscribers: int | None = None

    @property
    def url(self) -> str:
        return f"https://www.youtube.com/watch?v={self.video_id}"


class Client:
    def __init__(self, key: str | None, transport: httpx.BaseTransport | None = None, timeout: float = 10.0):
        self._key = key
        self._http = httpx.Client(base_url=BASE, timeout=timeout, transport=transport)
        self.requests = 0

    def close(self):
        self._http.close()

    def _get(self, path: str, params: dict) -> dict:
        if not self._key:
            raise DiscoveryError("no_key", "No YouTube key is set. Manual references still work.")
        self.requests += 1
        try:
            r = self._http.get(path, params=params, headers={"X-Goog-Api-Key": self._key})
        except httpx.TimeoutException:
            raise DiscoveryError("timeout", "YouTube did not answer in time. Try again.") from None
        except httpx.HTTPError:
            raise DiscoveryError("failed", "Could not reach YouTube. Check the connection and try again.") from None
        if r.status_code == 200:
            try:
                return r.json()
            except ValueError:
                raise DiscoveryError("failed", "YouTube sent an unreadable answer.") from None
        reason = ""
        try:
            reason = (r.json().get("error", {}).get("errors") or [{}])[0].get("reason", "")
        except Exception:
            pass
        if reason in ("quotaExceeded", "dailyLimitExceeded", "rateLimitExceeded", "userRateLimitExceeded"):
            raise DiscoveryError("quota", "YouTube quota is used up. Try again after it resets.")
        if reason in ("keyInvalid", "API_KEY_INVALID") or r.status_code in (400, 401) or (r.status_code == 403 and reason in ("forbidden", "accessNotConfigured", "ipRefererBlocked")):
            raise DiscoveryError("invalid_key", "YouTube rejected the key. Check YOUTUBE_API_KEY and that Data API v3 is enabled.")
        raise DiscoveryError("failed", f"YouTube returned an error ({r.status_code}). Try again later.")

    def search(self, query: str, days: int, now: datetime | None = None) -> list[Video]:
        now = now or datetime.now(timezone.utc)
        after = (now - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
        data = self._get("/search", {
            "part": "snippet", "type": "video", "videoDuration": "short", "regionCode": "IN", "publishedAfter": after,
            "order": "viewCount", "maxResults": 25, "q": query,
        })
        ids = [i["id"]["videoId"] for i in data.get("items", []) if i.get("id", {}).get("videoId")]
        if not ids:
            raise DiscoveryError("empty", "No short videos found for that query and window.")
        vids = self.videos(ids)
        if not vids:
            raise DiscoveryError("empty", "None of the results were available as short video candidates.")
        return vids

    def videos(self, ids: list[str]) -> list[Video]:
        """Batch videos.list and channels.list. Also used to refresh known IDs without a new search."""
        out: dict[str, Video] = {}
        for i in range(0, len(ids), 50):
            data = self._get("/videos", {"part": "snippet,contentDetails,statistics", "id": ",".join(ids[i:i + 50])})
            for it in data.get("items", []):
                sn, st = it.get("snippet", {}), it.get("statistics", {})
                dur = parse_duration(it.get("contentDetails", {}).get("duration", ""))
                if dur is None or dur > MAX_SECONDS:
                    continue
                try:
                    pub = datetime.fromisoformat(sn["publishedAt"].replace("Z", "+00:00"))
                except (KeyError, ValueError):
                    continue
                out[it["id"]] = Video(it["id"], sn.get("title", ""), sn.get("channelId", ""), sn.get("channelTitle", ""),
                                      pub, dur, _count(st, "viewCount"), _count(st, "likeCount"), _count(st, "commentCount"))
        chans = sorted({v.channel_id for v in out.values() if v.channel_id})
        subs: dict[str, int | None] = {}
        for i in range(0, len(chans), 50):
            data = self._get("/channels", {"part": "statistics", "id": ",".join(chans[i:i + 50])})
            for it in data.get("items", []):
                st = it.get("statistics", {})
                subs[it["id"]] = None if st.get("hiddenSubscriberCount") else _count(st, "subscriberCount")
        for v in out.values():
            v.subscribers = subs.get(v.channel_id)
        return [out[i] for i in ids if i in out]


class Cache:
    """Survives UI reruns. A failed call is never cached, so retry is safe."""

    def __init__(self):
        self._d: dict = {}

    def get_or_fetch(self, key, fetch):
        if key not in self._d:
            self._d[key] = (datetime.now(timezone.utc), fetch())
        return self._d[key]
