"""Explore: the default screen. No goal, product, keyword, link or notes needed."""
from __future__ import annotations

from datetime import datetime, timezone

import streamlit as st

from jota import analysis_queue as aq, connectors, discovery_plan as dplan, explain, gemini, governance, learn, ranking, store
from jota.db import to_display
from ui import analysis_view
from ui.common import conn, esc, flash, goto, safe, source_tile
from ui.tips import T

AUTO = "Automatic"
TOPIC_CHOICES = [AUTO] + sorted({q for pool in dplan.SEEDS.values() for q in pool})  # optional quick picks, never the limit
PAGE = 6  # cards shown at a time; "Show more" adds this many


def _count(v) -> str:
    return "hidden or unavailable" if v is None else f"{int(v):,}"


def _open_entry(ref_id: int) -> None:
    st.session_state["open_ref"] = ref_id
    goto("Learnings")


def _display_order(items: list[dict]) -> list[dict]:
    """Rows in the order the cards are shown: ranked groups first (best first), then the review queue."""
    groups: dict[tuple, list] = {}
    for it in (i for i in items if i["ranked"]):
        groups.setdefault((it["query"], it["lane"]), []).append(it)
    out = [it["row"] for members in groups.values() for it in sorted(members, key=lambda x: x["rank"])]
    return out + [it["row"] for it in items if not it["ranked"]]


def _saved_ids(c) -> set[str]:
    return {r["content_id"] for r in c.execute("SELECT content_id FROM lib_refs WHERE platform='youtube'")}


def _run_discover(c, topic: str, custom: str, interests: str, use_gemini: bool, language: str | None, days: int) -> None:
    if interests is not None:
        dplan.set_interests(c, interests)
    typed = custom.strip() or (topic if topic and topic != AUTO else "")
    ss = st.session_state
    seen = ss.setdefault("explore_seen", set())
    try:
        pl = dplan.for_click(c, session=ss, custom=typed, use_gemini=use_gemini)
        slots = pl["slots"]
        labels = {s.query: {"bucket": s.bucket, "origin": s.origin} for s in slots}
        result = connectors.discover(queries=[s.query for s in slots], modes=[s.mode for s in slots], days=days,
                                     language=language, fetch=connectors.get, include_trending=True,
                                     labels=labels, skip_ids=seen | _saved_ids(c))
    except RuntimeError as exc:  # no key
        ss["explore_result"] = {"rows": [], "errors": [str(exc)], "fetched_utc": None, "queries": [], "local_error": True}
        return
    seen.update(r["video_id"] for r in result["rows"])
    shown = _display_order(explain.rank_explore(result["rows"], days))[:PAGE]
    result["auto"] = aq.enqueue(c, [{"video_id": r["video_id"], "url": r["url"], "duration": r["duration"], "public": True}
                                    for r in shown if r["platform"] == "YouTube"])
    result.update(days=days, note=pl["note"], slots=[s.as_dict() for s in slots])
    ss["explore_result"] = result
    ss["explore_show"] = PAGE
    learn.record_live_search(c, len(result["rows"]), result["errors"])


def _status_panel(c) -> None:
    _key_entry()
    s = learn.connector_status(c, youtube_key_present=connectors.has_secret("YOUTUBE_API_KEY"),
                               apify_configured=connectors.has_secret("APIFY_DATASET_ID") and connectors.has_secret("APIFY_TOKEN"))
    with st.expander("Status"):
        a, b = st.columns(2)
        with a:
            st.markdown("**Provider readiness**")
            for k, v in s["provider_readiness"].items():
                st.markdown(f"- {k}: {safe(v)}")
            st.markdown("**Imported data**")
            st.markdown(f"- {s['imported_data']['Instagram links saved from a dataset import']} Instagram links saved from a dataset import  \n"
                        f"- {s['imported_data']['label']}")
        with b:
            st.markdown("**Live search**")
            st.markdown(f"- YouTube: {safe(s['live_search']['YouTube'])}")
            if s["live_search"]["last_checked_utc"]:
                st.markdown(f"- Last search {to_display(s['live_search']['last_checked_utc'])}, {s['live_search']['last_count']} results")
            st.markdown(f"- Instagram: {s['live_search']['Instagram']}")
            st.markdown("**Personal bookmarks**")
            st.markdown(f"- {s['personal_bookmarks']['Saved references']} saved  \n- {s['personal_bookmarks']['label']}")


def _key_entry() -> None:
    if connectors.has_secret("YOUTUBE_API_KEY"):
        return
    with st.form("yt_key", clear_on_submit=True):
        key = st.text_input("YouTube API key (saved only in .env on this Mac)", type="password", help=T["yt_key"])
        if st.form_submit_button("Save key", help=T["save_key"]):
            try:
                connectors.save_secret("YOUTUBE_API_KEY", key)
                flash("Key saved locally. Click Discover videos to test it.")
                st.rerun()
            except RuntimeError as exc:
                st.error(str(exc))


