"""Shared UI helpers."""
from __future__ import annotations

import base64
import html
import re
from pathlib import Path

import streamlit as st

from jota.db import connect

_MD_SPECIAL = re.compile(r"([\\`*_{}\[\]()#+\-.!|~>$:<&])")


def safe(text) -> str:
    """Escape third-party, model or user text for st.markdown. It cannot become HTML, a link or a directive.
    Backslash-escapes every Markdown and HTML-significant character, so quotes, apostrophes and ampersands display as typed.
    For text placed inside raw HTML (unsafe_allow_html) use esc() instead."""
    return _MD_SPECIAL.sub(r"\\\1", str(text if text is not None else "")).replace("\n", "  \n")


def esc(text) -> str:
    """HTML-escape text that is placed inside a raw HTML string."""
    return html.escape(str(text if text is not None else ""), quote=True)


def conn():
    if "_conn" not in st.session_state:
        st.session_state["_conn"] = connect()
    return st.session_state["_conn"]


def goto(page: str) -> None:
    """Switch section on the next run. Safe to call from a button callback or a normal branch."""
    st.session_state["_goto"] = page


def flash(message: str) -> None:
    st.session_state["flash"] = message


LOGO = Path(__file__).resolve().parent.parent / "assets" / "jota-wordmark.svg"


def header_html() -> str:
    """Deep Forest band with the supplied JOTA wordmark (Kinetic Lime). The logo file is the user\u2019s own asset."""
    if LOGO.is_file():
        uri = "data:image/svg+xml;base64," + base64.b64encode(LOGO.read_bytes()).decode()
        mark = f'<img src="{uri}" alt="JOTA" style="height:44px;display:block">'
    else:
        mark = '<span style="color:#C8F16A;font-weight:700;font-size:1.6rem;letter-spacing:.08em">JOTA</span>'
    return ('<div class="jota-header">' + mark +
            '<span class="jota-sub">Content Studio</span></div>')


def interp(label: str, text: str) -> str:
    """Lilac panel for an interpretation. It always carries a text label, so colour is never the only cue.
    Content is HTML-escaped (this string goes through unsafe_allow_html)."""
    return f'<div class="interp"><b>{html.escape(label)}</b><br>{html.escape(str(text)).replace(chr(10), "<br>")}</div>'


def source_tile(platform: str) -> str:
    return f'<div class="source-tile">{html.escape(platform)}</div>'
