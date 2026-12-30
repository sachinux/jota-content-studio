"""Local, read-only connectors for Explore. Integrated from docs/learning-update/discovery.py (release 1.2).

Differences from the supplied adapter, all additive:
- .env is read from the project root, not the current directory.
- discover() takes an optional language and per-query ordering, and returns lane names.
- Starter topics are grouped into familiar / adjacent / wildcard so every search mixes three interests.
Nothing here is persisted. Results are ephemeral and never exported to a model.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import os
import re
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from . import config

FAMILIAR = ("Indian sibling comedy", "Indian family humour", "office POV India")
ADJACENT = ("street cricket India", "Indian commute stories", "quiet acts of kindness")
WILDCARD = ("food texture ASMR", "visual storytelling silent comedy", "unexpected endings short film")
TOPICS = FAMILIAR + ADJACENT + WILDCARD
TRENDING_CATEGORIES = {"23": "Comedy", "24": "Entertainment", "22": "People & Blogs"}
YT = "https://youtube.googleapis.com/youtube/v3/"
LANGUAGES = {"Any": None, "English": "en", "Hindi": "hi", "Tamil": "ta", "Telugu": "te", "Marathi": "mr", "Bengali": "bn"}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def secret(name: str, env_file: Path | None = None) -> str:
    value = os.getenv(name, "").strip()
    path = env_file or (config.ROOT / ".env")
    if not value and path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            k, _, v = line.partition("=")
            if k.strip() == name:
                value = v.strip().strip('"').strip("'")
    if not value or re.search(r"\s", value):
        raise RuntimeError("Set " + name + " locally before connecting.")
    return value


def has_secret(name: str) -> bool:
    try:
        secret(name)
        return True
    except RuntimeError:
        return False


def get(url, params, headers):
    try:
        req = Request(url + "?" + urlencode(params), headers=headers)
        with build_opener(NoRedirect()).open(req, timeout=15) as r:
            return json.loads(r.read(5000000))
    except HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}. Check API access, key restrictions and quota.") from None
    except (OSError, ValueError):
        raise RuntimeError("Connection or response error. Check service access.") from None


def seconds(duration):
    m = re.fullmatch(r"PT(?:(\d+)M)?(?:(\d+)S)?", duration or "")
    return int(m[1] or 0) * 60 + int(m[2] or 0) if m else 0


def starter_queries(rotation: int = 0) -> list[str]:
    """One familiar, one adjacent, one wildcard topic. Rotation walks each list."""
    return [FAMILIAR[rotation % 3], ADJACENT[rotation % 3], WILDCARD[rotation % 3]]


def _text(v):
    """YouTube returns titles with HTML entities (&quot; &amp;). Decode once; the UI escapes for display."""
    return html.unescape(v) if isinstance(v, str) else v


def _row(x: dict, vid: str, query: str, lane: str):
    """One public short-video candidate, or None. Counts the provider hides stay None, never 0."""
    n = seconds(x.get("contentDetails", {}).get("duration"))
    if not 0 < n <= 180 or x.get("status", {}).get("privacyStatus") != "public":
        return None
    sn, st = x.get("snippet", {}), x.get("statistics", {})
    return dict(platform="YouTube", kind="short video candidate", query=query, lane=lane, video_id=vid,
                url="https://www.youtube.com/watch?v=" + vid, title=_text(sn.get("title")), creator=_text(sn.get("channelTitle")),
                channel_id=sn.get("channelId"), subscribers=None, published=sn.get("publishedAt"), duration=n,
                metrics={k: st.get(k) for k in ("viewCount", "likeCount", "commentCount")})


def _add_subscribers(rows: list, fetch, auth, errors: list) -> None:
    """Public subscriber counts, one batched call. Hidden counts stay None."""
    ids = sorted({r["channel_id"] for r in rows if r.get("channel_id") and re.fullmatch(r"[\w-]{10,40}", r["channel_id"])})
    if not ids:
        return
    try:
        subs = {}
        for i in range(0, len(ids), 50):
            data = fetch(YT + "channels", dict(part="statistics", id=",".join(ids[i:i + 50])), auth)
            for it in data.get("items", []):
                st = it.get("statistics", {})
                sc = st.get("subscriberCount")
                subs[it.get("id")] = None if st.get("hiddenSubscriberCount") or not str(sc).isdigit() else int(sc)
        for r in rows:
            r["subscribers"] = subs.get(r.get("channel_id"))
    except RuntimeError as exc:
        errors.append("Subscriber counts: " + str(exc))


def discover(queries=None, rotation=0, days=7, *, fetch=get, key=None, language=None, modes=None, include_trending=False,
             labels=None, skip_ids=()):
    """Returns source rows in provider order, interleaved across queries.

    modes: ordering per query, 'viewCount' (Popular) or 'date' (Recent). Default is Popular, Popular, Recent.
    labels: {query: {"bucket":..., "origin":...}} copied onto each row so the UI can say where a search came from.
    skip_ids: video IDs already seen, left out of the result (duplicate prevention).
    """
    auth = {"X-Goog-Api-Key": key or secret("YOUTUBE_API_KEY")}
    if days not in (7, 30):
        raise ValueError("Choose 7 or 30 days")
    queries = (queries or starter_queries(rotation))[:6]
    modes = list(modes or ("viewCount", "viewCount", "date"))
    modes += [modes[i % 3 if len(modes) >= 3 else 0] for i in range(len(modes), len(queries))]
    labels, skip_ids = labels or {}, set(skip_ids)
    now = dt.datetime.now(dt.timezone.utc)
    after = (now - dt.timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    lanes, errors = [], []
    for i, q in enumerate(queries):
        order = modes[i]
        params = dict(q=q, part="snippet", type="video", regionCode="IN", publishedAfter=after,
                      videoDuration="short", maxResults=15, order=order)
        if language:
            params["relevanceLanguage"] = language
        try:
            data = fetch(YT + "search", params, auth)
            lanes.append([(v["id"]["videoId"], q, "Recent" if order == "date" else "Popular")
                          for v in data.get("items", []) if v.get("id", {}).get("videoId")])
        except RuntimeError as exc:
            errors.append(str(exc))
            break  # do not hammer a service that just refused
    ordered = {}
    for idx in range(15):
        for lane in lanes:
            if idx < len(lane):
                vid, q, mode = lane[idx]
                if re.fullmatch(r"[a-zA-Z0-9_-]{11}", vid) and vid not in skip_ids:
                    ordered.setdefault(vid, (q, mode))
    rows = []
    if ordered:
        try:
            result = fetch(YT + "videos", dict(part="snippet,contentDetails,statistics,status",
                                               id=",".join(ordered)), auth)
            by_id = {x["id"]: x for x in result.get("items", [])}
            for vid, (q, mode) in ordered.items():
                row = _row(by_id.get(vid, {}), vid, q, mode)
                if row:
                    row.update(labels.get(q, {"bucket": "adjacent", "origin": "seed"}))
                    rows.append(row)
        except RuntimeError as exc:
            errors.append(str(exc))
    if include_trending:
        seen = {r["video_id"] for r in rows} | skip_ids
        for cat, name in TRENDING_CATEGORIES.items():
            try:
                result = fetch(YT + "videos", dict(part="snippet,contentDetails,statistics,status", chart="mostPopular",
                                                   regionCode="IN", videoCategoryId=cat, maxResults=50), auth)
            except RuntimeError as exc:
                errors.append(f"Trending chart ({name}): {exc}")
                continue
            for x in result.get("items", []):
                vid = x.get("id", "")
                if vid in seen or not re.fullmatch(r"[a-zA-Z0-9_-]{11}", vid):
                    continue
                row = _row(x, vid, "YouTube trending chart: " + name, "Trending")
                if row:
                    row.update(bucket="emerging", origin="chart")
                    seen.add(vid)
                    rows.append(row)
    _add_subscribers(rows, fetch, auth, errors)
    return dict(rows=rows, errors=errors, fetched_utc=now.isoformat(), queries=queries)


def instagram_dataset(*, fetch=get):
    """Read-only GET of an existing permitted Apify dataset. Never launches a scraper. Not live discovery."""
    dataset = secret("APIFY_DATASET_ID")
    if not re.fullmatch("[a-zA-Z0-9_-]+", dataset):
        raise RuntimeError("Invalid dataset identifier")
    records = fetch("https://api.apify.com/v2/datasets/" + dataset + "/items",
                    dict(limit=30, clean="true", format="json"),
                    {"Authorization": "Bearer " + secret("APIFY_TOKEN")})
    if not isinstance(records, list):
        raise RuntimeError("Unexpected dataset format")
    rows = {}
    for x in records:
        if not isinstance(x, dict):
            continue
        m = re.fullmatch(r"https://(?:www\.)?instagram\.com/reel/([\w-]+)/?(?:\?.*)?", str(x.get("url", "")))
        if m:
            rows[m[1]] = dict(platform="Instagram", kind="Imported Reel link, unverified", content_id=m[1],
                              url="https://www.instagram.com/reel/" + m[1] + "/", published=x.get("timestamp"))
    return list(rows.values())


def save_secret(name: str, value: str, env_file: Path | None = None) -> None:
    """Write a key into the git-ignored .env, leaving other lines intact. Never echoes or logs the value."""
    value = (value or "").strip().strip('"').strip("'")
    if name not in ("YOUTUBE_API_KEY", "APIFY_DATASET_ID", "APIFY_TOKEN", "GEMINI_API_KEY"):
        raise RuntimeError("Unknown setting.")
    if not value or re.search(r"\s", value) or len(value) > 300:
        raise RuntimeError("That does not look like a key. Paste it with no spaces.")
    path = env_file or (config.ROOT / ".env")
    lines = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    out, done = [], False
    for line in lines:
        if line.partition("=")[0].strip() == name:
            out.append(f"{name}={value}")
            done = True
        else:
            out.append(line)
    if not done:
        out.append(f"{name}={value}")
    path.write_text("\n".join(out) + "\n", encoding="utf-8")
    path.chmod(0o600)


def fetch_comments(video_id: str, limit: int = 50, fetch=None, key: str | None = None) -> list[str]:
    """Top public comments as plain text (1 quota unit). Needs the YouTube key. Raises RuntimeError with a safe message."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id or ""):
        raise RuntimeError("Not a valid YouTube video ID.")
    auth = {"X-Goog-Api-Key": key or secret("YOUTUBE_API_KEY")}
    data = (fetch or get)(YT + "commentThreads", dict(part="snippet", videoId=video_id, maxResults=min(max(limit, 1), 100),
                                                     order="relevance", textFormat="plainText"), auth)
    out = []
    for it in data.get("items", []):
        text = (((it.get("snippet") or {}).get("topLevelComment") or {}).get("snippet") or {}).get("textDisplay")
        if isinstance(text, str) and text.strip():
            out.append(text)
    return out[:limit]
