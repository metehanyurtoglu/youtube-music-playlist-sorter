"""Web interface. Start with: streamlit run app.py"""

from __future__ import annotations

import math

import pandas as pd
import requests
import streamlit as st
import ytmusicapi

from bulk_sort import CHUNK_SIZE, SLEEP_BETWEEN_CHUNKS, bulk_sort_playlist, load_resume_state
from sorter import (
    AUTH_FILE,
    SORT_FIELDS,
    AuthExpiredError,
    call_api,
    fetch_playlist,
    get_playlist_prefs,
    open_ytmusic,
    sanitize_browser_headers,
    save_playlist_prefs,
    simplify_tracks,
    sort_tracks,
    suggest_locale,
    verify_logged_in,
)
from sync import (
    SLEEP_BETWEEN_MOVES,
    compute_moves,
    count_mismatches,
    load_backup,
    restore_order,
    sort_in_place,
    undo_sort,
)

LOCALE_LABELS = {"tr_TR": "Türkçe", "en_US": "English"}
CACHE_TTL = 120  # seconds

st.set_page_config(page_title="Playlist Sorter", page_icon=None, layout="centered")


@st.cache_resource
def get_client():
    yt = open_ytmusic()
    verify_logged_in(yt)
    return yt


@st.cache_data(ttl=3600)
def account_name() -> str:
    try:
        return get_client().get_account_info().get("accountName", "")
    except Exception:
        return ""


@st.cache_data(ttl=CACHE_TTL, show_spinner="Loading playlists...")
def load_library():
    yt = get_client()
    playlists = call_api(lambda: yt.get_library_playlists(limit=None))
    # Auto-generated entries such as "Liked music" cannot be reordered.
    return [p for p in playlists if str(p.get("playlistId", "")).startswith(("PL", "VL"))]


@st.cache_data(ttl=CACHE_TTL, show_spinner="Loading tracks...")
def load_tracks(playlist_id: str):
    return simplify_tracks(fetch_playlist(get_client(), playlist_id))


def clear_caches() -> None:
    load_library.clear()
    load_tracks.clear()


def fmt_duration(seconds: float) -> str:
    if seconds < 60:
        return f"{seconds:.0f} s"
    return f"{seconds / 60:.1f} min"


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_thumbnail(url: str) -> bytes | None:
    """Fetched here because browsers often refuse to hotlink these images."""
    try:
        response = requests.get(url, timeout=10)
        response.raise_for_status()
        return response.content
    except Exception:
        return None


def playlist_thumbnail(playlist: dict) -> bytes | None:
    thumbnails = playlist.get("thumbnails") or []
    if not thumbnails:
        return None
    url = thumbnails[-1].get("url")
    return fetch_thumbnail(url) if url else None


def apply_dark_mode_toggle() -> None:
    """Streamlit has no public API for switching themes at runtime, hence st._config."""
    if "dark_mode" not in st.session_state:
        try:
            st.session_state.dark_mode = st.context.theme.type == "dark"
        except Exception:
            st.session_state.dark_mode = False

    dark = st.toggle("Dark mode", key="dark_mode")
    desired = "dark" if dark else "light"
    if st._config.get_option("theme.base") != desired:
        st._config.set_option("theme.base", desired)
        st.rerun()


def render_credentials_setup(problem: str | None = None) -> None:
    st.header("Connect to YouTube Music")
    if problem:
        st.error(problem)

    st.markdown(
        "This tool authenticates with the same request headers your browser "
        "uses. One-time setup:\n\n"
        "1. Open a **private/incognito window** and sign in at "
        "[music.youtube.com](https://music.youtube.com).\n"
        "2. Press **F12** → **Network** tab, type `browse` into the filter "
        "and refresh the page.\n"
        "3. Click a **POST** request named `browse`, scroll to "
        "**Request Headers**, select the whole section and copy it "
        "(it must include the `cookie` line).\n"
        "4. Close the incognito window **without logging out** — that keeps "
        "the copied session valid much longer.\n"
        "5. Paste everything below."
    )

    headers_raw = st.text_area(
        "Request headers",
        height=220,
        placeholder="accept: */*\naccept-language: ...\nauthorization: ...\ncookie: ...",
        help="Stored locally in browser.json (gitignored). Never share this data.",
    )

    if st.button("Save and connect", type="primary", disabled=not headers_raw.strip()):
        try:
            ytmusicapi.setup(filepath=AUTH_FILE, headers_raw=headers_raw)
            sanitize_browser_headers(AUTH_FILE)
            get_client.clear()
            clear_caches()
            verify_logged_in(open_ytmusic())
        except Exception as exc:
            st.error(
                f"Could not connect: {exc}\n\nMake sure you copied the whole "
                "Request Headers section of a logged-in POST `browse` request."
            )
        else:
            st.rerun()


