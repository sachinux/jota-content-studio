"""Learnings: private library, one-question-at-a-time observation, lesson review, transfer to JOTA."""
from __future__ import annotations

import json

import streamlit as st

from jota import analysis, config, learn, store
from jota.db import to_display
from ui.common import conn, flash, goto, interp, safe
from ui import analysis_view
from ui import analyse
from ui.tips import T

VERDICT_LABEL = {"pending": "Follow-up", "agreed": "Agreed", "corrected": "Corrected", "rejected": "Rejected", "saved": "Saved privately"}
QUICK = ["stopped_scrolling", "got_curious", "laughed", "shared"]
UNSURE = "liked_dont_know_why"
PICK = {"agreed": "Agree", "corrected": "Correct it", "rejected": "Reject", "saved": "Save privately"}


def render() -> None:
    c = conn()
    refs = learn.list_refs(c)
    st.header("Notebook")
    auto = [r for r in refs if not r["kept"]]
    if auto:
        want_open = st.session_state.get("open_ref")
        show_auto = st.checkbox(f"Show {len(auto)} auto-analysed video(s) I have not kept", key="show_auto", help=T["show_auto"]) or want_open in [r["id"] for r in auto]
        refs = refs if show_auto else [r for r in refs if r["kept"]]
    if not refs:
        st.info("Nothing saved yet. Save a Reel or a discovered video from Explore.")
        st.button("Go to Explore", on_click=goto, args=("Explore",))
        return
    view = st.radio("View", ["Entries", "Library"], horizontal=True, label_visibility="collapsed", key="learn_view")
    if view == "Library":
        _library(c)
    else:
        _entries(c, refs)


# ------------------------------------------------------------------ entries
def _entries(c, refs) -> None:
    ids = [r["id"] for r in refs]
    want = st.session_state.pop("open_ref", None)
    if want in ids:
        st.session_state["entry_pick"] = want
    if st.session_state.get("entry_pick") not in ids:
        st.session_state["entry_pick"] = ids[0]

    def label(i):
        r = next(x for x in refs if x["id"] == i)
        return (f"R{i} \u00b7 {r['platform'].title()} \u00b7 {r['n_sessions']} session{'s' if r['n_sessions'] != 1 else ''} "
                f"\u00b7 {r['n_lessons']} lesson{'s' if r['n_lessons'] != 1 else ''}")
    pick = st.selectbox("Entry", ids, format_func=label, key="entry_pick")
    ref = learn.get_ref(c, pick)
    a, b = st.columns([3, 1])
    a.markdown(f"**R{pick}** \u00b7 {ref['platform'].title()} \u00b7 saved {to_display(ref['saved_at'])} \u00b7 source: {ref['origin']}")
    a.link_button("Open original", ref["url"], key=f"orig_{pick}", help=T["open_original"])
    with b.popover("Remove entry"):
        st.write("Removes this bookmark, its sessions and lessons. Creative packets keep their own copy.")
        if st.button("Remove permanently", key=f"rm_ref_{pick}", help=T["remove_entry"]):
            learn.delete_ref(c, pick)
            st.session_state.pop("entry_pick", None)
            st.rerun()

    _lessons(c, pick)
    analyse.render(c, ref)
    st.divider()
    sessions = learn.sessions_for(c, pick)
    if st.button("New learning session", key=f"new_s_{pick}", help=T["new_session"]):
        st.session_state[f"cur_session_{pick}"] = learn.start_session(c, pick)
        st.rerun()
    if not sessions:
        st.info("No learning session yet. Start one when you want to work out why it landed.")
        return
    sids = [s["id"] for s in sessions]
    cur_key = f"cur_session_{pick}"
    if st.session_state.get(cur_key) not in sids:
        st.session_state[cur_key] = sids[0]
    sid = st.selectbox("Session", sids, key=cur_key,
                       format_func=lambda i: f"{i} \u00b7 {to_display(next(s for s in sessions if s['id'] == i)['created_at'])}")
    _session(c, pick, sid)
    _breakdowns(c, pick)


