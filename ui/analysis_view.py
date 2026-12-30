"""Shows a creative analysis (v2). Default: why it is interesting, what makes it work, what to learn, how to apply it.
Everything else is in expanders. Technical logs and governance details sit in one advanced section."""
from __future__ import annotations

import json

import streamlit as st

from jota import analysis, analysis_queue as aq, config, creative_memory, generate, learn, recommendation_engine as rec
from jota.db import to_display
from ui.common import goto, safe
from ui.tips import T

BADGE = {"OBSERVED": "green", "EVIDENCED": "blue", "INFERRED": "orange", "RECOMMENDED": "violet", "UNKNOWN": "gray"}
STATE_COLOUR = {"queued": "gray", "analysing": "blue", "validating": "blue", "ready": "green", "partial": "orange",
                "failed": "red", "quota_reached": "orange", "skipped": "gray"}


def chip(job: dict) -> str:
    return f":{STATE_COLOUR[job['status']]}-badge[{aq.LABEL[job['status']]}]"


def ins(x: dict, full: bool = False) -> str:
    ts = f" `{x['timestamp']}`" if x["timestamp"] else ""
    out = f":{BADGE[x['classification']]}-badge[{x['classification']}]{ts} {safe(x['insight'])}"
    if full:
        out += f"  \n&nbsp;&nbsp;&nbsp;&nbsp;Evidence: {safe(x['evidence'])}"
        out += f"  \n&nbsp;&nbsp;&nbsp;&nbsp;Confidence **{x['confidence']}**: {safe(x['confidence_reason'])}"
        if x["alternative_explanation"]:
            out += f"  \n&nbsp;&nbsp;&nbsp;&nbsp;Another explanation: {safe(x['alternative_explanation'])}"
        if x["creative_takeaway"]:
            out += f"  \n&nbsp;&nbsp;&nbsp;&nbsp;Takeaway: {safe(x['creative_takeaway'])}"
    return out


def _lines(items: list[dict], full: bool = False) -> None:
    for x in items:
        st.markdown(ins(x, full))


def _player(ref, d: dict, key: str) -> None:
    obs = [x for x in d["sections"]["timestamped_observations"] if x["timestamp"]]
    moments = sorted({x["timestamp"].split("-")[0] for x in obs}, key=analysis.seconds)
    if not moments or not ref:
        return
    pick = st.select_slider("Jump to a moment", options=moments, key=f"mom2_{key}", help=T["check_moment"])
    st.video(ref["url"], start_time=analysis.seconds(pick))