try:
    library = load_library()
except FileNotFoundError:
    render_credentials_setup()
    st.stop()
except (ValueError, AuthExpiredError) as exc:
    render_credentials_setup(str(exc))
    st.stop()

with st.sidebar:
    st.title("Playlist Sorter")

    if not library:
        st.warning("No playlists found in your library.")
        st.stop()

    selected = st.selectbox(
        "Playlist",
        library,
        format_func=lambda p: f"{p.get('title', '?')} — {p.get('count', '?')} tracks",
    )
    playlist_id = selected["playlistId"]
    playlist_name = selected.get("title", playlist_id)

    prefs = get_playlist_prefs(playlist_id)
    default_locale = prefs.get("locale") or suggest_locale(playlist_name)

    locale = st.radio(
        "Sort language",
        options=list(LOCALE_LABELS),
        format_func=LOCALE_LABELS.get,
        index=list(LOCALE_LABELS).index(default_locale),
        key=f"locale_{playlist_id}",
    )
    sort_by = st.selectbox(
        "Sort by",
        SORT_FIELDS,
        format_func=str.capitalize,
        index=SORT_FIELDS.index(prefs.get("sort_by", "title")),
        key=f"field_{playlist_id}",
    )
    descending = st.checkbox(
        "Z to A", value=prefs.get("descending", False), key=f"desc_{playlist_id}"
    )
    ignore_prefixes = st.checkbox(
        'Ignore leading "The", "A", "An"',
        value=prefs.get("ignore_prefixes", False),
        key=f"prefixes_{playlist_id}",
        help='With this on, "The Wall" sorts under W instead of T. '
             "Track titles themselves are never modified.",
    )

    st.divider()
    apply_dark_mode_toggle()
    if st.button("Refresh data", width="stretch",
                 help=f"Playlists and tracks are cached for {CACHE_TTL} s; "
                      "this clears the cache and reloads from YouTube Music."):
        clear_caches()
        st.rerun()

    if account := account_name():
        st.caption(f"Account: {account}")


try:
    tracks = load_tracks(playlist_id)
except (FileNotFoundError, ValueError, AuthExpiredError) as exc:
    render_credentials_setup(str(exc))
    st.stop()

options = {
    "locale": locale,
    "ignore_prefixes": ignore_prefixes,
    "sort_by": sort_by,
    "descending": descending,
}
order_label = f"{sort_by}, {LOCALE_LABELS[locale]}" + (", Z to A" if descending else "")
target = sort_tracks(tracks, **options)
syncable = all(t["setVideoId"] for t in tracks)
moves = compute_moves(tracks, target) if syncable else []
moving_ids = {m["track"]["setVideoId"] for m in moves}

est_sync = len(moves) * (SLEEP_BETWEEN_MOVES + 0.4)
est_copy = math.ceil(len(tracks) / CHUNK_SIZE) * (SLEEP_BETWEEN_CHUNKS + 0.8)

thumbnail = playlist_thumbnail(selected)
if thumbnail:
    cover_col, title_col = st.columns([1, 5])
    with cover_col:
        st.image(thumbnail, width="stretch")
    with title_col:
        st.header(playlist_name)
else:
    st.header(playlist_name)

c1, c2, c3, c4 = st.columns(4)
c1.metric("Tracks", len(tracks))
c2.metric("Out of place", len(moving_ids) if syncable else "n/a")
c3.metric("Move operations", len(moves) if syncable else "n/a")
c4.metric("Est. sync time", fmt_duration(est_sync) if moves else "—")

if not syncable:
    st.warning(
        "This playlist cannot be sorted in place: its tracks carry no edit "
        "permission (setVideoId), which usually means it is not owned by "
        "this account. Creating a sorted copy still works."
    )
elif not moves:
    st.success(
        f"Already sorted by {order_label}."
    )