def _session(c, ref_id: int, sid: str) -> None:
    row = learn.get_session(c, sid)
    v = learn.session_view(row)
    locked = bool(row["exported_at"] or row["breakdown_exported_at"])
    if row["parent_session_id"]:
        st.caption(f"Follow-up to {row['parent_session_id']}")

    st.markdown("**How it landed** (your own reaction, nobody else\u2019s)")
    cur = v["reactions"]
    quick = QUICK + [UNSURE]  # the unsure choice is always visible and is a normal answer
    more = [k for k in learn.REACTIONS if k not in quick]
    a = st.pills("Reactions", quick, selection_mode="multi", default=[r for r in cur if r in quick], format_func=learn.REACTIONS.get,
                 key=f"rx_{sid}", disabled=locked, label_visibility="collapsed", help=T["reactions_in"])
    with st.expander("More reactions"):
        b = st.pills("More reactions", more, selection_mode="multi", default=[r for r in cur if r in more], format_func=learn.REACTIONS.get,
                     key=f"rx2_{sid}", disabled=locked, label_visibility="collapsed")
    extra = [r for r in cur if r in more]
    if extra:
        st.caption("Also: " + ", ".join(learn.REACTIONS[r] for r in extra))
    chosen = [k for k in learn.REACTIONS if k in set(a or []) | set(b or [])]
    if not locked and chosen != cur:
        learn.update_session(c, sid, reactions=chosen)
        st.rerun()

    if v["answers"]:
        st.markdown("**What I noticed**")
        for k, a in v["answers"].items():
            st.markdown(f"- {safe(learn.QUESTIONS[k])} \u2014 {safe(a)}")

    if not locked:
        q = learn.next_question(row)
        if q:
            key, text = q
            with st.form(f"q_{sid}_{key}", clear_on_submit=True):
                st.markdown(f"**{text}**")
                ans = st.text_area("Your answer", height=80, label_visibility="collapsed")
                s1, s2 = st.columns([1, 1])
                if s1.form_submit_button("Save answer", type="primary", help=T["save_answer"]):
                    try:
                        learn.update_session(c, sid, answer=(key, ans))
                        st.rerun()
                    except store.StoreError as exc:
                        st.error(str(exc))
                if s2.form_submit_button("Skip", help=T["skip"]):
                    learn.update_session(c, sid, skip=key)
                    st.rerun()
        if not v["answers"]:
            st.info(learn.LOCAL_EXERCISE)
        with st.expander("Add material you have the right to share (optional)"):
            mat = st.text_area("Material", value=v["materials"], key=f"mat_{sid}", label_visibility="collapsed")
            if st.button("Save material", key=f"matb_{sid}"):
                learn.update_session(c, sid, materials=mat)
                st.rerun()

    for kind in ("card", "breakdown"):
        _handoff(c, ref_id, sid, row, kind)


def _handoff(c, ref_id: int, sid: str, row, kind: str) -> None:
    k = learn.KINDS[kind]
    label = "learning card" if kind == "card" else "full breakdown"
    if not row[k["col"]]:
        if st.button(f"Ask for a {label}", type="primary" if kind == "card" else "secondary",
                     disabled=not learn.has_observation(row), key=f"exp_{kind}_{sid}", help=T["ask_card"]):
            try:
                with st.spinner("Writing packet\u2026"):
                    learn.export_learning_packet(c, sid, kind)
                st.rerun()
            except store.StoreError as exc:
                st.error(str(exc))
        if kind == "card" and not learn.has_observation(row):
            st.caption("One answer is enough.")
        return
    saved = (c.execute("SELECT 1 FROM lessons WHERE session_id=?", (sid,)).fetchone() if kind == "card"
             else learn.get_breakdown(c, sid))
    if saved:
        st.caption(f"This session has its {label}. Add notes as a follow-up session to learn more.")
    else:
        st.markdown(f'<span class="pill wait">Ready for Claude Code \u00b7 {label}</span>', unsafe_allow_html=True)
        st.write(f"Packet: exports/learning/{sid}/{k['packet']}")
        st.code(learn.learning_instruction(kind=kind), language=None)
    if st.button("Add notes as a follow-up session", key=f"fu_{kind}_{sid}", help=T["followup"]):
        st.session_state[f"cur_session_{ref_id}"] = learn.start_session(c, ref_id, parent=sid)
        st.rerun()
    if not saved:
        (_import if kind == "card" else _import_breakdown)(c, sid)


