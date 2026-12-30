"""Create for JOTA: the existing brief -> packet -> import -> decide flow (unchanged behaviour)."""
from __future__ import annotations

import json
from datetime import datetime, timezone

import streamlit as st

from jota import config, gemini, generate, learn, performance, ranking, store, strategy, youtube
from jota.db import to_display
from jota.formats import load_formats
from ui.common import conn, safe
from ui.tips import T


def render() -> None:
    FORMATS = load_formats()
    c = conn()

    # ------------------------------------------------------------------ sidebar
    def select_brief() -> int | None:
        briefs = store.list_briefs(c)
        with st.sidebar:
            st.markdown("### JOTA Content Studio")
            if st.button("New brief", use_container_width=True, help=T["new_brief"]):
                st.session_state["brief_id"] = store.create_brief(c)
                st.rerun()
            if not briefs:
                st.caption("No briefs yet.")
                return None
            ids = [b["id"] for b in briefs]
            cur = st.session_state.get("brief_id")
            if cur not in ids:
                cur = ids[0]
            label = lambda i: next(
                f"#{b['id']} \u00b7 {config.GOALS.get(b['goal'], 'No goal')} \u00b7 {b['product'] or 'No product'} \u00b7 {b['n_sources']} ref"
                for b in briefs if b["id"] == i
            )
            pick = st.selectbox("Brief", ids, index=ids.index(cur), format_func=label)
            st.session_state["brief_id"] = pick
            st.caption("Times shown in India time (IST). Stored in UTC.")
            return pick


    brief_id = select_brief()


    if brief_id is None:
        st.info("No brief yet.")
        if st.button("Start a brief", type="primary"):
            st.session_state["brief_id"] = store.create_brief(c)
            st.rerun()
        return

    t_brief, t_ideas, t_decide = st.tabs(["1 \u00b7 Brief", "2 \u00b7 Ideas", "3 \u00b7 Choose and track"])
    t_refs = t_brief  # references sit under the brief, not in a tab of their own


    # ------------------------------------------------------------------ 1 brief
    def _k(name: str) -> str:
        return f"b{brief_id}_{name}"


    def _seed(brief) -> None:
        if _k("seeded") in st.session_state:
            return
        st.session_state[_k("goal")] = brief["goal"]
        st.session_state[_k("product")] = brief["product"] or None
        for f in ("feeling", "language", "audience", "occasion", "crew", "location", "time_budget", "constraints"):
            st.session_state[_k(f)] = brief[f]
        truths = json.loads(brief["truths_json"]) + [""] * config.MAX_TRUTHS
        for n in range(config.MAX_TRUTHS):
            st.session_state[_k(f"truth{n}")] = truths[n]
        st.session_state[_k("seeded")] = True


    def _autosave() -> None:
        g = lambda n: st.session_state.get(_k(n))
        store.save_brief(
            c, brief_id, goal=g("goal"), product=g("product") or "", feeling=g("feeling"), language=g("language"),
            audience=g("audience"), occasion=g("occasion"), crew=g("crew"), location=g("location"),
            time_budget=g("time_budget"), constraints=g("constraints"),
            truths=[g(f"truth{n}") or "" for n in range(config.MAX_TRUTHS)],
        )


    def _pick_goal(g: str) -> None:
        st.session_state[_k("goal")] = g
        _autosave()


    def _goal_suggestions() -> None:
        ranked = strategy.rank(c)
        hot = [r for r in ranked if r["recommended"]]
        with st.expander("Which goals fit JOTA? (evidence, not a choice)", expanded=bool(hot)):
            if not hot:
                st.caption("No saved lessons or results point to a goal yet. Brand.md supports all four, so choose the one you want to test.")
            for r in ranked:
                st.markdown(f"**{r['label']}** \u2014 {r['help']}  \n" + (" ".join(f"\u2022 {safe(e)}" for e in r["evidence"]) or "\u2022 No saved evidence yet.")
                            + f"  \n_Brand.md: \u201c{r['brand']}\u201d_")
                if r["recommended"]:
                    st.button(f"Use {r['label']}", key=_k(f"use_{r['goal']}"), on_click=_pick_goal, args=(r["goal"],))
            perf = performance.summary(c)
            if perf["n"] and perf["need"]:
                st.caption(f"{perf['n']} measured result(s) so far. Comparing posts needs {perf['need']} more of the same metric.")


    brief = store.get_brief(c, brief_id)
    _seed(brief)

    with t_brief:
        _banner = learn.transfer_block(c, store.get_brief(c, brief_id))
        if _banner:
            sug = _banner["suggested_goal_for_review"]
            st.info(f"Carrying lesson {_banner['lesson_id']} from {_banner['reference_id']}: {_banner['approved_lesson']}  \n"
                    f"Suggested goal: {config.GOAL_LABEL.get(sug['goal'], 'none')} \u2014 {sug['reason']}. Your confirmed goal is the one below.")
        st.subheader("What should this post do?", help=T["goal"])
        _goal_suggestions()
        st.radio(
            "Goal", list(config.GOALS), index=None, key=_k("goal"), label_visibility="collapsed",
            format_func=lambda g: f"{config.GOAL_LABEL[g]} \u2014 {config.GOAL_HELP[g]}", on_change=_autosave, help=T["goal"])
        goal = st.session_state.get(_k("goal"))
        cur_product = st.session_state.get(_k("product"))
        product_options = config.PRODUCTS + ([cur_product] if cur_product and cur_product not in config.PRODUCTS else [])
        st.selectbox("Product", product_options, index=None, accept_new_options=True, key=_k("product"),
                     placeholder="Choose or type a product", on_change=_autosave, help=T["product"])
        if goal == "emotion":
            st.text_input("Which feeling? (required for Feel something)", key=_k("feeling"), on_change=_autosave, placeholder="Affection, nostalgia\u2026", help=T["feeling"])
        elif goal:
            st.text_input("Feeling to aim for (optional, change freely)", key=_k("feeling"), on_change=_autosave,
                          placeholder=config.SUGGESTED_FEELING[goal])
        with st.expander("More details (optional)"):
            col1, col2 = st.columns(2)
            with col1:
                st.text_input("Occasion", key=_k("occasion"), on_change=_autosave, help=T["occasion"])
                st.text_input("Audience", key=_k("audience"), on_change=_autosave, help=T["audience"])
                st.text_input("Language", key=_k("language"), on_change=_autosave, help=T["language_create"])
            with col2:
                st.text_input("Crew", key=_k("crew"), on_change=_autosave, placeholder="1\u20132 people, phone", help=T["crew"])
                st.text_input("Location", key=_k("location"), on_change=_autosave, help=T["location"])
                st.text_input("Time available", key=_k("time_budget"), on_change=_autosave, help=T["time_available"])
            st.text_area("Other constraints", key=_k("constraints"), on_change=_autosave, height=80, help=T["constraints"])
            st.markdown("**Confirmed product truths** (up to four)")
            tcols = st.columns(2)
            for n in range(config.MAX_TRUTHS):
                with tcols[n % 2]:
                    st.text_input(f"Truth {n + 1}", key=_k(f"truth{n}"), on_change=_autosave, label_visibility="collapsed",
                                  placeholder=f"Truth {n + 1}")
        st.caption("Saved automatically on this computer.")


    # ------------------------------------------------------------------ 2 references
    def _metric_inputs(prefix: str) -> dict:
        cols = st.columns(4)
        names = ["views", "likes", "comments", "saves", "shares", "reposts", "subscribers"]
        vals = {}
        for n, name in enumerate(names):
            with cols[n % 4]:
                vals[name] = st.text_input(name.title(), key=f"{prefix}_{name}", placeholder="unknown")
        return vals


    def _parse_metrics(vals: dict) -> dict:
        return {k: store.parse_count(v, k.title()) for k, v in vals.items()}


    with t_refs:
        sources = store.list_sources(c, brief_id)
        st.subheader(f"References ({len(sources)}/{config.MAX_SOURCES})")
        if not sources:
            st.info("No references yet. Add an Instagram or YouTube link with what you saw.")
        for s in sources:
            snaps = store.snapshots_for(c, s["id"])
            with st.expander(f"{s['platform'].title()} \u00b7 {s['content_id']} \u00b7 {s['publisher'] or 'publisher unknown'}"):
                st.markdown(f"[Open original]({s['url']})")
                st.markdown("**Viewing notes**")
                st.text(s["notes"])
                st.write(f"Published: {to_display(s['published_at']) if s['published_at'] else 'unknown'}  \u00b7  JOTA fit: "
                         f"{s['jota_fit'] if s['jota_fit'] is not None else 'not rated'}")
                if snaps:
                    rows = [{"captured (IST)": to_display(x["captured_at"]), "origin": x["origin"],
                             **{m: x[m] for m in store.METRIC_FIELDS}} for x in snaps]
                    st.dataframe(rows, hide_index=True, use_container_width=True)
                    st.caption("Blank cells are unknown, not zero.")
                else:
                    st.caption("No metrics. This reference is still usable on its viewing notes.")
                with st.form(f"snap_{s['id']}", clear_on_submit=True):
                    st.markdown("Add a metrics snapshot")
                    vals = _metric_inputs(f"snap{s['id']}")
                    if st.form_submit_button("Save snapshot", help=T["snapshot"]):
                        try:
                            store.add_snapshot(c, s["id"], _parse_metrics(vals))
                            st.rerun()
                        except store.StoreError as exc:
                            st.error(str(exc))
                if st.button("Remove reference", key=f"rm{s['id']}"):
                    store.remove_source(c, s["id"])
                    st.rerun()

        st.markdown("#### Add a reference")
        with st.form("add_source", clear_on_submit=True):
            link = st.text_input("Instagram or YouTube link")
            notes = st.text_area("What you saw (viewing notes)", height=100,
                                 help=None, placeholder="The gesture, the reaction, what happens at the turn.")
            c1, c2, c3 = st.columns(3)
            publisher = c1.text_input("Publisher")
            published = c2.date_input("Published on", value=None, format="DD/MM/YYYY")
            fit = c3.selectbox("JOTA fit (0\u20135)", [None, 0, 1, 2, 3, 4, 5], format_func=lambda v: "not rated" if v is None else str(v), help=T["jota_fit"])
            st.markdown("Metrics you can see (leave blank when unknown)")
            vals = _metric_inputs("new")
            if st.form_submit_button("Add reference", type="primary", help=T["add_reference"]):
                try:
                    store.add_source(c, brief_id, link, publisher, notes, published, fit, _parse_metrics(vals))
                    st.rerun()
                except store.StoreError as exc:
                    st.error(str(exc))


        with st.expander("Optional: discover short videos on YouTube"):
            yt_key = youtube.load_key()
            if not yt_key:
                st.info("No YouTube key set. Add YOUTUBE_API_KEY to .env to enable this. Manual references work without it.")
            cache = st.session_state.setdefault("yt_cache", youtube.Cache())
            q_col, w_col = st.columns([3, 1])
            query = q_col.selectbox("Query (editable)", youtube.SUGGESTED_QUERIES, accept_new_options=True, key="yt_query")
            window = w_col.selectbox("Window", list(youtube.WINDOWS), key="yt_window")
            days = youtube.WINDOWS[window]
            if st.button("Search YouTube", disabled=not yt_key or not (query or "").strip(), help=T["search_yt"]):
                st.session_state["yt_active"] = (query.strip(), days)
            active = st.session_state.get("yt_active")
            if active and yt_key:
                def _fetch():
                    client = youtube.Client(yt_key)
                    try:
                        return client.search(active[0], active[1])
                    finally:
                        client.close()
                try:
                    with st.spinner("Searching YouTube\u2026"):
                        fetched_at, vids = cache.get_or_fetch(active, _fetch)
                except youtube.DiscoveryError as exc:
                    st.session_state.pop("yt_active", None)
                    (st.info if exc.kind == "empty" else st.error)(str(exc))
                    if exc.kind in ("timeout", "failed"):
                        st.caption("Press Search again to retry. Nothing was cached.")
                else:
                    now = datetime.now(timezone.utc)
                    st.caption(f"Short video candidates (180 s or less). Duration alone cannot confirm a Short, and India availability "
                               f"does not prove an Indian audience. Fetched {to_display(fetched_at.isoformat())}. Results stay cached until you search a new query.")
                    by_id = {v.video_id: v for v in vids}
                    cands = [ranking.Candidate(v.video_id, "youtube", v.views, v.published_at, v.likes, v.comments, v.subscribers) for v in vids]
                    ranked = ranking.rank_cohort(cands, now, days * 24)
                    st.caption("Score is a way to choose what to inspect. It never decides which JOTA idea wins. " + ranking.INDEPENDENT)
                    rows = []
                    for r in ranked:
                        v = by_id[r.key]
                        rows.append({
                            "score": r.score if r.score is not None else ranking.INSUFFICIENT, "coverage": f"{round(r.coverage * 100)}%",
                            "title": v.title, "channel": v.channel_title, "views": v.views, "views/h (lifetime avg)": None if r.raw["views_per_hour"] is None else round(r.raw["views_per_hour"], 1),
                            "views/subscriber": None if r.raw["views_per_subscriber"] is None else round(r.raw["views_per_subscriber"], 3),
                            "engagement": None if r.raw["engagement"] is None else round(r.raw["engagement"], 4),
                            "likes": v.likes, "comments": v.comments, "subscribers": v.subscribers,
                            "age h": round(ranking.age_hours(v.published_at, now), 1), "id": v.video_id,
                        })
                    st.dataframe(rows, hide_index=True, use_container_width=True)
                    st.caption("Blank means hidden or unavailable, not zero. Unranked videos stay selectable.")
                    pick = st.selectbox("Add to this brief", [r["id"] for r in rows], index=None,
                                        format_func=lambda i: f"{by_id[i].title[:70]} \u00b7 {by_id[i].channel_title}")
                    if pick:
                        v = by_id[pick]
                        with st.form("yt_add", clear_on_submit=True):
                            yt_notes = st.text_area("What you saw (viewing notes)", height=80)
                            yt_fit = st.selectbox("JOTA fit (0\u20135)", [None, 0, 1, 2, 3, 4, 5], format_func=lambda x: "not rated" if x is None else str(x), help=T["jota_fit"])
                            if st.form_submit_button("Add reference", help=T["add_reference"]):
                                try:
                                    store.add_source(c, brief_id, v.url, v.channel_title, yt_notes, None, yt_fit,
                                                     {"views": v.views, "likes": v.likes, "comments": v.comments, "subscribers": v.subscribers,
                                                      "duration_s": v.duration_s},
                                                     published_at=v.published_at.astimezone(timezone.utc).isoformat(timespec="seconds"),
                                                     origin="youtube_api")
                                    st.rerun()
                                except store.StoreError as exc:
                                    st.error(str(exc))
            st.caption("Instagram stays manual. Live search is unverified until run with a real key.")


    def _preview(ipid: str, text: str, where: str = "paste") -> None:
        with st.spinner("Checking\u2026"):
            report = store.preview_result(c, ipid, text)
        if not report.ok:
            st.error("Import failed. Nothing was saved and earlier work is unchanged.")
            for e in report.errors:
                st.markdown(f"- {safe(e)}")
        else:
            for w in report.warnings:
                st.warning(w)
            d = report.data
            st.success(f"Valid. {len(d['shortlist'])} hooks, {len(d['ideas'])} ideas. Review, then save.")
            if not d["ideas"]:
                st.info("No idea fits. " + d["decision_reason"])
            for i in d["ideas"]:
                st.markdown(f"**{safe(i['id'])} \u00b7 {safe(i['title'])}** \u00b7 {i['medium']} \u00b7 format {safe(i['format_id'])} "
                            f"{safe(FORMATS.get(i['format_id'], ''))}  \n_{safe(i['hook'])}_")
            if st.button("Save to this packet", type="primary", help=T["save_packet"], key=f"save_{where}_{ipid}"):
                try:
                    n = store.save_result(c, ipid, text)
                    st.session_state["active_packet"] = ipid
                    st.session_state["flash"] = f"Saved {n} idea(s) to {ipid}. Open tab 3 \u00b7 Choose and track."
                    st.rerun()
                except store.StoreError as exc:
                    st.error(str(exc))


    def _gemini_ideas() -> None:
        st.subheader("Generate ideas", help=T["gen_ideas"])
        brief = store.get_brief(c, brief_id)
        problems = store.brief_problems(brief, len(store.list_sources(c, brief_id)))
        if problems:
            st.info("Finish step 1 first: " + " ".join(problems))
            return
        if not gemini.ready():
            st.info("Add a free Gemini key in Settings \u2192 Connections to generate ideas here. Or use the option below.")
            return
        if st.button("Generate ideas with Gemini", type="primary", help=T["gen_ideas"]):
            with st.spinner("Writing the packet and asking Gemini. This can take a minute or two\u2026"):
                try:
                    pid = store.export_packet(c, brief_id)
                    st.session_state["active_packet"] = pid
                    st.session_state["gen"] = {"pid": pid, "text": None, "error": None}
                    text, _ = generate.ideas_for_packet(c, pid)
                    st.session_state["gen"]["text"] = text
                except generate.GenerateError as exc:
                    st.session_state["gen"]["error"] = (str(exc), exc.details)
                except store.StoreError as exc:
                    st.session_state["gen"] = {"pid": None, "text": None, "error": (str(exc), [])}
        st.caption("Sends your brief, your notes and the JOTA files to Google (free tier). Nothing is saved until you press Save.")
        g = st.session_state.get("gen")
        if not g:
            return
        if g["error"]:
            st.error(g["error"][0] + " Nothing was saved. Try again, or use the option below.")
            for d in g["error"][1]:
                st.caption(safe(d))
        elif g["text"] and (row := store.get_packet(c, g["pid"])) is not None and row["result_json"] is None:
            _preview(g["pid"], g["text"], "gen")


    # ------------------------------------------------------------------ 3 packet
    with t_ideas:
        _gemini_ideas()
    t_packet = t_import = t_ideas.expander("Use ChatGPT or Claude Code instead")

    def status_pill(row) -> str:
        return ('<span class="pill wait">Awaiting analysis</span>' if store.packet_status(row) == "awaiting_analysis"
                else '<span class="pill">Analysed</span>')


    with t_packet:
        brief = store.get_brief(c, brief_id)
        sources = store.list_sources(c, brief_id)
        problems = store.brief_problems(brief, len(sources))
        st.subheader("Export a packet")
        if problems:
            st.warning("Before you can export: " + " ".join(problems))
        if st.button("Export packet", type="primary", disabled=bool(problems), help=T["export"]):
            with st.spinner("Writing packet\u2026"):
                try:
                    pid = store.export_packet(c, brief_id)
                    st.session_state["active_packet"] = pid
                    st.rerun()
                except store.StoreError as exc:
                    st.error(str(exc))
        st.caption("Every export is a new packet with a new ID. Earlier packets are never changed.")

        packets = store.list_packets(c)
        if not packets:
            st.info("No packets yet.")
        else:
            ids = [p["id"] for p in packets]
            active = st.session_state.get("active_packet")
            if active not in ids:
                active = ids[0]
            pid = st.selectbox("Packet", ids, index=ids.index(active),
                               format_func=lambda i: f"{i} \u00b7 {config.GOALS[store.get_packet(c, i)['goal']]} \u00b7 "
                                                     f"{'awaiting analysis' if store.get_packet(c, i)['result_json'] is None else 'analysed'}")
            st.session_state["active_packet"] = pid
            row = store.get_packet(c, pid)
            st.markdown(status_pill(row), unsafe_allow_html=True)
            st.write(f"Created {to_display(row['created_at'])} \u00b7 version {row['version']}"
                     + (f" \u00b7 revises {row['parent_packet_id']}" if row["parent_packet_id"] else ""))
            st.write(f"File: exports/{pid}/packet.md")
            path = store.packet_path(pid)
            if path.is_file():
                st.download_button("Download packet.md", path.read_bytes(), file_name="packet.md", mime="text/markdown")
            else:
                st.error("packet.md is missing from the exports folder.")
            if store.packet_status(row) == "awaiting_analysis":
                st.markdown("**Give this to Claude Code** (or upload packet.md to ChatGPT and ask for the JSON only):")
                st.code(store.operator_instruction(), language=None, wrap_lines=True)
                st.caption("Claude Code writes ideas.json beside the packet. Then open tab 4.")


    # ------------------------------------------------------------------ 4 import
    with t_import:
        st.subheader("Load the returned JSON")
        packets = store.list_packets(c)
        open_packets = [p for p in packets if p["result_json"] is None]
        if not packets:
            st.info("Export a packet first.")
        elif not open_packets:
            st.info("Every packet already has a saved result. Revise an idea or export a new packet to analyse again.")
        else:
            ids = [p["id"] for p in open_packets]
            want = st.session_state.get("active_packet")
            ipid = st.selectbox("Packet awaiting analysis", ids, index=ids.index(want) if want in ids else 0, key="import_packet")
            text_key = f"paste_{ipid}"
            left, right = st.columns([1, 3])
            with left:
                if st.button("Load ideas.json from the packet folder", help=T["load_ideas"]):
                    try:
                        found = store.read_ideas_file(ipid)
                    except (store.StoreError, OSError, UnicodeDecodeError) as exc:
                        st.error(f"Could not read ideas.json: {exc}")
                        found = None
                    else:
                        if found is None:
                            st.warning("No ideas.json beside this packet yet.")
                        else:
                            st.session_state[text_key] = found
            text = st.text_area("Or paste the JSON", key=text_key, height=260, help=T["paste_json"])
            if text.strip():
                _preview(ipid, text)
            else:
                st.caption("Awaiting analysis.")


    # ------------------------------------------------------------------ 5 compare and decide
    VERDICT_LABEL = {"approve": "Approved", "revise": "Revise", "reject": "Rejected"}

    with t_decide:
        analysed = [p for p in store.list_packets(c) if p["result_json"] is not None]
        if not analysed:
            st.info("Nothing to compare yet. Generate and save ideas in tab 2 first.")
        else:
            ids = [p["id"] for p in analysed]
            want = st.session_state.get("active_packet")
            dpid = st.selectbox("Packet", ids, index=ids.index(want) if want in ids else 0, key="decide_packet")
            row = store.get_packet(c, dpid)
            pdata = store.packet_data(row)
            result = store.get_result(row)
            ideas = store.list_ideas(c, dpid)
            st.markdown(f"**Goal:** {safe(pdata['brief']['goal_label'])} \u00b7 **Product:** {safe(pdata['brief']['product'])}"
                        + (f" \u00b7 **Feeling:** {safe(pdata['brief']['feeling'])}" if pdata["brief"].get("feeling") else ""))
            if not ideas:
                st.warning("No idea fits this brief.")
                st.markdown(safe(result["decision_reason"]))
                st.caption("Add the missing input, then export a new packet.")
            else:
                st.markdown("**Hooks ranked**")
                for n, h in enumerate(result["shortlist"], 1):  # a list, not a table: long Hinglish hooks wrap on a phone
                    st.markdown(f"{n}. {safe(h['hook'])}  \n&nbsp;&nbsp;&nbsp;&nbsp;{safe(FORMATS.get(h['format_id'], ''))}")
                st.markdown("**Why this order**  \n" + safe(result["decision_reason"]))
                cols = st.columns(len(ideas))
                payloads = {}
                for col, idea in zip(cols, ideas):
                    p = json.loads(idea["payload_json"])
                    payloads[idea["id"]] = p
                    with col:
                        st.markdown(f"##### {safe(p['title'])}" + ("  \u2605 first pick" if idea["is_recommended"] else ""))
                        st.markdown(
                            f"**{p['medium'].title()}** \u00b7 format {safe(p['format_id'])} {safe(FORMATS.get(p['format_id'], ''))} \u00b7 effort {safe(p['effort'])}  \n"
                            f"**Hook:** {safe(p['hook'])}  \n**Feeling:** {safe(p['emotion'])}  \n"
                            f"**Expected effect:** {safe(p['viewer_response'])}  \n**Serves the goal:** {safe(p['why_goal'])}  \n"
                            f"**Why {p['medium']}:** {safe(p['why_medium'])}  \n**Check:** {safe(p['check'])}"
                        )
                        last = store.decisions_for_idea(c, idea["id"])
                        if last:
                            st.markdown(f"<span class='pill'>{VERDICT_LABEL[last[0]['verdict']]}</span>", unsafe_allow_html=True)
                labels = {i["id"]: f"{i['idea_id']} \u00b7 {i['title']}" for i in ideas}
                chosen = st.radio("Open the full brief", list(labels), format_func=lambda k: labels[k], horizontal=True)
                idea_row = next(i for i in ideas if i["id"] == chosen)
                st.markdown("**Production brief (plain text, use the copy button)**")
                st.code(store.production_brief(pdata, payloads[chosen]), language=None, wrap_lines=True)
                st.markdown("**Decide**")
                with st.form(f"decide_{chosen}", clear_on_submit=True):
                    verdict = st.radio("Verdict", ["approve", "revise", "reject"], format_func=lambda v: VERDICT_LABEL[v], horizontal=True, help=T["verdict_create"])
                    reason = st.text_area("Why", height=70, help=T["why"])
                    instruction = st.text_input("If revising: what changes?", placeholder="same goal, one actor, no dialogue", help=T["revise_what"])
                    if st.form_submit_button("Record decision", type="primary", help=T["record"]):
                        try:
                            child = store.record_decision(c, dpid, chosen, verdict, reason, instruction)
                            if child:
                                st.session_state["active_packet"] = child
                                st.session_state["flash"] = f"Revision packet {child} exported. Open tab 2 \u00b7 Ideas to generate its ideas."
                            else:
                                st.session_state["flash"] = "Decision saved."
                            st.rerun()
                        except store.StoreError as exc:
                            st.error(str(exc))
                for d in store.decisions_for_idea(c, chosen):
                    extra = f" \u2192 revision packet {d['revision_packet_id']}" if d["revision_packet_id"] else ""
                    st.markdown(f"- {VERDICT_LABEL[d['verdict']]} \u00b7 {to_display(d['decided_at'])} \u2014 {safe(d['reason'])}{extra}")

                if any(d["verdict"] == "approve" for d in store.decisions_for_idea(c, chosen)):
                    st.markdown("**After posting**")
                    st.caption("Measured results are stored apart from your verdict and go into the next packet as evidence.")
                    for r in store.results_for_idea(c, chosen):
                        den = f" per {r['denominator_value']:,.0f} {safe(r['denominator_label'])}" if r["denominator_value"] else ""
                        st.markdown(f"- {r['posted_on']} \u00b7 {r['platform']} \u00b7 {safe(r['metric'])}: {r['value']:,.2f}{den} "
                                    f"\u00b7 {r['window_hours']} h window")
                    with st.form(f"result_{chosen}", clear_on_submit=True):
                        r1, r2, r3 = st.columns(3)
                        posted = r1.date_input("Posted on", value=None, format="DD/MM/YYYY")
                        platform = r2.selectbox("Platform", list(store.RESULT_PLATFORMS))
                        window = r3.number_input("Review window (hours)", min_value=1, value=48, step=1, help=T["window_hours"])
                        m1, m2, m3, m4 = st.columns(4)
                        metric = m1.text_input("Metric", placeholder="reach, saves, replies naming the feeling", help=T["metric"])
                        value = m2.text_input("Value", help=T["value"])
                        den_label = m3.text_input("Denominator", placeholder="reach", help=T["denominator"])
                        den_value = m4.text_input("Denominator value", placeholder="unknown")
                        link = st.text_input("Post link (optional)")
                        if st.form_submit_button("Save result", help=T["save_result"]):
                            try:
                                if posted is None:
                                    raise store.StoreError("Pick the date you posted.")
                                store.log_result(c, chosen, posted, platform, metric, value, int(window), link, den_label, den_value)
                                st.session_state["flash"] = "Result saved."
                                st.rerun()
                            except store.StoreError as exc:
                                st.error(str(exc))