if moves:
    st.subheader(f"Planned moves — {len(moving_ids)} of {len(tracks)} tracks")
    st.caption(
        f"The other {len(tracks) - len(moving_ids)} tracks stay where they are. "
        'The complete list is under "Full order".'
    )
    current_pos = {t["setVideoId"]: i + 1 for i, t in enumerate(tracks)}
    moves_df = pd.DataFrame(
        [
            {
                "Track": m["track"]["title"],
                "Artists": m["track"]["artists"],
                "From position": current_pos[m["track"]["setVideoId"]],
                "To position": m["position"] + 1,
            }
            for m in moves
        ]
    )
    st.dataframe(moves_df, hide_index=True, width="stretch",
                 height=min(38 + 35 * len(moves_df), 350))

with st.expander("Full order — current vs. target"):
    st.caption(f"Sorted by {order_label}. Rows marked with • will move.")

    def preview_df(items):
        return pd.DataFrame(
            {
                "#": range(1, len(items) + 1),
                " ": ["•" if t["setVideoId"] in moving_ids else "" for t in items],
                "Title": [t["title"] for t in items],
                "Artists": [t["artists"] for t in items],
            }
        )

    left, right = st.columns(2)
    with left:
        st.caption("Current")
        st.dataframe(preview_df(tracks), hide_index=True, height=400)
    with right:
        st.caption("Target")
        st.dataframe(preview_df(target), hide_index=True, height=400)

st.divider()
col_sync, col_copy = st.columns(2)

with col_sync:
    sync_clicked = st.button(
        "Sync in place",
        type="primary",
        disabled=not syncable or not moves,
        width="stretch",
    )
    if syncable and moves:
        st.caption(
            f"{len(moves)} moves, about {fmt_duration(est_sync)}. "
            "The current order is saved first, so you can undo this."
        )
    elif syncable:
        st.caption("Nothing to sync — the playlist is already sorted.")
    else:
        st.caption("Unavailable for this playlist (see note above).")

with col_copy:
    resume_pending = load_resume_state(playlist_id) is not None
    copy_clicked = st.button(
        "Resume sorted copy" if resume_pending else "Create sorted copy",
        width="stretch",
    )
    if resume_pending:
        st.caption(
            "The last copy was interrupted. This finishes it with the options "
            "it was started with."
        )
    else:
        st.caption(
            f'Creates a new private playlist "{playlist_name} (Sorted)" with '
            f"all {len(tracks)} tracks (about {fmt_duration(est_copy)}). "
            "This playlist is not modified."
        )

backup = load_backup(playlist_id) if syncable else None
undo_moves = compute_moves(tracks, restore_order(tracks, backup["order"])) if backup else []
undo_clicked = False
if undo_moves:
    undo_clicked = st.button(f"Restore the order from {backup['saved_at']}")


def show_failure(exc: Exception, hint: str) -> None:
    if isinstance(exc, AuthExpiredError):
        render_credentials_setup(str(exc))
    else:
        st.error(f"{exc}\n\n{hint}")


if sync_clicked or undo_clicked:
    progress = st.progress(0.0)

    def report_move(i: int, total: int, title: str) -> None:
        progress.progress(i / total, text=f"Move {i} of {total}: {title}")

    try:
        if undo_clicked:
            wanted = restore_order(tracks, backup["order"])
            undo_sort(get_client(), playlist_id, undo_moves, report_move)
        else:
            wanted = target
            sort_in_place(get_client(), playlist_id, tracks, moves, report_move)
        mismatches = count_mismatches(get_client(), playlist_id, wanted)
    except Exception as exc:
        show_failure(exc, "Moves made so far are kept. Refresh the data and try again.")
    else:
        if sync_clicked:
            save_playlist_prefs(playlist_id, options)
        if mismatches:
            st.warning(f"{mismatches} tracks are still out of place. Refresh the data and try again.")
        else:
            st.success("Previous order restored." if undo_clicked else f"Sorted by {order_label}.")
    progress.empty()
    clear_caches()

if copy_clicked:
    progress = st.progress(0.0, text="Creating the playlist...")
    try:
        summary = bulk_sort_playlist(
            get_client(),
            playlist_id,
            **options,
            on_progress=lambda done, total: progress.progress(
                done / total, text=f"{done} of {total} tracks added"
            ),
        )
    except Exception as exc:
        show_failure(exc, "Progress is saved. Press the button again to continue.")
    else:
        save_playlist_prefs(playlist_id, options)
        message = f"[{summary['title']}]({summary['url']}) is ready with {summary['tracks']} tracks."
        if summary["skipped"]:
            message += f" {summary['skipped']} unavailable tracks were left out."
        st.success(message)
    progress.empty()
    clear_caches()
