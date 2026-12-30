"""Evidence validation for creative analysis v2. Judges each insight, then the whole.

Nothing is repaired silently. A failing insight is named, with the reason, and the caller decides ready, partial or failed.
Heuristics are labelled as such: they catch common failures, they do not prove an insight is true.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from . import config
from .analysis import _CLAIMS, _PRICE, _norm, seconds
from .formats import load_formats
from .validate import _schema_errors, parse_json

SCHEMA_FILE = "analysis_schema.json"
SECTIONS = ("content_summary", "timestamped_observations", "opening_hook", "attention_mechanisms", "emotional_journey",
            "psychological_triggers", "storytelling_framework", "cinematography_composition", "editing_pacing", "music_sound",
            "cultural_relevance", "sharing_motivation", "possible_marketing_objective", "creative_lessons")
NEVER_OBSERVED = {"emotional_journey", "psychological_triggers", "cultural_relevance", "sharing_motivation",
                  "possible_marketing_objective", "creative_lessons"}
HEDGED = {"psychological_triggers", "emotional_journey", "sharing_motivation", "possible_marketing_objective"}
# Things the app can never know from a video. "heat retention" is fine; "viewer retention" or "prevents drop-off" is not.
UNKNOWABLE = re.compile(r"\b(viewer retention|audience retention|retention (?:rate|curve|graph)|retain(?:s|ed|ing)? (?:the )?(?:viewers?|audience|attention)|"
                        r"watch[- ]?time|average view|view duration|completion rate|drop[- ]?offs?|prevents? (?:viewers? )?(?:from )?(?:leaving|scrolling)|"
                        r"click[- ]?through|ctr|impressions|algorithm(?:ic)? (?:push|boost|favou?r|reward))\b|\d\s?% of (?:the )?(?:viewers|audience|people)", re.I)
HEDGE = re.compile(r"\b(may|might|could|likely|probably|possibly|perhaps|suggests?|appears?|seems?|can|would|potentially)\b", re.I)
CERTAIN = re.compile(r"\b(went viral|will go viral|guarantee[ds]?|proven to|scientifically|viral because|everyone (?:loves|shares)|always works)\b", re.I)
GENERIC = ("engaging content", "captures attention", "grabs attention", "visually appealing", "high quality", "keeps viewers engaged",
           "relatable content", "viewers will love", "creates a connection", "well made", "catchy")
STOP = set("a an the and or of to in on at with for is are was were be it its this that as by from his her their they he she".split())
NO_MUSIC = re.compile(r"\b(no music|without music|silent|no background music|no soundtrack)\b", re.I)
MUSIC = re.compile(r"\b(background music|music track|soundtrack|beat|upbeat|melody|bgm|song|instrumental)\b", re.I)


@dataclass
class Validation:
    schema_errors: list[str] = field(default_factory=list)
    data: dict | None = None
    bad: dict[tuple[str, int], list[str]] = field(default_factory=dict)   # (section, index) -> reasons
    notes: list[str] = field(default_factory=list)                        # whole-analysis problems
    warnings: list[str] = field(default_factory=list)                     # brand and soft flags

    @property
    def usable(self) -> bool:
        return self.data is not None and not self.schema_errors

    @property
    def clean(self) -> bool:
        return self.usable and not self.bad and not self.notes

    def messages(self) -> list[str]:
        out = list(self.schema_errors) + list(self.notes)
        for (sec, i), why in self.bad.items():
            out += [f"{sec}[{i}]: {w}" for w in why]
        return out


def _words(s) -> int:
    return len(str(s).split())


def _content(s: str) -> set[str]:
    return {w for w in re.findall(r"[\w\u0900-\u097f']+", s.casefold()) if w not in STOP and len(w) > 2}


def _span(ts: str) -> tuple[int, int]:
    a, _, b = ts.partition("-")
    s = seconds(a)
    return s, seconds(b) if b else s


def iter_insights(data: dict):
    for sec in SECTIONS:
        for i, x in enumerate(data["sections"].get(sec, [])):
            yield sec, i, x


def _one(sec: str, x: dict, duration: int, comments: list[str]) -> list[str]:
    errs: list[str] = []
    c, ts = x["classification"], x["timestamp"]
    blob = " ".join([x["insight"], x["evidence"], x["creative_takeaway"], x["alternative_explanation"]])
    if ts:
        a, b = _span(ts)
        if a > b:
            errs.append(f"timestamp {ts} ends before it starts")
        if b > duration:
            errs.append(f"timestamp {ts} is outside the {duration} s video")
    if c == "OBSERVED":
        if not ts:
            errs.append("OBSERVED needs a timestamp")
        if sec in NEVER_OBSERVED:
            errs.append(f"{sec.replace('_', ' ')} is interpretation, so it cannot be OBSERVED")
    if c == "EVIDENCED":
        q = _norm(x["evidence"]).strip("\"\u201c\u201d' ")
        if not comments:
            errs.append("EVIDENCED needs supplied comments and there are none")
        elif len(q) < 4 or not any(q in _norm(m) for m in comments):
            errs.append("EVIDENCED quote was not found in the supplied comments")
    if sec == "creative_lessons" and c != "RECOMMENDED":
        errs.append("a creative lesson must be RECOMMENDED")
    if c != "UNKNOWN" and _words(x["evidence"]) < 3:
        errs.append("evidence is missing or too thin")
    if c == "UNKNOWN":
        if _words(x["evidence"]) < 2:
            errs.append("UNKNOWN must say what is missing")
        if x["confidence"] != "Low":
            errs.append("UNKNOWN must have Low confidence")
    if x["confidence"] == "High" and c not in ("OBSERVED", "EVIDENCED"):
        errs.append(f"High confidence is not allowed for {c}")
    if c == "INFERRED" and _words(x["alternative_explanation"]) < 3:
        errs.append("INFERRED needs a real alternative explanation")
    if c != "UNKNOWN" and _words(x["creative_takeaway"]) < 3:
        errs.append("creative takeaway is missing")
    if c != "UNKNOWN":
        m = UNKNOWABLE.search(blob)
        if m:
            errs.append(f"claims something the app cannot know (\u201c{m.group(0)}\u201d)")
        m = CERTAIN.search(blob)
        if m:
            errs.append(f"states a reason or result as fact (\u201c{m.group(0)}\u201d)")
    if sec in HEDGED and c == "INFERRED" and not HEDGE.search(x["insight"]):
        errs.append("an interpretation is worded as fact")
    low = x["insight"].casefold()
    if c != "UNKNOWN" and any(g in low for g in GENERIC):
        rest = _content(re.sub("|".join(map(re.escape, GENERIC)), " ", low))
        if len(rest) < 4:
            errs.append("generic: names no concrete detail")
    return errs


def validate(text: str, comments: list[str] | None = None, cfg: dict | None = None, context_dir: Path | None = None) -> Validation:
    comments = comments or []
    cfg = cfg or {"validation": {"similarity_limit": 0.75}}
    v = Validation()
    data, errs, warns = parse_json(text)
    v.warnings += warns
    if data is None:
        v.schema_errors = errs
        return v
    v.schema_errors = _schema_errors(data, (context_dir or config.CONTEXT_DIR) / SCHEMA_FILE)
    if v.schema_errors:
        return v
    v.data = data
    if data["status"] == "unavailable":
        return v
    duration = data["duration_seconds"] or 180
    if data["duration_seconds"] is None:
        v.notes.append("duration_seconds is missing, so timestamps cannot be checked")
    for sec, i, x in iter_insights(data):
        why = _one(sec, x, duration, comments)
        if why:
            v.bad[(sec, i)] = why
    # order and hook position
    obs = data["sections"]["timestamped_observations"]
    starts = [_span(o["timestamp"])[0] for o in obs if o["timestamp"]]
    if any(not o["timestamp"] for o in obs):
        v.notes.append("every timestamped observation needs a timestamp")
    elif starts != sorted(starts):
        v.notes.append("timestamped observations are not in time order")
    hook = data["sections"]["opening_hook"][0]
    if hook["timestamp"] and _span(hook["timestamp"])[0] > 5:
        v.bad.setdefault(("opening_hook", 0), []).append("the opening hook starts after 5 s")
    # repetition, generic overlap, contradictions
    items = [(s, i, x, _content(x["insight"] + " " + x["creative_takeaway"])) for s, i, x in iter_insights(data)]
    limit = float(cfg["validation"]["similarity_limit"])
    for a in range(len(items)):
        for b in range(a + 1, len(items)):
            (sa, ia, xa, ta), (sb, ib, xb, tb) = items[a], items[b]
            if not ta or not tb:
                continue
            j = len(ta & tb) / len(ta | tb)
            if j >= (0.6 if sa == sb == "creative_lessons" else limit):
                v.bad.setdefault((sb, ib), []).append(f"repeats {sa}[{ia}] (overlap {round(j * 100)}%)")
            if _norm(xa["insight"]) == _norm(xb["insight"]) and xa["classification"] != xb["classification"]:
                v.notes.append(f"{sa}[{ia}] and {sb}[{ib}] say the same thing with different classifications")
    music = data["sections"]["music_sound"]
    if any(NO_MUSIC.search(m["insight"]) for m in music) and any(MUSIC.search(m["insight"]) and not NO_MUSIC.search(m["insight"]) for m in music):
        v.notes.append("music_sound contradicts itself (no music, and music described)")
    if all(x["classification"] == "UNKNOWN" for _, _, x in iter_insights(data)):
        v.notes.append("every insight is UNKNOWN, so nothing was actually analysed")
    # brand compatibility
    formats = load_formats(context_dir)
    for i, o in enumerate(data["jota_opportunities"]):
        if o["format_id"] not in formats:
            v.notes.append(f"jota_opportunities[{i}]: format {o['format_id']} is not in Formats.md")
        text_o = f"{o['why_it_fits']} {o['caution']}"
        if _PRICE.search(text_o):
            v.notes.append(f"jota_opportunities[{i}]: contains a price")
    blob = " ".join(x["creative_takeaway"] for s, i, x in iter_insights(data)) + " " + json.dumps(data["jota_opportunities"])
    for m in sorted({m.group(0).lower() for m in _CLAIMS.finditer(blob)}):
        v.warnings.append(f"Mentions \u201c{m}\u201d. Check it against Brand.md before use.")
    if _PRICE.search(" ".join(x["creative_takeaway"] for s, i, x in iter_insights(data))):
        v.warnings.append("A takeaway mentions a price from the source video. Do not reuse it.")
    return v


def prune(data: dict, bad: dict[tuple[str, int], list[str]]) -> dict:
    """Copy of the payload without the failing insights. Used only for a partial analysis, and the removals are recorded."""
    out = json.loads(json.dumps(data))
    for sec in SECTIONS:
        out["sections"][sec] = [x for i, x in enumerate(data["sections"][sec]) if (sec, i) not in bad]
    return out
