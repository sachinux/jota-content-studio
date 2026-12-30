"""JOTA Content Studio 1.3. Explore -> Learn -> Create. Run: streamlit run app.py (127.0.0.1 only)."""
from __future__ import annotations

import streamlit as st

st.set_page_config(page_title="JOTA Content Studio", page_icon="\u25cf", layout="wide")

from ui import gate  # noqa: E402

gate.enforce()  # hosted copies ask for a password before anything runs; local runs skip this

from jota import analysis_queue, learn  # noqa: E402
from ui import create, explore, learnings, settings  # noqa: E402
from ui.common import conn, header_html  # noqa: E402
from ui.tips import T  # noqa: E402

CSS = """
<style>
:root { --forest:#182416; --lime:#C8F16A; --lilac:#9B83E8; --mist:#F0EBFF; --accent-ink:#543988; --divider:#DCE2D8; --control:#74816F; }
.block-container { max-width:1200px; padding-left:clamp(16px,3vw,32px); padding-right:clamp(16px,3vw,32px); }
h1,h2,h3 { color: var(--forest); line-height:1.25; }
.jota-header { display:flex; align-items:center; gap:18px; background:var(--forest); padding:16px 24px; border-radius:16px; margin-bottom:12px; }
.jota-sub { color:#fff; font-family: Sora, Outfit, system-ui, sans-serif; font-size:1.05rem; letter-spacing:.04em; opacity:.9; border-left:2px solid var(--lime); padding-left:16px; }
.pill { display:inline-block; padding:2px 10px; border-radius:999px; background:var(--lime); color:var(--forest); font-size:0.8rem; font-weight:600; border:1px solid var(--forest); }
.pill.wait { background:var(--mist); color:var(--accent-ink); border-color:var(--accent-ink); }
.pill.warn { background:#fde8e8; color:#922F27; border-color:#922F27; }
/* one lime action, forest text (white on lime would be 1.29:1) */
button[data-testid="stBaseButton-primary"], button[data-testid="stBaseButton-primaryFormSubmit"] {
  background:var(--lime); color:var(--forest); border:1px solid var(--forest); font-weight:600; min-height:44px; border-radius:12px; }
button[data-testid="stBaseButton-primary"] p, button[data-testid="stBaseButton-primaryFormSubmit"] p { color:var(--forest); }
button[data-testid="stBaseButton-primary"]:hover, button[data-testid="stBaseButton-primaryFormSubmit"]:hover { background:#B7E352; border-color:var(--forest); color:var(--forest); }
button[data-testid="stBaseButton-primary"]:disabled, button[data-testid="stBaseButton-primaryFormSubmit"]:disabled { background:#E6EBDD; color:#52614F; border-color:var(--divider); }
button[data-testid="stBaseButton-secondary"], button[data-testid="stBaseButton-secondaryFormSubmit"], a[data-testid="stBaseLinkButton-secondary"] {
  min-height:44px; border:1px solid var(--control); border-radius:12px; background:#fff; color:var(--forest); }
button[data-testid="stBaseButton-secondary"]:hover, a[data-testid="stBaseLinkButton-secondary"]:hover { border-color:var(--forest); color:var(--forest); }
/* chips: 44px, selected state is explicit (fill + check mark), not colour alone */
button[aria-pressed] { min-height:44px; border:1px solid var(--control); background:#fff; border-radius:999px; }
button[aria-pressed="true"] { background:var(--forest); border-color:var(--forest); }
button[aria-pressed="true"], button[aria-pressed="true"] p { color:#fff; }
button[aria-pressed="true"]::before { content:"\2713\00a0"; color:#fff; }
/* four destinations fit on one row at 360 px */
.st-key-nav [role="radiogroup"] { gap:4px 8px; }
/* touch targets */
label[data-baseweb="radio"], label[data-baseweb="checkbox"] { min-height:44px; align-items:center; }
button[data-baseweb="tab"] { min-height:44px; }
/* keyboard focus */
.stApp :focus-visible { outline:3px solid var(--accent-ink) !important; outline-offset:2px; }
/* quiet notices: info is neutral, warnings and errors keep their colour */
[data-testid="stAlertContainer"]:has([data-testid="stAlertContentInfo"]) { background:#fff; border:1px solid var(--divider); color:var(--forest); }
/* interpretation is lilac and always labelled; observation stays on white */
.interp { background:var(--mist); border-radius:16px; padding:12px 16px; margin:8px 0; color:var(--forest); }
.interp b { color:var(--accent-ink); }
.source-tile { aspect-ratio:16/9; border-radius:16px; background:#DCE2D8; color:#52614F; display:flex; align-items:center; justify-content:center; font-size:.85rem; }
@media (prefers-reduced-motion: reduce) { * { transition:none !important; animation:none !important; } }
</style>
"""
st.markdown(CSS, unsafe_allow_html=True)

PAGES = ["Explore", "Learnings", "Create for JOTA", "Guide"]  # stable ids
NAV_LABEL = {"Explore": "Explore", "Learnings": "Notebook", "Create for JOTA": "Create", "Guide": "Settings"}
if "_goto" in st.session_state:  # consumed before the radio exists, so it may be set from any callback
    st.session_state["nav"] = st.session_state.pop("_goto")
st.session_state.setdefault("nav", PAGES[0])


@st.cache_resource
def _start_worker() -> bool:
    """One background analysis worker per server process. Reruns and new browser tabs reuse it."""
    return analysis_queue.ensure_worker()


_start_worker()
analysis_queue.ensure_worker()  # cheap and idempotent: restarts it if the thread ever died

MODES = ["Automated", "Manual"]


def _save_mode() -> None:
    learn.set_meta(conn(), "mode", st.session_state["mode"])


if "mode" not in st.session_state:  # remembered between sessions
    saved = learn.get_meta(conn(), "mode")
    st.session_state["mode"] = saved[0] if saved and saved[0] in MODES else MODES[0]

st.markdown(header_html(), unsafe_allow_html=True)
nav_col, mode_col = st.columns([4, 2])
with nav_col:
    page = st.radio("Section", PAGES, key="nav", horizontal=True, format_func=NAV_LABEL.get, label_visibility="collapsed")
with mode_col:
    st.radio("Mode", MODES, key="mode", horizontal=True, on_change=_save_mode, help=T["mode"])
if st.session_state.get("flash"):
    st.success(st.session_state.pop("flash"))

{"Explore": explore.render, "Learnings": learnings.render, "Create for JOTA": create.render, "Guide": settings.render}[page]()
