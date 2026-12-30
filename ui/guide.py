"""Guide page. Renders GUIDE.md so the written guide and the in-app guide never drift apart."""
from __future__ import annotations

import streamlit as st

from jota import config


def render() -> None:
    path = config.ROOT / "docs" / "GUIDE.md"
    if not path.is_file():
        st.info("GUIDE.md is missing from the project folder.")
        return
    text = path.read_text(encoding="utf-8")
    lines = [l for l in text.splitlines() if not l.startswith("Written for:")]
    st.markdown("\n".join(lines))
