"""Gemini video analysis panel. Default view: why it is interesting, what to learn, how to apply it.
Everything else sits in expanders. "Create ideas for JOTA" opens a draft brief; the goal and product are chosen there by the user."""
from __future__ import annotations

import json

import streamlit as st

from jota import analysis, analysis_queue as aq, connectors, gemini, generate, learn
from jota.db import to_display
from ui import analysis_view
from ui.common import conn, flash, goto, safe
from ui.tips import T

ERROR_HINT = {
    "key": "Check the Gemini key in the field above.",
    "video": "Nothing was saved. Try another video.",
    "quota": "Nothing was saved. The free quota resets daily.",
    "network": "Nothing was saved. Check your connection and try again.",
    "invalid": "Nothing was saved. Running it again often fixes this.",
}


def badge(basis: str) -> str:
    return f":{analysis.BASIS_BADGE[basis]}-badge[{basis}]"


def _when(t: str | None) -> str:
    return f" `{t}`" if t else ""


def _insight(x: dict) -> str:
    return f"{badge(x['basis'])}{_when(x['t'])} {safe(x['text'])}"


def _legend() -> None:
    with st.popover("What the labels mean", help=T["basis_legend"]):
        for b in analysis.BASIS:
            st.markdown(f"{badge(b)} {analysis.BASIS_MEANING[b]}")


def _key_entry() -> None:
    with st.form("gemini_key", clear_on_submit=True):
        key = st.text_input("Gemini API key (saved only in .env on this computer)", type="password", help=T["gemini_key"])
        if st.form_submit_button("Save key", help=T["save_key"]):
            try:
                connectors.save_secret("GEMINI_API_KEY", key)
                flash("Gemini key saved locally. Click Analyse to test it.")
                st.rerun()
            except RuntimeError as exc:
                st.error(str(exc))


def render(c, ref) -> None:
    rid, vid = ref["id"], ref["content_id"]
    if ref["platform"] != "youtube":
        st.caption("Gemini reads YouTube videos only. For Instagram, use the notes flow below.")
        return
    st.subheader("Analyse with Gemini", help=T["analyse_head"])
    rows = analysis.analyses_for_ref(c, rid)
    if st.session_state.get("auto_analyse") == rid:  # a click on "Learn from this" is the explicit request
        st.session_state.pop("auto_analyse")
        if not rows and gemini.ready():
            aq.enqueue(c, [{"video_id": vid, "url": ref["url"], "duration": None, "public": True}], source="manual", limit=1)
    if not gemini.ready() and not rows:
        st.info("Add a free Gemini key to let the app watch this video.")
        _key_entry()
        return
    _live(rid, vid)


def _live(rid: int, vid: str) -> None:
    c = conn()
    job = aq.status_for(c, [vid]).get(vid)
    active = bool(job and job["status"] in aq.ACTIVE)

    @st.fragment(run_every=4 if active else None)
    def body() -> None:
        cc = conn()
        j = aq.status_for(cc, [vid]).get(vid)
        now_active = bool(j and j["status"] in aq.ACTIVE)
        if active and not now_active:
            st.rerun()  # one full refresh when the job finishes
        ref = learn.get_ref(cc, rid)
        rows = analysis.analyses_for_ref(cc, rid)
        if j and j["status"] != "ready":
            st.markdown(analysis_view.chip(j) + (f" {safe(j['reason'])}" if j["reason"] and j["status"] not in aq.ACTIVE else ""))
        if not now_active and gemini.ready():
            label = "Run a fresh analysis" if rows else "Analyse this video"
            if st.button(label, type="secondary" if rows else "primary", key=f"run_{rid}", help=T["analyse_run"]):
                res = aq.enqueue(cc, [{"video_id": vid, "url": ref["url"], "duration": None, "public": True}], source="manual", limit=1)
                if res["skipped"]:
                    st.warning(res["skipped"][0][1])
                st.rerun()
            st.caption("Sends the video link and the JOTA brand files to Google. Free tier. The first 3 minutes only.")
        v2 = [r for r in rows if r["schema_version"] == 2]
        if v2:
            analysis_view.render(cc, v2[0], ref, key=f"nb{rid}")
        elif rows:
            _show(cc, ref, rows[0])
        elif not now_active:
            st.caption("No analysis yet.")
    body()