def render(c, row, ref=None, *, key: str = "") -> None:
    """row is an analyses row with schema_version 2."""
    d = json.loads(row["payload_json"])
    s = d["sections"]
    key = key or str(row["id"])
    if row["status"] == "partial":
        st.warning("Partial analysis. Some points failed the evidence checks and were left out. See Evidence and uncertainty.")
    st.markdown("#### Why this is interesting")
    _lines(s["content_summary"] + s["opening_hook"])
    st.markdown("#### What makes it work")
    _lines(s["attention_mechanisms"] + s["storytelling_framework"])
    st.markdown("#### What I can learn")
    for i, x in enumerate(s["creative_lessons"], 1):
        st.markdown(f"{i}. " + ins(x))
        if x["creative_takeaway"]:
            st.caption("Try: " + x["creative_takeaway"])
        saved = {r["lesson_no"] for r in analysis.saved_lessons(c, row["id"])}
        a, b = st.columns([1, 1])
        if i in saved:
            a.caption("Saved to your library")
        elif a.button("Save to my library", key=f"sv2_{key}_{i}", help=T["save_lesson"]):
            analysis.save_lesson(c, row["id"], i)
            if ref:
                learn.keep_ref(c, ref["id"])
            st.rerun()
        if b.button("Not for JOTA", key=f"no2_{key}_{i}", help=T["not_for_jota"]):
            creative_memory.reject_recommendation(c, x["insight"], row["id"], "creative_lessons")
            st.rerun()
    st.markdown("#### How I could apply it")
    ops = rec.opportunities(c, row["id"])
    if not ops:
        st.caption("No JOTA opportunity passed the checks for this video.")
    for n, o in enumerate(ops):
        st.markdown(f":violet-badge[RECOMMENDED] **{safe(o['goal_label'])}** with format {o['format_id']} {safe(o['format'])}: {safe(o['why'])}  \n"
                    f"&nbsp;&nbsp;&nbsp;&nbsp;Caution: {safe(o['caution'])}")
        if st.button("Not for JOTA", key=f"nop_{key}_{n}", help=T["not_for_jota"]):
            creative_memory.reject_recommendation(c, o["key"], row["id"], "jota_opportunities")
            st.rerun()
    if st.button("Create ideas for JOTA", type="primary", key=f"mk2_{key}", help=T["make_ideas"]):
        if ref:
            learn.keep_ref(c, ref["id"])
        st.session_state["brief_id"] = generate.brief_from_analysis(c, row["id"])
        goto("Create for JOTA")
        st.rerun()
    st.caption("You choose the goal and the product in Create. Nothing here is chosen for you.")

    with st.expander("Scene-by-scene breakdown"):
        _lines(s["timestamped_observations"], full=True)
        _player(ref, d, key)
    with st.expander("Psychology"):
        st.caption("Interpretations, not facts. Nothing here shows what viewers felt or why it spread.")
        _lines(s["psychological_triggers"] + s["emotional_journey"] + s["sharing_motivation"], full=True)
    with st.expander("Creative execution"):
        for lab, sec in (("Cinematography and composition", "cinematography_composition"), ("Editing and pacing", "editing_pacing"),
                         ("Music and sound", "music_sound"), ("Cultural relevance", "cultural_relevance"),
                         ("Possible marketing objective", "possible_marketing_objective")):
            st.markdown(f"**{lab}**")
            _lines(s[sec], full=True)
    with st.expander("Evidence and uncertainty"):
        st.markdown("  \n".join(f":{BADGE[k]}-badge[{k}] {m}" for k, m in analysis.BASIS_MEANING.items()))
        counts = {}
        for sec in s.values():
            for x in sec:
                counts[x["classification"]] = counts.get(x["classification"], 0) + 1
        st.markdown("**Insights by label:** " + ", ".join(f"{k} {v}" for k, v in sorted(counts.items())))
        st.caption("Audience response is unknown without real comments. Retention, watch time and clicks are never claimed.")
        issues = json.loads(row["issues_json"] or "[]")
        if issues:
            st.markdown("**Left out because they failed the checks**")
            for i in issues:
                st.markdown(f"- `{safe(i['path'])}` {safe(i['problem'])}")
    with st.expander("JOTA adaptation opportunities"):
        goals = rec.suggest_goals(c, row["id"])
        if not goals:
            st.caption("No goal stands out for this video.")
        for g in goals:
            st.markdown(f"**{safe(g['label'])}** (a suggestion)")
            for r in g["reasons"]:
                st.markdown(f"- {safe(r)}")
            for r in g["your_evidence"]:
                st.markdown(f"- Your own record: {safe(r)}")
    with st.expander("Advanced: governance and usage"):
        usage = json.loads(row["usage_json"] or "{}")
        st.caption(f"Analysis #{row['id']} \u00b7 model {row['model']} \u00b7 prompt {row['prompt_hash']} \u00b7 created {to_display(row['created_at'])} \u00b7 "
                   f"{usage.get('requests', '?')} request(s) \u00b7 {usage.get('totalTokenCount', '?')} tokens")
        log = c.execute("SELECT g.* FROM governance_log g JOIN analysis_jobs j ON j.id=g.job_id WHERE j.analysis_id=? ORDER BY g.id", (row["id"],)).fetchall()
        for g in log:
            st.markdown(f"- {g['stage']} \u00b7 {safe(g['check_name'])}: **{g['outcome']}** {safe(g['detail'])}")


def memory_panel(c) -> None:
    """The seven stores, kept apart. AI items never become verified knowledge."""
    snap = creative_memory.snapshot(c)
    total = sum(len(snap[k]) for k in ("observed_techniques", "psychological_hypotheses", "storytelling_patterns", "rejected_recommendations"))
    with st.expander(f"Creative memory \u00b7 {total} AI-derived item(s)"):
        st.caption("AI-derived items stay labelled as AI. Approving one records your judgement. It never makes it a verified fact.")
        for key, label in (("observed_techniques", "Observed techniques"), ("psychological_hypotheses", "Psychological hypotheses"),
                           ("storytelling_patterns", "Storytelling patterns")):
            items = snap[key]
            st.markdown(f"**{label}** ({len(items)})")
            for it in items[:8]:
                st.markdown(f"- {safe(it['text'])}  \n  _{creative_memory.STATUS_LABEL[it['status']]} \u00b7 {it['classification']}, {it['confidence']} confidence_")
                if it["status"] == "ai":
                    a, b, _ = st.columns([1, 1, 4])
                    if a.button("Approve", key=f"mem_ok_{it['id']}", help=T["mem_approve"]):
                        creative_memory.decide(c, it["id"], "approved")
                        st.rerun()
                    if b.button("Reject", key=f"mem_no_{it['id']}", help=T["mem_reject"]):
                        creative_memory.decide(c, it["id"], "rejected")
                        st.rerun()
            if len(items) > 8:
                st.caption(f"{len(items) - 8} more not shown.")
        rej = snap["rejected_recommendations"]
        st.markdown(f"**Rejected recommendations** ({len(rej)})")
        for it in rej[:8]:
            st.markdown(f"- {safe(it['text'])}")
        t = snap["personal_preferences"]
        st.markdown("**Personal preferences** (from your own reactions)")
        st.caption(", ".join(f"{k}: {v}" for k, v in t["reactions"].items()) or "Nothing recorded yet.")
        st.markdown(f"**Approved learnings** ({len(snap['approved_learnings'])}) and **published performance** "
                    f"({snap['published_performance']['n']} result(s)) are in Library and Create.")
