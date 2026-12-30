"""Normalise platform links to (platform, content_id). Links are never fetched."""
from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit

IG_HOSTS = {"instagram.com", "www.instagram.com", "m.instagram.com"}
YT_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com"}
YT_SHORT_HOSTS = {"youtu.be", "www.youtu.be"}

IG_ID = re.compile(r"[A-Za-z0-9_-]{5,20}")
YT_ID = re.compile(r"[A-Za-z0-9_-]{11}")


class LinkError(ValueError):
    pass


@dataclass(frozen=True)
class Ref:
    platform: str  # instagram | youtube
    content_id: str

    @property
    def canonical_url(self) -> str:
        if self.platform == "instagram":
            return f"https://www.instagram.com/reel/{self.content_id}/"
        return f"https://www.youtube.com/watch?v={self.content_id}"


def parse_link(raw: str) -> Ref:
    raw = (raw or "").strip()
    if not raw or len(raw) > 500 or any(c.isspace() for c in raw):
        raise LinkError("Paste one Instagram or YouTube link.")
    if "://" not in raw:
        raw = "https://" + raw
    try:
        parts = urlsplit(raw)
        port = parts.port
    except ValueError:
        raise LinkError("That link is not valid.") from None
    if parts.scheme not in ("http", "https") or "@" in parts.netloc or port not in (None, 80, 443):
        raise LinkError("That link is not valid.")
    host = (parts.hostname or "").lower()
    segs = [s for s in parts.path.split("/") if s]

    if host in IG_HOSTS:
        # /reel/<id>, /reels/<id>, /p/<id>, /tv/<id>, optionally prefixed by /<username>/
        if segs[:1] == ["share"] or segs[:1] == ["s"]:
            raise LinkError("That is a redirect link. Open it in a browser and copy the address from the address bar.")
        if len(segs) >= 3 and segs[1] in ("reel", "reels", "p", "tv"):
            segs = segs[1:]
        if len(segs) >= 2 and segs[0] in ("reel", "reels", "p", "tv") and IG_ID.fullmatch(segs[1]):
            return Ref("instagram", segs[1])
        raise LinkError("Instagram link must point to a reel or post.")
    if host in YT_HOSTS:
        if segs[:1] == ["watch"]:
            vid = (parse_qs(parts.query).get("v") or [""])[0]
        elif len(segs) >= 2 and segs[0] in ("shorts", "embed", "live", "v"):
            vid = segs[1]
        else:
            vid = ""
        if YT_ID.fullmatch(vid):
            return Ref("youtube", vid)
        raise LinkError("YouTube link must point to one video.")
    if host in YT_SHORT_HOSTS:
        if segs and YT_ID.fullmatch(segs[0]):
            return Ref("youtube", segs[0])
        raise LinkError("YouTube link must point to one video.")
    raise LinkError("Only instagram.com and youtube.com links are accepted.")
