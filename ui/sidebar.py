import streamlit as st

from playlist_sorter.models import SORT_FIELDS, SortOptions
from playlist_sorter.preferences import load_options
from ui.data import forget_playlists

LANGUAGES = {"tr_TR": "Türkçe", "en_US": "English"}


def show_sidebar(library: list[dict]) -> tuple[dict, SortOptions]:
    """Return the chosen playlist and sort options."""
    with st.sidebar:
        st.title("Playlist Sorter")
        playlist = st.selectbox("Playlist", library, format_func=lambda p: p["title"])
        options = show_options(playlist)

        st.divider()
        show_dark_mode_switch()
        if st.button("Refresh data", width="stretch"):
            forget_playlists()
            st.rerun()
    return playlist, options


def show_options(playlist: dict) -> SortOptions:
    playlist_id = playlist["playlistId"]
    saved = load_options(playlist_id, playlist["title"])

    # The playlist id in each key gives every playlist its own set of inputs.
    return SortOptions(
        locale=st.radio(
            "Sort language",
            list(LANGUAGES),
            format_func=LANGUAGES.get,
            index=list(LANGUAGES).index(saved.locale),
            key=f"locale_{playlist_id}",
        ),
        sort_by=st.selectbox(
            "Sort by",
            SORT_FIELDS,
            format_func=str.capitalize,
            index=SORT_FIELDS.index(saved.sort_by),
            key=f"sort_by_{playlist_id}",
        ),
        descending=st.checkbox("Z to A", saved.descending, key=f"descending_{playlist_id}"),
        ignore_prefixes=st.checkbox(
            'Ignore "The", "A" and "An"',
            saved.ignore_prefixes,
            key=f"ignore_prefixes_{playlist_id}",
            help='"The Wall" is sorted under W. Titles are not changed.',
        ),
    )


def show_dark_mode_switch() -> None:
    """Streamlit has no public way to switch themes while running, hence st._config."""
    current = st._config.get_option("theme.base") or st.context.theme.type
    wanted = "dark" if st.toggle("Dark mode", value=current == "dark") else "light"
    if wanted != current:
        st._config.set_option("theme.base", wanted)
        st.rerun()