def _show(c, ref, row) -> None:
    d = analysis.payload(row)
    cap = f"{row['model']} \u00b7 analysed {to_display(row['created_at'])} \u00b7 {row['comments_count']} comment(s) \u00b7 {d['duration_seconds']} s video"
    if d["duration_seconds"] > gemini.WINDOW_SECONDS:
        cap += f" \u00b7 first {gemini.WINDOW_SECONDS} s only"
    st.caption(cap)
    _legend()

    st.markdown("### 1. Why this is interesting")
    for x in d["why_interesting"]:
        st.markdown("- " + _insight(x))

    st.markdown("### 2. What I can learn")
    saved = {s["lesson_no"] for s in analysis.saved_lessons(c, row["id"])}
    for i, ls in enumerate(d["lessons"], 1):
        with st.container(border=True):
            st.markdown(f"**{i}. {safe(ls['technique'])}** \u00b7 {ls['difficulty']} \u00b7 `{ls['timestamp']}`")
            st.markdown(f"{badge('OBSERVED')} {safe(ls['what_creator_did'])}")
            st.markdown(f"{badge('INFERRED')} {safe(ls['why_it_might_work'])}")
            if i in saved:
                st.caption("Saved to your library.")
            elif st.button("Save to my library", key=f"sl_{row['id']}_{i}", help=T["save_lesson"]):
                analysis.save_lesson(c, row["id"], i)
                st.rerun()

    st.markdown("### 3. How I can apply it")
    for i, ls in enumerate(d["lessons"], 1):
        st.markdown(f"{i}. {badge('RECOMMENDED')} **{safe(ls['technique'])}**: {safe(ls['how_to_practise'])}")
    _adapt(c, row, d)

    with st.expander("Psychology"):
        p = d["psychology"]
        st.markdown("**Primary emotion**  \n" + _insight(p["primary_emotion"]))
        if p["secondary_emotions"]:
            st.markdown("**Secondary emotions**")
            for x in p["secondary_emotions"]:
                st.markdown("- " + _insight(x))
        st.markdown("**Psychological triggers**")
        for x in p["triggers"]:
            st.markdown("- " + _insight(x))
        for k, lab in (("human_behaviour", "Human behaviour"), ("cultural_relevance", "Cultural relevance"),
                       ("relatability", "Relatability"), ("sharing_motivation", "Why someone might share it")):
            st.markdown(f"**{lab}**  \n" + _insight(p[k]))
        st.markdown("**Attention**")
        for k, lab in (("opening_hook", "Opening hook"), ("curiosity_gap", "Curiosity gap"), ("pattern_interruption", "Pattern interruption"),
                       ("anticipation", "Anticipation"), ("emotional_payoff", "Emotional payoff"), ("rewatch_potential", "Rewatch potential")):
            st.markdown(f"- **{lab}:** " + _insight(d["attention"][k]))

    with st.expander("Scene timeline"):
        st.markdown(f"{badge('OBSERVED')} {safe(d['summary'])}")
        for s in d["scenes"]:
            line = f"`{s['start']}-{s['end']}` **{safe(s['what'])}** \u2014 {safe(s['action'])} \u00b7 {safe(s['environment'])}"
            if s["dialogue"]:
                line += f"  \n&nbsp;&nbsp;&nbsp;&nbsp;Speech: \u201c{safe(s['dialogue'])}\u201d"
            st.markdown("- " + line)
        _check_player(ref, d, row["id"])

    with st.expander("Creative execution"):
        e = d["execution"]
        for k, lab in (("storytelling_structure", "Storytelling structure"), ("camera", "Camera angles and movement"),
                       ("composition_lighting", "Composition and lighting"), ("editing_pacing", "Editing and pacing"),
                       ("sound_music_silence", "Music, sound effects and silence"), ("typography_hierarchy", "Typography and visual hierarchy")):
            st.markdown(f"**{lab}**  \n" + _insight(e[k]))
        pc = e["production_complexity"]
        st.markdown(f"**Production complexity: {pc['level']}**  \n" + _insight(pc["insight"]))

    with st.expander("Audience response"):
        a = d["audience"]
        if a["comments_analysed"] == 0:
            st.info("No comments were supplied, so there is no evidence of how people reacted. Add comments above and run a fresh analysis.")
        else:
            st.caption(f"Based on {a['comments_analysed']} comment(s) you supplied. Not a measure of the whole audience.")
        for k, lab in (("recurring_reactions", "Recurring reactions"), ("emotional_responses", "Emotional responses"),
                       ("purchase_intent", "Purchase intent"), ("tagging_sharing", "Tagging and sharing")):
            if a[k]:
                st.markdown(f"**{lab}**")
                for x in a[k]:
                    st.markdown("- " + _insight(x))
        if a["predictions"]:
            st.markdown("**Predictions (not evidence)**")
            for x in a["predictions"]:
                st.markdown("- " + _insight(x))

    with st.expander("Supporting evidence"):
        st.caption("Every point that cites a moment or a comment. Check the moments in the player under Scene timeline.")
        n = 0
        for path, x in analysis.iter_insights(d):
            if x["t"] or x["quote"]:
                n += 1
                st.markdown(f"- `{path}` {_insight(x)}" + (f"  \n&nbsp;&nbsp;&nbsp;&nbsp;Comment: \u201c{safe(x['quote'])}\u201d" if x["quote"] else ""))
        if not n:
            st.caption("Nothing cites a moment or a comment.")


def _check_player(ref, d: dict, aid: int) -> None:
    moments = sorted({s["start"] for s in d["scenes"]} | {x["timestamp"].split("-")[0] for x in d["lessons"]}, key=analysis.seconds)
    st.markdown("**Check against the footage**")
    pick = st.select_slider("Jump to a moment", options=moments, key=f"mom_{aid}", help=T["check_moment"])
    st.video(ref["url"], start_time=analysis.seconds(pick))


def _adapt(c, row, d: dict) -> None:
    if st.button("Create ideas for JOTA", type="primary", key=f"mk_{row['id']}", help=T["make_ideas"]):
        st.session_state["brief_id"] = generate.brief_from_analysis(c, row["id"])
        goto("Create for JOTA")
        st.rerun()
