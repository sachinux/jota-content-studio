"""Gemini client. One explicit click, one request. Key goes in a header, never in a URL, and is never logged.

Sends a canonical YouTube link (built from a validated ID) for Google to read. Nothing is downloaded here.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

import httpx

from . import connectors

BASE = "https://generativelanguage.googleapis.com/v1beta/models/"
MODELS = ["gemini-3.5-flash", "gemini-3.5-flash-lite"]  # first available wins; 404/429/503 falls through
WINDOW_SECONDS = 180  # only the first 3 minutes are read, to keep free-tier use small
TIMEOUT = 150


class GeminiError(RuntimeError):
    """Message is safe to show: it never contains the key or raw provider text."""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind  # key | video | quota | network | blocked | incomplete | server


@dataclass
class Reply:
    text: str
    model: str
    usage: dict = field(default_factory=dict)


def ready() -> bool:
    return connectors.has_secret("GEMINI_API_KEY")


def _key() -> str:
    try:
        return connectors.secret("GEMINI_API_KEY")
    except RuntimeError:
        raise GeminiError("key", "Add your Gemini API key first.") from None


def _redact(s: str, key: str) -> str:
    return s.replace(key, "<key>") if key else s


def _classify(status: int, body: dict, key: str) -> GeminiError | None:
    """None means try the next model."""
    msg = _redact(str((body.get("error") or {}).get("message", "")), key).lower()
    if status in (404, 429, 503):
        return None
    if status in (401, 403) or "api key" in msg:
        return GeminiError("key", "Gemini rejected the key. Check it in AI Studio, or the key may lack access.")
    if status == 400:
        if "video" in msg or "youtube" in msg or "file" in msg or "uri" in msg or "private" in msg:
            return GeminiError("video", "Gemini could not open this video. It may be private, age-restricted, removed or not allowed.")
        return GeminiError("video", "Gemini refused this request. The video may be unavailable to it.")
    if status >= 500:
        return GeminiError("server", "Gemini had a server problem. Try again in a minute.")
    return GeminiError("server", f"Gemini returned an unexpected error ({status}).")


def _first_object(text: str) -> str:
    """Keep only the first JSON object. Gemini sometimes adds text or a second object after it."""
    start = text.find("{")
    if start < 0:
        return text
    try:
        _, end = json.JSONDecoder().raw_decode(text, start)
    except ValueError:
        return text  # not parseable: let the validator report it
    return text[start:end]


def _extract(data: dict) -> str:
    fb = data.get("promptFeedback") or {}
    if fb.get("blockReason"):
        raise GeminiError("blocked", "Gemini blocked this request for safety reasons.")
    cands = data.get("candidates") or []
    if not cands:
        raise GeminiError("blocked", "Gemini returned nothing for this video.")
    c = cands[0]
    parts = (c.get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    reason = c.get("finishReason")
    if reason == "MAX_TOKENS":
        raise GeminiError("incomplete", "Gemini ran out of space before finishing. Try again.")
    if reason in ("SAFETY", "RECITATION", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII") and not text.strip():
        raise GeminiError("blocked", "Gemini would not analyse this video for safety reasons.")
    if not text.strip():
        raise GeminiError("blocked", "Gemini returned an empty answer.")
    return _first_object(text)


def generate(parts: list[dict], *, max_tokens: int = 14000, temperature: float = 0.2,
             client: httpx.Client | None = None, models: list[str] | None = None) -> Reply:
    key = _key()
    body = {"contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"temperature": temperature, "responseMimeType": "application/json",
                                 "maxOutputTokens": max_tokens}}
    http = client or httpx.Client(timeout=TIMEOUT)
    last: GeminiError | None = None
    try:
        for model in (models or MODELS):
            for attempt in (1, 2):
                try:
                    r = http.post(f"{BASE}{model}:generateContent", headers={"x-goog-api-key": key}, json=body)
                except httpx.TimeoutException:
                    last = GeminiError("network", "Gemini took too long. Try again, or try a shorter video.")
                    break
                except httpx.HTTPError:
                    last = GeminiError("network", "Could not reach Gemini. Check the internet connection.")
                    break
                try:
                    data = r.json()
                except ValueError:
                    data = {}
                if r.status_code == 200:
                    return Reply(_extract(data), model, data.get("usageMetadata") or {})
                err = _classify(r.status_code, data, key)
                if err is not None:
                    if err.kind == "server" and attempt == 1:
                        continue  # one retry on a server error
                    raise err
                last = GeminiError("quota" if r.status_code == 429 else "server",
                                   "Gemini free quota is used up for now. Try again later." if r.status_code == 429
                                   else "That Gemini model is not available right now.")
                break
    finally:
        if client is None:
            http.close()
    raise last or GeminiError("server", "Gemini is not available right now.")


def video_part(video_id: str) -> dict:
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id or ""):
        raise GeminiError("video", "Not a valid YouTube video ID.")
    return {"file_data": {"file_uri": f"https://www.youtube.com/watch?v={video_id}"},
            "video_metadata": {"start_offset": "0s", "end_offset": f"{WINDOW_SECONDS}s"}}


def ping(client: httpx.Client | None = None) -> bool:
    """A tiny text request that proves the key and a model work. Returns True or raises GeminiError."""
    generate([{"text": 'Reply with the JSON {"ok": true}.'}], max_tokens=50, client=client)
    return True
