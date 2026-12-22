import streamlit as st

from playlist_sorter.client import connect, save_session
from ui.data import forget_session

INSTRUCTIONS = """
The app signs in with the request headers of your browser. You only do this once:

1. Open a **private window** and sign in at [music.youtube.com](https://music.youtube.com).
2. Press **F12**, open the **Network** tab, type `browse` into the filter and refresh the page.
3. Click a **POST** request named `browse` and copy everything under **Request Headers**,
   including the `cookie` line.
4. Close the window **without signing out**. The session stays valid longer that way.
5. Paste the headers below.
"""


def show_login(reason: str) -> None:
    st.header("Connect to YouTube Music")
    st.info(reason)
    st.markdown(INSTRUCTIONS)

    headers = st.text_area(
        "Request headers",
        height=220,
        help="Saved in browser.json on this computer. Do not share that file.",
    )
    if st.button("Save and connect", type="primary", disabled=not headers.strip()):
        try:
            save_session(headers)
            connect()
        except Exception as exc:
            st.error(f"Could not connect: {exc}")
        else:
            forget_session()
            st.rerun()