def _import(c, sid: str) -> None:
    st.markdown("**Load the lesson**")
    tkey = f"lesson_text_{sid}"
    if st.button("Load lesson.json from the packet folder", key=f"load_{sid}", help=T["load_lesson"]):
        try:
            found = learn.read_lesson_file(sid)
        except (store.StoreError, OSError, UnicodeDecodeError) as exc:
            st.error(f"Could not read lesson.json: {exc}")
            found = None
        else:
            if found is None:
                st.warning("No lesson.json beside this packet yet.")
            else:
                st.session_state[tkey] = found
    text = st.text_area("Or paste the JSON", key=tkey, height=200, help=T["paste_json"])
    if not text.strip():
        st.caption("Awaiting lesson.")
        return
    report = learn.preview_lesson(c, sid, text)
    if not report.ok:
        st.error("Import failed. Nothing was saved.")
        for e in report.errors:
            st.markdown(f"- {safe(e)}")
        return
    for w in report.warnings:
        st.warning(w)
    d = report.data
    if d["status"] == "needs_observation":
        st.info("More observation needed first.")
        st.markdown(f"Your reaction: {safe(d['reaction'])}  \n**Exercise:** {safe(d['exercise'])}  \n**Question:** {safe(d['question'])}")
        if st.button("Save as follow-up", type="primary", key=f"savefu_{sid}"):
            learn.save_lesson(c, sid, text)
            flash("Saved. Add what you notice as a follow-up session.")
            st.rerun()
        return
    _show_lesson_payload(d)
    verdict = st.radio("Your verdict", list(PICK), format_func=PICK.get, index=None, horizontal=True, key=f"vd_{sid}", help=T["verdict_learn"])
    corrected = ""
    if verdict == "corrected":
        corrected = st.text_area("Your version of the lesson", value=d["lesson"], key=f"corr_{sid}", height=80)
    tags = st.multiselect("Where does it belong?", learn.TAGS, key=f"tags_{sid}", help=T["tags"])
    if st.button("Save lesson", type="primary", disabled=verdict is None, key=f"savel_{sid}"):
        try:
            learn.save_lesson(c, sid, text, verdict, corrected, tags)
            flash("Lesson saved." if verdict != "rejected" else "Rejected and kept as a counterexample.")
            st.rerun()
        except store.StoreError as exc:
            st.error(str(exc))


def _import_breakdown(c, sid: str) -> None:
    st.markdown("**Load the breakdown**")
    tkey = f"bd_text_{sid}"
    if st.button("Load breakdown.json from the packet folder", key=f"loadbd_{sid}", help=T["load_breakdown"]):
        try:
            found = learn.read_lesson_file(sid, "breakdown")
        except (store.StoreError, OSError, UnicodeDecodeError) as exc:
            st.error(f"Could not read breakdown.json: {exc}")
            found = None
        else:
            if found is None:
                st.warning("No breakdown.json beside this packet yet.")
            else:
                st.session_state[tkey] = found
    text = st.text_area("Or paste the JSON", key=tkey, height=200, help=T["paste_json"])
    if not text.strip():
        st.caption("Awaiting breakdown.")
        return
    report = learn.preview_breakdown(c, sid, text)
    if not report.ok:
        st.error("Import failed. Nothing was saved.")
        for e in report.errors:
            st.markdown(f"- {safe(e)}")
        return
    for w in report.warnings:
        st.warning(w)
    _show_breakdown(report.data)
    if st.button("Save breakdown", type="primary", key=f"savebd_{sid}"):
        try:
            learn.save_breakdown(c, sid, text)
            flash("Breakdown saved.")
            st.rerun()
        except store.StoreError as exc:
            st.error(str(exc))


def _show_breakdown(d: dict) -> None:
    n = learn.breakdown_counts(d)
    st.markdown(f"**{n['your_notes']} from your notes \u00b7 {n['assumption']} AI assumptions \u00b7 {n['unknown']} not known yet**")
    st.markdown(safe(d["summary"]))
    for key, label in learn.DIMENSIONS.items():
        dim = d["dimensions"][key]
        tag = learn.BASIS_LABEL[dim["basis"]]
        if dim["basis"] == "your_notes":
            st.markdown(f"**{label}** \u00b7 {tag}  \n{safe(dim['finding'])}  \n_Your words: \u201c{safe(dim['evidence'])}\u201d_")
        elif dim["basis"] == "assumption":
            st.markdown(f"**{label}** \u00b7 {tag}, not seen  \n{safe(dim['finding'])}  \nCheck: {safe(dim['follow_up'])}")
        else:
            st.markdown(f"**{label}** \u00b7 {tag}  \nRewatch question: {safe(dim['follow_up'])}")
    st.markdown(f"**Next time:** {safe(d['next_question'])}")


