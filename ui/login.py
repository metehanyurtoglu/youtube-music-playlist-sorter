import streamlit as st

from playlist_sorter.browser_login import sign_in
from playlist_sorter.client import connect, parse_copied_headers, save_session
from ui.data import forget_session

MANUAL_STEPS = """
1. Open a **private window** and sign in at [music.youtube.com](https://music.youtube.com).
2. Press **F12**, open the **Network** tab, type `browse` into the filter and refresh the page.
3. Click a **POST** request named `browse` and copy everything under **Request Headers**,
   including the `cookie` line.
4. Close the window **without signing out**, and paste the headers below.
"""


def show_login(reason: str) -> None:
    st.header("Connect to YouTube Music")
    st.info(reason)
    st.write(
        "A Chrome or Edge window opens where you sign in to Google. "
        "It closes by itself when you are done. This app never sees your password."
    )
    if st.button("Sign in with Google", type="primary"):
        with st.spinner("Waiting for you to sign in..."):
            use_session(sign_in)

    with st.expander("Connect without the sign-in window"):
        st.markdown(MANUAL_STEPS)
        copied = st.text_area("Request headers", height=200)
        if st.button("Connect", disabled=not copied.strip()):
            use_session(lambda: parse_copied_headers(copied))

    st.caption("The session is saved in this folder on your computer. Do not share browser.json or browser_profile.")


def use_session(get_headers) -> None:
    try:
        save_session(get_headers())
        connect()
    except Exception as exc:
        st.error(f"Could not connect: {exc}")
    else:
        forget_session()
        st.rerun()