def _analysis_block(c, row: dict, idx: int) -> None:
    vid = row["video_id"]
    job = aq.status_for(c, [vid]).get(vid)
    if not job:
        return
    active = job["status"] in aq.ACTIVE
    ref_id = job["ref_id"]

    @st.fragment(run_every=4 if active else None)
    def body() -> None:
        cc = conn()
        j = aq.status_for(cc, [vid]).get(vid)
        if active and j and j["status"] not in aq.ACTIVE:
            st.rerun()  # the job finished: refresh the page once
        with st.container(border=True):
            st.markdown("**Creative analysis** " + analysis_view.chip(j))
            if j["status"] in ("ready", "partial") and j["analysis_id"]:
                a = cc.execute("SELECT * FROM analyses WHERE id=?", (j["analysis_id"],)).fetchone()
                if a and a["schema_version"] == 2:
                    analysis_view.render(cc, a, learn.get_ref(cc, ref_id), key=f"ex{idx}_{vid}")
                elif a:
                    st.caption("An earlier analysis exists. Open it in the Notebook.")
            elif j["status"] in ("failed", "quota_reached", "skipped") and j["reason"]:
                st.caption(j["reason"])
            elif j["status"] == "queued":
                st.caption((j["reason"] + ". Next try " + to_display(j["next_attempt_at"]) + ".") if j["reason"].startswith("Retrying") and j["next_attempt_at"]
                           else "Waiting its turn. Analyses run one at a time in the background.")
            elif j["status"] in ("analysing", "validating"):
                st.caption("Gemini is working. You can keep browsing.")
    body()


def _queue_strip(c) -> None:
    active = aq.summary(c)["active"] > 0

    @st.fragment(run_every=5 if active else None)
    def body() -> None:
        cc = conn()
        sm = aq.summary(cc)
        if active and sm["active"] == 0:
            st.rerun()
        if not sm["enabled"]:
            st.caption("Auto-analysis is off. Turn it on in Settings.")
            return
        parts = [f"{aq.LABEL[k].lower()} {v}" for k, v in sm["counts"].items() if k in ("analysing", "validating", "queued", "ready", "partial", "failed", "quota_reached") and v]
        line = "Auto-analysis: " + (", ".join(parts) if parts else "nothing queued") + f" \u00b7 {sm['used_today']} of {sm['per_day']} used today"
        st.caption(line)
        if sm["blocked_until"]:
            st.warning("Gemini quota reached. Analysis is paused until " + to_display(sm["blocked_until"].isoformat()) + ". Nothing is billed.")
        elif not sm["verified"] and gemini.ready():
            st.caption("The first analysis runs alone as a pilot. More follow once it passes every check.")
    body()


def _scored_card(c, item: dict, idx: int) -> None:
    row = item["row"]
    if not item["ranked"]:
        st.markdown(f"<span class='pill wait'>{esc('Not ranked \u00b7 ' + item['reliability'])}</span>", unsafe_allow_html=True)
    _card(c, row, idx)
    _analysis_block(c, row, idx)
    with st.expander("Why this was picked"):
        if item["ranked"]:
            st.markdown(f"**#{item['rank']} \u00b7 score {item['score']} \u00b7 reliability: {item['reliability']}**  \n"
                        "Ranked within this search only.")
        if item["because"]:
            st.markdown("**What counted**")
            for b in item["because"]:
                st.markdown(f"- {safe(b)}")
        st.markdown("**What was not available**")
        for m in item["missing"]:
            st.markdown(f"- {safe(m)}")
        st.markdown(f"**How reliable:** {safe(item['reliability'])}. {safe(item['reliability_why'])}")
        for cv in item["caveats"]:
            st.caption(cv)


