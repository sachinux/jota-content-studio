"""Validate a returned ideas.json: JSON Schema draft 2020-12 plus Acceptance.md semantic checks.

Nothing here executes content from the file. It is parsed with json only.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from jsonschema import Draft202012Validator

from . import config
from .formats import load_formats


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    data: dict | None = None

    @property
    def ok(self) -> bool:
        return not self.errors and self.data is not None


@lru_cache(maxsize=4)
def _validator(path: str) -> Draft202012Validator:
    schema = json.loads(Path(path).read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def schema_text(context_dir: Path | None = None) -> str:
    return ((context_dir or config.CONTEXT_DIR) / "Output.schema.json").read_text(encoding="utf-8")


def _no_duplicate_keys(pairs):
    seen: dict = {}
    for k, v in pairs:
        if k in seen:
            raise ValueError(f"duplicate key \u201c{k}\u201d")
        seen[k] = v
    return seen


_FENCE = re.compile(r"^\s*```[a-zA-Z]*\s*\n(.*)\n```\s*$", re.S)


def parse_json(text: str) -> tuple[dict | None, list[str], list[str]]:
    warnings: list[str] = []
    if text is None or not text.strip():
        return None, ["Nothing to import. Paste the JSON or load ideas.json."], warnings
    if len(text.encode("utf-8")) > config.MAX_IMPORT_BYTES:
        return None, ["File is larger than 1 MB. Import refused."], warnings
    m = _FENCE.match(text)
    if m:
        text = m.group(1)
        warnings.append("Markdown code fence removed. Ask for raw JSON next time.")
    try:
        data = json.loads(text, object_pairs_hook=_no_duplicate_keys)
    except ValueError as exc:
        return None, [f"Not valid JSON: {exc}"], warnings
    if not isinstance(data, dict):
        return None, ["Top level must be a JSON object."], warnings
    return data, [], warnings


def _loc(err) -> str:
    path = ".".join(str(p) for p in err.absolute_path) or "(root)"
    return path


def _schema_errors(data: dict, schema_path: Path) -> list[str]:
    out = []
    for err in sorted(_validator(str(schema_path)).iter_errors(data), key=lambda e: list(map(str, e.absolute_path))):
        if err.validator == "oneOf" and err.context:
            # Report the branch that matches the declared medium, not both.
            medium = None
            try:
                inst = err.instance
                medium = inst.get("medium") if isinstance(inst, dict) else None
            except Exception:
                pass
            want = {"static": 0, "video": 1}.get(medium)
            sub = [c for c in err.context if want is None or _branch(c) == want] or list(err.context)
            for c in sub[:6]:
                out.append(f"{_loc(c)}: {c.message[:200]}")
            continue
        out.append(f"{_loc(err)}: {err.message[:200]}")
    # dedupe, keep order
    seen, uniq = set(), []
    for e in out:
        if e not in seen:
            seen.add(e)
            uniq.append(e)
    return uniq[:25]


def _branch(err) -> int | None:
    # err.schema_path looks like deque([0, 'properties', ...]) inside the oneOf context
    p = list(err.relative_schema_path)
    return p[0] if p and isinstance(p[0], int) else None


def _norm(s: str) -> str:
    return " ".join(str(s).split()).casefold()


def semantic_errors(data: dict, packet: dict, formats: dict[str, str]) -> tuple[list[str], list[str]]:
    """packet is the frozen packet data (brief + sources)."""
    errs: list[str] = []
    warns: list[str] = []
    brief = packet["brief"]
    known = [s["source_id"] for s in packet["sources"]]

    if data.get("packet_id") != packet["packet_id"]:
        errs.append(f"packet_id is \u201c{data.get('packet_id')}\u201d but this packet is \u201c{packet['packet_id']}\u201d.")
    if data.get("goal") != brief["goal"]:
        errs.append(f"goal is \u201c{data.get('goal')}\u201d but the brief goal is \u201c{brief['goal']}\u201d.")
    if data.get("product") != brief["product"]:
        errs.append(f"product is \u201c{data.get('product')}\u201d but the brief product is \u201c{brief['product']}\u201d.")

    # analyses: each source exactly once, all known
    seen = []
    for a in data.get("analyses", []):
        sid = a.get("source_id")
        if sid not in known:
            errs.append(f"analyses: unknown source_id \u201c{sid}\u201d.")
        if sid in seen:
            errs.append(f"analyses: source \u201c{sid}\u201d appears more than once.")
        seen.append(sid)
    for sid in known:
        if sid not in seen:
            errs.append(f"analyses: source \u201c{sid}\u201d is missing.")

    shortlist = data.get("shortlist", [])
    ideas = data.get("ideas", [])
    fids = [s.get("format_id") for s in shortlist]
    if len(set(fids)) != len(fids):
        errs.append("shortlist: format_id values must be unique.")
    for fid in fids:
        if fid not in formats:
            errs.append(f"shortlist: format {fid} is not in Formats.md.")
    hook_by_format = {s.get("format_id"): s.get("hook") for s in shortlist}

    idea_ids = [i.get("id") for i in ideas]
    if len(set(idea_ids)) != len(idea_ids):
        errs.append("ideas: id values must be unique.")
    idea_formats = [i.get("format_id") for i in ideas]
    if len(set(idea_formats)) != len(idea_formats):
        errs.append("ideas: each idea must use a distinct format_id.")

    last_rank = -1
    for i in ideas:
        iid = i.get("id")
        fid = i.get("format_id")
        if fid not in hook_by_format:
            errs.append(f"idea {iid}: format {fid} is not in the shortlist.")
        else:
            if i.get("hook") != hook_by_format[fid]:
                errs.append(f"idea {iid}: hook does not exactly match the shortlist hook for format {fid}.")
            rank = fids.index(fid)
            if rank < last_rank:
                errs.append(f"idea {iid}: ideas are not in shortlist rank order.")
            last_rank = max(last_rank, rank)
        for sid in i.get("source_ids", []):
            if sid not in known:
                errs.append(f"idea {iid}: unknown source_id \u201c{sid}\u201d (not in this packet).")
        if brief["goal"] == "emotion" and brief.get("feeling"):
            if _norm(brief["feeling"]) not in _norm(i.get("emotion", "")):
                errs.append(f"idea {iid}: emotion \u201c{i.get('emotion')}\u201d does not name the requested feeling \u201c{brief['feeling']}\u201d.")
        truths = [_norm(t) for t in brief.get("truths", [])]
        if truths and _norm(i.get("truth_used", "")) not in truths:
            warns.append(f"idea {iid}: truth_used is not one of the confirmed product truths. Check it for an invented claim.")
        if i.get("medium") == "video":
            errs.extend(_video_errors(iid, i.get("video", {})))

    # recommendation
    rec = data.get("recommended_id")
    if ideas:
        if rec != ideas[0].get("id"):
            errs.append("recommended_id must be the id of the first idea.")
    else:
        if rec is not None:
            errs.append("recommended_id must be null when there are no ideas.")
        if shortlist:
            errs.append("No ideas were returned, so shortlist must also be empty.")

    # shortfall explanation
    if (len(ideas) < 3 or len(shortlist) < 5) and len(str(data.get("decision_reason", "")).split()) < 5:
        errs.append("decision_reason must explain why fewer than five hooks or three ideas were returned.")
    return errs, warns


def _video_errors(iid: str, v: dict) -> list[str]:
    errs: list[str] = []
    dur = v.get("duration_s")
    shots = v.get("shots") or []
    prefix = f"idea {iid} video"
    if not isinstance(dur, int):
        return errs
    prev_end = 0
    for n, s in enumerate(shots):
        a, b = s.get("start_s"), s.get("end_s")
        if not isinstance(a, int) or not isinstance(b, int):
            continue
        if n == 0:
            if a != 0:
                errs.append(f"{prefix}: first shot must start at 0s.")
            if b != 2:
                errs.append(f"{prefix}: first shot must end at 2s.")
        elif a != prev_end:
            errs.append(f"{prefix}: shot {n + 1} starts at {a}s but the previous shot ended at {prev_end}s. Shots must be contiguous.")
        if b <= a:
            errs.append(f"{prefix}: shot {n + 1} must end after it starts ({a}\u2013{b}s).")
        prev_end = b
    if shots and prev_end != dur:
        errs.append(f"{prefix}: last shot ends at {prev_end}s but duration_s is {dur}.")
    music = v.get("music") or {}
    lo, hi = music.get("bpm_min"), music.get("bpm_max")
    if isinstance(lo, int) and isinstance(hi, int) and lo > hi:
        errs.append(f"{prefix}: bpm_min ({lo}) is greater than bpm_max ({hi}).")
    cues = music.get("cues") or []
    secs = [c.get("second") for c in cues if isinstance(c.get("second"), int)]
    for c in cues:
        sec = c.get("second")
        if isinstance(sec, int) and sec > dur:
            errs.append(f"{prefix}: music cue at {sec}s is beyond the {dur}s duration.")
    if secs != sorted(secs):
        errs.append(f"{prefix}: music cues must be in time order.")
    kinds = [c.get("kind") for c in cues]
    for need in ("start", "change", "exit"):
        if need not in kinds:
            errs.append(f"{prefix}: music cues need a \u201c{need}\u201d cue.")
    if kinds and kinds[0] != "start":
        errs.append(f"{prefix}: the first music cue must be \u201cstart\u201d.")
    if kinds and kinds[-1] != "exit":
        errs.append(f"{prefix}: the last music cue must be \u201cexit\u201d.")
    return errs


def validate_result(text: str, packet: dict, context_dir: Path | None = None) -> Report:
    """Validate raw text against a packet's frozen data. Never touches the database."""
    cdir = context_dir or config.CONTEXT_DIR
    data, errs, warns = parse_json(text)
    if data is None:
        return Report(errors=errs, warnings=warns)
    schema_errs = _schema_errors(data, cdir / "Output.schema.json")
    if schema_errs:
        return Report(errors=["Schema: " + e for e in schema_errs], warnings=warns)
    sem_errs, sem_warns = semantic_errors(data, packet, load_formats(cdir))
    return Report(errors=sem_errs, warnings=warns + sem_warns, data=None if sem_errs else data)
