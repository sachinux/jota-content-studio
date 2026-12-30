"""Settings: Help, Connections, Automation, Data. Everything that is not a task lives here (docs/design/GUIDELINES.md)."""
from __future__ import annotations

import streamlit as st

from jota import analysis_queue as aq, connectors, gemini, governance, learn
from ui import analyse, explore, guide
from ui.common import conn, safe
from ui.tips import T


def render() -> None:
    c = conn()
    st.header("Settings")
    t_help, t_conn, t_auto, t_data = st.tabs(["Help", "Connections", "Automation", "Data"])
    with t_help:
        guide.render()
    with t_conn:
        st.markdown("**What is connected**")
        yt, gm = connectors.has_secret("YOUTUBE_API_KEY"), gemini.ready()
        apify = connectors.has_secret("APIFY_DATASET_ID") and connectors.has_secret("APIFY_TOKEN")
        st.markdown(f"- YouTube search: {'key set' if yt else 'no key yet. Discover cannot run'}  \n"
                    f"- Gemini video analysis: {'key set' if gm else 'no key yet. Analysis is off'}  \n"
                    f"- Apify dataset import: {'configured' if apify else 'not configured (optional)'}  \n"
                    "- Instagram: no public discovery. Your own saved links only.")
        st.caption("Keys are saved only in .env on this computer. They are never shown again and never leave it except to the service they belong to.")
        if not gm:
            analyse._key_entry()
        explore._status_panel(c)
    with t_auto:
        _automation(c)
    with t_data:
        n_refs = len(learn.list_refs(c))
        st.markdown("**Where your work lives**")
        st.markdown("| What | Where |\n|---|---|\n| Library, lessons, analyses, decisions | `data/jota.db` |\n"
                    "| Packets and results | `exports/` |\n| Your keys | `.env` |\n| Backups before upgrades | `data/backups/` |")
        st.caption(f"{n_refs} saved reference(s). Nothing here is shared or uploaded by the app.")


def _automation(c) -> None:
    cfg = governance.load_config()
    a = cfg["automation"]
    sm = aq.summary(c, cfg)
    on = st.toggle("Analyse discovered videos automatically", value=sm["enabled"], key="auto_on", help=T["auto_toggle"])
    if on != sm["enabled"]:
        governance.set_enabled(c, on)
        st.rerun()
    st.markdown(f"- Up to **{a['per_discovery']}** videos per discovery and **{a['per_day']}** per day (application limits, not Google quotas)  \n"
                f"- Used today: **{sm['used_today']}** of {a['per_day']}  \n"
                f"- Free tier only. Models: {', '.join(cfg['models']['allowed'])}. A paid fallback does not exist.  \n"
                f"- Retries: {a['max_attempts']} attempts, then the video is marked failed  \n"
                f"- Comments sent with a video: {'yes' if a['fetch_comments'] else 'no'}  \n"
                f"- Pilot check: {'passed' if sm['verified'] else 'not yet. The first analysis runs alone.'}")
    st.caption("Change the limits in context/governance_config.yaml, or set JOTA_ANALYSIS_PER_DISCOVERY and JOTA_ANALYSIS_PER_DAY.")
    if sm["blocked_until"]:
        st.warning("Quota reached. Paused until " + sm["blocked_until"].astimezone().strftime("%H:%M") + ".")
    if sm["counts"]:
        st.markdown("**Queue:** " + ", ".join(f"{aq.LABEL[k]} {v}" for k, v in sm["counts"].items()))
    with st.expander("Advanced: governance log"):
        rows = c.execute("SELECT * FROM governance_log ORDER BY id DESC LIMIT 40").fetchall()
        if not rows:
            st.caption("Nothing logged yet.")
        for r in rows:
            st.markdown(f"- {r['at'][11:19]} \u00b7 {r['stage']} \u00b7 {safe(r['check_name'])}: **{r['outcome']}** {safe(r['detail'])}")
        jobs = c.execute("SELECT * FROM analysis_jobs ORDER BY id DESC LIMIT 20").fetchall()
        if jobs:
            st.markdown("**Recent jobs**")
            st.dataframe([{"id": j["id"], "video": j["content_id"], "status": aq.LABEL[j["status"]], "attempts": j["attempts"],
                           "requests": j["calls"], "reason": j["reason"]} for j in jobs], hide_index=True, width="stretch")