def _card(c, row: dict, idx: int) -> None:
    """Thumbnail (built from the video ID, shown not stored), title, one primary action. Everything else is on request."""
    pic, body = st.columns([1, 2])
    if row["platform"] == "YouTube" and row.get("video_id"):
        pic.image(f"https://i.ytimg.com/vi/{row['video_id']}/mqdefault.jpg", width="stretch")
    else:
        pic.markdown(source_tile(row["platform"]), unsafe_allow_html=True)
    body.markdown(f"**{safe(row['title'] or 'Untitled')}**  \n{safe(row['creator'] or 'Unknown creator')} \u00b7 {row['platform']} \u00b7 "
                  f"{to_display(row['published']) if row['published'] else 'date unknown'} \u00b7 {row['duration']} s")
    m = row["metrics"]
    body.caption(f"Public counts when fetched \u2014 views: {_count(m.get('viewCount'))} \u00b7 likes: {_count(m.get('likeCount'))} \u00b7 "
                 f"comments: {_count(m.get('commentCount'))}")
    a, b, g = body.columns([1.4, 1, 1])
    yt = row["platform"] == "YouTube"
    if a.button("Learn from this" if yt else "Save to library", type="primary", key=f"save_{idx}_{row['video_id']}",
                help=T["learn_this" if yt else "save_library"], width="stretch"):
        ref_id, created = learn.save_ref(c, row["url"], "discover")
        if yt and gemini.ready():
            st.session_state["auto_analyse"] = ref_id  # this click is the explicit request
        flash(f"Saved as R{ref_id}." if created else f"R{ref_id} was already saved. Opened it.")
        _open_entry(ref_id)
        st.rerun()
    b.link_button("Open original", row["url"], key=f"open_{idx}_{row['video_id']}", help=T["open_original"], width="stretch")
    if yt and g.button("Save for later", key=f"later_{idx}_{row['video_id']}", help=T["save_library"], width="stretch"):
        ref_id, created = learn.save_ref(c, row["url"], "discover")
        flash(f"Saved as R{ref_id}." if created else f"R{ref_id} was already saved.")
        st.rerun()


def _read_dataset(c) -> None:
    """Automated mode reads an existing permitted dataset on the same click. A GET, never a scraper run."""
    if not (connectors.has_secret("APIFY_DATASET_ID") and connectors.has_secret("APIFY_TOKEN")):
        return
    try:
        st.session_state["imported_rows"] = connectors.instagram_dataset(fetch=connectors.get)
        st.session_state.pop("imported_error", None)
    except RuntimeError as exc:
        st.session_state["imported_rows"] = []
        st.session_state["imported_error"] = str(exc)


def _imported_section(c) -> None:
    configured = connectors.has_secret("APIFY_DATASET_ID") and connectors.has_secret("APIFY_TOKEN")
    rows = st.session_state.get("imported_rows", [])
    if not configured and not rows:
        return
    st.subheader("Imported Instagram links")
    st.caption("From an existing dataset you own. Not live Instagram discovery. Links only, no counts.")
    if st.session_state.get("imported_error"):
        st.warning(st.session_state["imported_error"])
    for n, r in enumerate(rows):
        a, b = st.columns([4, 1])
        a.markdown(f"{safe(r['kind'])} \u00b7 {safe(r['url'])}")
        if b.button("Save to library", key=f"imp_{n}", help=T["save_library"]):
            ref_id, _ = learn.save_ref(c, r["url"], "imported")
            _open_entry(ref_id)
            st.rerun()


def _guide_seen() -> None:
    learn.set_meta(conn(), "guide_seen", "yes")


def _open_guide() -> None:
    _guide_seen()
    goto("Guide")


