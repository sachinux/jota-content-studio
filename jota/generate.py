"""Create inside the app (release 1.5). Runs the existing packet through Gemini, then the existing validators.

One explicit click, free tier, one repair request, nothing saved here. The caller previews and saves with
store.save_result, exactly as for a pasted ideas.json, so decisions, results and the 50 formats work unchanged.
Also builds a draft brief from a saved Gemini video analysis (goal and product are still chosen by the user).
"""
from __future__ import annotations

import json

from . import gemini, learn, store
from .db import now_utc

NOTE_CAP = 1800
INSTRUCTION = "Follow section 0 and section 1 exactly. Reply with the single JSON object only."


class GenerateError(RuntimeError):
    def __init__(self, kind: str, message: str, details: list[str] | None = None):
        super().__init__(message)
        self.kind, self.details = kind, details or []


def ideas_for_packet(conn, packet_id: str, *, client=None) -> tuple[str, "store.Report"]:
    row = store.get_packet(conn, packet_id)
    if row is None:
        raise GenerateError("input", "Packet not found.")
    if row["result_json"] is not None:
        raise GenerateError("input", "This packet already has saved ideas. Export a new packet to try again.")
    path = store.packet_path(packet_id)
    if not path.is_file():
        raise GenerateError("input", "packet.md is missing from the exports folder.")
    text = path.read_text(encoding="utf-8")
    parts = [{"text": text}, {"text": INSTRUCTION}]
    try:
        reply = gemini.generate(parts, max_tokens=14000, temperature=0.7, client=client)
        report = store.preview_result(conn, packet_id, reply.text)
        if not report.ok:
            reply = gemini.generate(parts + [{"text": reply.text}, {"text": "That JSON failed validation:\n- " + "\n- ".join(report.errors[:12])
                                                                   + "\nReturn the full corrected JSON only."}], max_tokens=14000, temperature=0.4, client=client)
            report = store.preview_result(conn, packet_id, reply.text)
    except gemini.GeminiError as exc:
        raise GenerateError(exc.kind, str(exc)) from None
    if not report.ok:
        raise GenerateError("invalid", "Gemini\u2019s ideas failed the checks twice, so nothing was kept.", report.errors[:8])
    return reply.text, report


def _lines(items, key) -> list[str]:
    return [str(i.get(key, "")).strip() for i in items if isinstance(i, dict) and str(i.get(key, "")).strip()]


def analysis_notes(a: dict) -> str:
    """Viewing notes for a brief, taken from the saved analysis. Labelled so nobody mistakes them for the user's own."""
    head = "AI video analysis by Gemini, not the creator\u2019s own viewing notes. Adapt the technique only. Do not reuse prices, claims or footage."
    if a.get("schema_version") == 2:
        s = a["sections"]
        parts = [head, "What happens: " + (s["content_summary"][0]["insight"] if s["content_summary"] else ""),
                 ("Opening: " + s["opening_hook"][0]["insight"]) if s["opening_hook"] else "", "Techniques:",
                 *[f"- {x['insight']} ({x['creative_takeaway']})" for x in s["creative_lessons"]]]
    else:
        lessons = [f"{x.get('technique', '')}: {x.get('what_creator_did', '')}" for x in a.get("lessons", [])]
        hook = (a.get("attention", {}).get("opening_hook") or {}).get("text", "")
        parts = [head, "What happens: " + a.get("summary", ""), ("Opening: " + hook) if hook else "", "Techniques:", *[f"- {l}" for l in lessons]]
    return "\n".join(p for p in parts if p)[:NOTE_CAP]


def brief_from_analysis(conn, analysis_id: int) -> int:
    from . import analysis
    row = analysis.get_analysis(conn, analysis_id)
    if row is None:
        raise GenerateError("input", "Analysis not found.")
    ref = learn.get_ref(conn, row["ref_id"])
    bid = store.create_brief(conn)
    store.add_source(conn, bid, ref["url"], notes=analysis_notes(analysis.payload(row)))
    return bid