def _breakdowns(c, ref_id: int) -> None:
    rows = learn.breakdowns_for_ref(c, ref_id)
    if not rows:
        return
    st.divider()
    st.subheader("Breakdowns")
    for b in rows:
        d = json.loads(b["payload_json"])
        with st.expander(f"{b['session_id']} \u00b7 {to_display(b['created_at'])}"):
            _show_breakdown(d)
            if st.button("Remove breakdown", key=f"rmbd_{b['id']}"):
                learn.delete_breakdown(c, b["session_id"])
                st.rerun()


def _show_lesson_payload(d: dict, lesson_override: str | None = None) -> None:
    """One technique, what I noticed, one possible explanation. Everything else on request."""
    st.markdown(f"#### {safe(lesson_override or d['lesson'])}")
    st.markdown("**What I noticed**")
    for o in d["observations"]:
        st.markdown(f"- {safe(o)}")
    st.markdown(interp("One possible explanation", d["hypotheses"][0]), unsafe_allow_html=True)
    if len(d["hypotheses"]) > 1:
        with st.expander("Another explanation"):
            for h in d["hypotheses"][1:]:
                st.markdown(f"- {safe(h)}")
    with st.expander("Try a replay exercise"):
        st.markdown(safe(d["exercise"]))
        st.markdown(f"**Next time:** {safe(d['question'])}")
    if d["possible_goals"] or d["transfer"]:
        with st.expander("Possible goal and evidence"):
            for g in d["possible_goals"]:
                st.markdown(f"- {safe(g)} (a possibility, not a campaign goal)")
            if d["transfer"]:
                st.markdown(f"**Elsewhere:** {safe(d['transfer'])}")


# ------------------------------------------------------------------ saved lessons
def _lessons(c, ref_id: int) -> None:
    rows = learn.lessons_for_ref(c, ref_id)
    if not rows:
        return
    st.divider()
    st.subheader("Lessons")
    for l in rows:
        d = json.loads(l["payload_json"])
        head = f"{VERDICT_LABEL[l['verdict']]} \u00b7 {to_display(l['created_at'])}" + (f" \u00b7 version of L{l['parent_lesson_id']}" if l["parent_lesson_id"] else "")
        with st.expander(f"L{l['id']} \u00b7 {head}", expanded=l["verdict"] in learn.APPROVED):
            if l["status"] == "needs_observation":
                st.markdown(f"Reaction: {safe(d['reaction'])}  \n**Exercise:** {safe(d['exercise'])}  \n**Question:** {safe(d['question'])}")
                if st.button("Remove", key=f"rml_{l['id']}"):
                    learn.delete_lesson(c, l["id"])
                    st.rerun()
                continue
            _show_lesson_payload(d, learn.lesson_text(l))
            if l["corrected_lesson"]:
                st.caption("Your corrected wording is shown. The original is kept.")
            st.caption("Tags: " + (", ".join(json.loads(l["tags_json"])) or "none"))
            if l["verdict"] in learn.APPROVED:
                _transfer(c, l)
            with st.expander("Edit verdict or tags"), st.form(f"rev_{l['id']}"):
                nv = st.radio("Change verdict", list(PICK), format_func=PICK.get, index=list(PICK).index(l["verdict"]), horizontal=True)
                nc = st.text_input("Corrected lesson (if correcting)", value=l["corrected_lesson"] or "")
                nt = st.multiselect("Tags", learn.TAGS, default=json.loads(l["tags_json"]))
                if st.form_submit_button("Save changes"):
                    try:
                        learn.revise_lesson(c, l["id"], nv, nc, nt)
                        st.rerun()
                    except store.StoreError as exc:
                        st.error(str(exc))
            if st.button("Remove lesson", key=f"rml_{l['id']}"):
                learn.delete_lesson(c, l["id"])
                st.rerun()


def _transfer(c, l) -> None:
    flag = f"open_tr_{l['id']}"
    if not st.session_state.get(flag):
        st.button("Try this for JOTA", type="primary", key=f"try_{l['id']}", help=T["try_jota"],
                  on_click=lambda: st.session_state.__setitem__(flag, True))
        st.caption("Optional. A lesson can end here.")
        return
    with st.container(border=True):
        st.markdown("**Try this for JOTA**")
        suggested, why = learn.suggest_goal(l)
        st.markdown(f"Suggested goal: **{config.GOAL_LABEL[suggested] if suggested else 'none'}**  \n{safe(why)}")
        gk, pk, fk = f"tg_{l['id']}", f"tp_{l['id']}", f"tf_{l['id']}"

        def use_suggestion():
            st.session_state[gk] = suggested
        if suggested:
            st.button(f"Use {config.GOAL_LABEL[suggested]}", key=f"use_{l['id']}", on_click=use_suggestion)
        goal = st.radio("Goal for JOTA (you confirm it)", list(config.GOALS), index=None, key=gk, horizontal=True,
                        format_func=lambda g: config.GOAL_LABEL[g], help=T["goal_confirm"])
        product = st.selectbox("Product", config.PRODUCTS, index=None, accept_new_options=True, key=pk)
        feeling = st.text_input("Feeling (required for Emotion)", key=fk) if goal == "emotion" else ""
        if st.button("Create brief", type="primary", key=f"mk_{l['id']}", disabled=not (goal and product), help=T["create_brief"]):
            try:
                bid = learn.start_creation(c, l["id"], goal, product, feeling)
                st.session_state["brief_id"] = bid
                flash(f"Brief #{bid} created from lesson L{l['id']}. Nothing has been exported.")
                goto("Create for JOTA")
                st.rerun()
            except store.StoreError as exc:
                st.error(str(exc))