def render() -> None:
    c = conn()
    manual = st.session_state.get("mode") == "Manual"
    if not learn.get_meta(c, "guide_seen"):
        st.info("First time here? The Guide walks through a first session in about 15 minutes.")
        g1, g2, _ = st.columns([1, 1, 4])
        g1.button("Open the Guide", type="primary", on_click=_open_guide, use_container_width=True)
        g2.button("Not now", on_click=_guide_seen, use_container_width=True)
    st.header("What caught your attention today?")
    cols = st.columns(4 if manual else 3)
    go = cols[0].button("Discover videos", type="primary", use_container_width=True, help=T["discover"])
    if manual:
        if cols[1].button("Save a Reel", use_container_width=True, help=T["save_reel"]):
            st.session_state["show_save"] = not st.session_state.get("show_save", False)
    cols[-2].button("Learnings", use_container_width=True, on_click=goto, args=("Learnings",), help=T["to_learnings"])
    cols[-1].button("Create for JOTA", use_container_width=True, on_click=goto, args=("Create for JOTA",), help=T["to_create"])

    yt_ok = connectors.has_secret("YOUTUBE_API_KEY")
    st.markdown("<span class='pill'>YouTube ready</span> " if yt_ok else
                "<span class='pill warn'>YouTube needs a key (add it below). Discover cannot run without it</span> ", unsafe_allow_html=True)
    strip_slot = st.container()  # filled after Discover runs, so it never shows stale numbers
    topic, custom, interests, use_gemini, language, days = AUTO, "", None, True, None, 7  # Automated: the app plans the searches
    if manual:
        if st.session_state.get("show_save"):
            with st.form("save_reel", clear_on_submit=True):
                link = st.text_input("Paste the link you copied (Instagram Reel or YouTube)", help=T["link_in"])
                reactions = st.multiselect("How did it land? (optional)", list(learn.REACTIONS), format_func=learn.REACTIONS.get, help=T["reactions_in"])
                if st.form_submit_button("Save", type="primary"):
                    try:
                        ref_id, created = learn.save_ref(c, link)
                        if reactions:
                            learn.start_session(c, ref_id, reactions)
                        flash(f"Saved as R{ref_id}." if created else f"R{ref_id} was already saved. Opened it.")
                        st.session_state["show_save"] = False
                        _open_entry(ref_id)
                        st.rerun()
                    except store.StoreError as exc:
                        st.error(str(exc))
        with st.expander("Filters (optional)"):
            custom = st.text_input("Your own search (up to 3, comma separated)", help=T["custom_search"], max_chars=120)
            o1, o2, o3 = st.columns(3)
            topic = o1.selectbox("Topic", TOPIC_CHOICES, help=T["topic"])
            language = connectors.LANGUAGES[o2.selectbox("Language", list(connectors.LANGUAGES), help=T["language"])]
            days = o3.selectbox("Window", [7, 30], format_func=lambda d: f"Last {d} days", help=T["window"])
            interests = st.text_input("My interests (saved on this computer)", value=", ".join(dplan.get_interests(c)),
                                      help=T["interests"], max_chars=240)
            use_gemini = st.checkbox("Let Gemini suggest searches", value=True, help=T["gemini_queries"], disabled=not gemini.ready())
    else:
        st.caption("Automated: the app plans the searches. Instagram appears only from an imported dataset.")

    if go:
        with st.spinner("Planning searches and searching YouTube\u2026"):
            _run_discover(c, topic, custom, interests, use_gemini and gemini.ready(), language, days)
            if not manual:
                _read_dataset(c)

    with strip_slot:
        _queue_strip(c)

    res = st.session_state.get("explore_result")
    if res is None:
        st.info("Nothing discovered yet.")
    else:
        for e in res["errors"]:
            st.warning(e)
        rows = res["rows"]
        if not rows and not res["errors"]:
            st.info("No short videos came back for these searches.")
        if rows:
            if res.get("note"):
                st.caption(res["note"])
            au = res.get("auto")
            if au and not au["disabled"]:
                why = {}
                for _, r in au["skipped"]:
                    why[r] = why.get(r, 0) + 1
                st.caption(f"Analysis: {au['queued']} queued" + (", the first one as a pilot" if au["pilot"] else "") + f", {au['reused']} reused"
                           + ("; skipped: " + ", ".join(f"{n} {r}" for r, n in why.items()) if why else "") + ".")
            st.caption(f"{len(rows)} new short video candidates (180 s or less) \u00b7 fetched {to_display(res['fetched_utc'])} \u00b7 "
                       f"searches: {', '.join(res['queries'])}. Counts are YouTube\u2019s public figures at fetch time. "
                       f"Duration alone cannot confirm a Short. Nothing here is a trend.")
            items = explain.rank_explore(rows, res.get("days", 7))
            ranked = [i for i in items if i["ranked"]]
            queue = [i for i in items if not i["ranked"]]
            st.caption("Ranked within each search only, so a video is never compared with a different topic. "
                       "The score helps you choose what to watch. It does not predict what will work for JOTA. " + ranking.INDEPENDENT)
            groups: dict[tuple, list] = {}
            for it in ranked:
                groups.setdefault((it["query"], it["lane"]), []).append(it)
            total = len(ranked) + len(queue)
            show = st.session_state.get("explore_show", PAGE)
            n = 0
            for (query, lane), members in groups.items():
                if n >= show:
                    break
                st.subheader(f"{lane} \u00b7 {query}")
                st.caption(dplan.ORIGIN_NOTE.get(members[0]["row"].get("origin"), ""))
                for it in sorted(members, key=lambda x: x["rank"]):
                    if n >= show:
                        break
                    _scored_card(c, it, n)
                    n += 1
            if queue and n < show:
                st.subheader(f"Review queue ({len(queue)})")
                st.caption("Too little public data to rank. Still worth a look if the title catches you.")
                for it in queue:
                    if n >= show:
                        break
                    _scored_card(c, it, n)
                    n += 1
            if n < total:
                st.caption(f"Showing {n} of {total}.")
                if st.button("Show more", help=T["show_more"]):
                    st.session_state["explore_show"] = show + PAGE
                    st.rerun()
            last = learn.get_meta(c, "youtube_last_search")
            if last and not learn.get_meta(c, "youtube_relevance_checked") and not res["errors"]:
                if st.button("I opened a link and it was relevant", help=T["relevant"]):
                    learn.mark_relevance_checked(c)
                    st.rerun()

    if manual and (connectors.has_secret("APIFY_DATASET_ID") and connectors.has_secret("APIFY_TOKEN")):
        if st.button("Read the Instagram dataset", help=T["read_dataset"]):
            _read_dataset(c)
    _imported_section(c)
    _status_panel(c)
