"""Web interface. Start with: streamlit run app.py"""

import streamlit as st

from playlist_sorter.client import NotConnectedError
from ui.data import load_library, load_tracks
from ui.login import show_login
from ui.playlist import show_playlist
from ui.sidebar import show_sidebar


def main() -> None:
    st.set_page_config(page_title="Playlist Sorter")
    try:
        library = load_library()
        if not library:
            st.warning("There are no playlists in your library.")
            return
        playlist, options = show_sidebar(library)
        show_playlist(playlist, load_tracks(playlist["playlistId"]), options)
    except NotConnectedError as exc:
        show_login(str(exc))


main()
