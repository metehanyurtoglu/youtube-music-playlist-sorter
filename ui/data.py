"""Cached access to YouTube Music, so that changing an option does not fetch everything again."""

import requests
import streamlit as st

from playlist_sorter import client

CACHE_SECONDS = 120


@st.cache_resource
def get_client():
    return client.connect()


@st.cache_data(ttl=CACHE_SECONDS, show_spinner="Loading playlists...")
def load_library() -> list[dict]:
    return client.fetch_library(get_client())


@st.cache_data(ttl=CACHE_SECONDS, show_spinner="Loading tracks...")
def load_tracks(playlist_id: str) -> list[client.Track]:
    return client.fetch_tracks(get_client(), playlist_id)


@st.cache_data(ttl=3600, show_spinner=False)
def load_cover(url: str) -> bytes | None:
    """Fetched here because browsers often refuse to load these images from another site."""
    try:
        response = requests.get(url, timeout=10)
        response.raise_for_status()
        return response.content
    except requests.RequestException:
        return None


def forget_playlists() -> None:
    load_library.clear()
    load_tracks.clear()


def forget_session() -> None:
    get_client.clear()
    forget_playlists()
