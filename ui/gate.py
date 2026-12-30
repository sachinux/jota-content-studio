"""Password gate for a hosted copy. Off locally. On when JOTA_APP_PASSWORD is set; JOTA_HOSTED=1 refuses to run without one."""
from __future__ import annotations

import hmac
import os
import time

import streamlit as st


def _password() -> str:
    return os.environ.get("JOTA_APP_PASSWORD", "").strip()


def required() -> bool:
    return bool(_password()) or os.environ.get("JOTA_HOSTED", "") == "1"


def check(typed: str, expected: str) -> bool:
    return bool(expected) and hmac.compare_digest(typed.encode(), expected.encode())


def enforce() -> None:
    """Call before anything else touches data or starts the worker. Stops the script until the password is right."""
    if not required():
        return
    expected = _password()
    if not expected:
        st.error("This hosted copy has no password set. Add JOTA_APP_PASSWORD in the host secrets.")
        st.stop()
    if st.session_state.get("_unlocked"):
        return
    st.title("JOTA Content Studio")
    with st.form("gate"):
        typed = st.text_input("Password", type="password")
        ok = st.form_submit_button("Open", type="primary")
    if ok:
        if check(typed, expected):
            st.session_state["_unlocked"] = True
            st.rerun()
        time.sleep(1.5)  # slows guessing
        st.error("Wrong password.")
    st.stop()