# ------------------------------------------------------------------ library
def _taste(c) -> None:
    t = learn.taste_summary(c)
    with st.expander("My taste so far", expanded=True):
        st.caption("Counts from your own saves and reviews. They describe you, not an audience.")
        if t["reactions"]:
            st.markdown("**How things landed:** " + " \u00b7 ".join(f"{k} \u00d7 {v}" for k, v in t["reactions"].items()))
        else:
            st.markdown("No reactions recorded yet.")
        if t["tags"]:
            st.markdown("**What you keep filing lessons under:** " + " \u00b7 ".join(f"{k} \u00d7 {v}" for k, v in t["tags"].items()))
        if t["verdicts"]:
            st.markdown("**Your verdicts:** " + " \u00b7 ".join(f"{learn_label(k)} \u00d7 {v}" for k, v in t["verdicts"].items()))
        st.markdown(f"{t['references']} saved \u00b7 {t['breakdowns']} breakdowns")


def learn_label(verdict: str) -> str:
    return VERDICT_LABEL.get(verdict, verdict)


def _video_lessons(c) -> None:
    rows = analysis.saved_lessons(c)
    if not rows:
        return
    with st.expander(f"Video analysis \u00b7 {len(rows)}", expanded=True):
        st.caption("Techniques you saved from Gemini analyses. Tentative: Gemini\u2019s reading, not proof it works.")
        for r in rows:
            ls = json.loads(r["payload_json"])
            st.markdown(f"- **R{r['ref_id']} {safe(ls['technique'])}** ({ls['difficulty']}, `{ls['timestamp']}`): {safe(ls['what_creator_did'])}  \n"
                        f"  Practise: {safe(ls['how_to_practise'])}")
            if st.button("Remove", key=f"rm_vl_{r['id']}", help=T["remove_entry"]):
                analysis.delete_saved_lesson(c, r["id"])
                st.rerun()


def _library(c) -> None:
    _taste(c)
    analysis_view.memory_panel(c)
    _video_lessons(c)
    groups = learn.library_groups(c)
    if not groups:
        st.info("No reviewed lessons yet. Agree, correct, reject or save a lesson and it appears here.")
        return
    st.caption("Built only from your own reviews. It says nothing about how other people react.")
    pats = learn.patterns(c)
    for p in pats:
        st.success(f"Tentative pattern \u2014 **{p['tag']}**: {p['count']} distinct references ({', '.join(p['refs'])}). "
                   + (f"Counterexamples: {', '.join(p['counterexamples'])}. " if p["counterexamples"] else "")
                   + "An editorial rule, not statistical proof.")
    if not pats:
        st.caption(f"A tentative pattern appears after {learn.PATTERN_MIN} distinct reviewed examples in one group.")
    tags = list(groups)
    st.session_state.setdefault("lib_offset", 0)
    if st.button("Show something different", help=T["diff"]):
        st.session_state["lib_offset"] += 1
    shown = tags[st.session_state["lib_offset"] % len(tags):] + tags[:st.session_state["lib_offset"] % len(tags)]
    for tag in shown:
        rows = groups[tag]
        with st.expander(f"{tag} \u00b7 {len(rows)}", expanded=tag == shown[0]):
            for r in rows:
                d = json.loads(r["payload_json"])
                st.markdown(f"- **R{r['ref_id']}** ({VERDICT_LABEL[r['verdict']]}): {safe(learn.lesson_text(r))}  \n  "
                            f"Reaction: {safe(d['reaction'])}")
    st.download_button("Export my lessons (JSON)", learn.export_library(c), file_name="jota-lessons.json", mime="application/json")
