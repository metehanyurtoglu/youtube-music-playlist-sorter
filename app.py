"""Streamlit UI for youtube-music-playlist-sorter.

Run with: streamlit run app.py
"""

from __future__ import annotations

import math
import time

import pandas as pd
import streamlit as st

from bulk_sort import (
    CHUNK_SIZE,
    SLEEP_BETWEEN_CHUNKS,
    bulk_sort_playlist,
    load_resume_state,
)
import requests
import ytmusicapi

from sorter import (
    AUTH_EXPIRED_MSG,
    AUTH_FILE,
    AuthExpiredError,
    detect_auth_file,
    get_playlist_prefs,
    is_auth_error,
    open_ytmusic,
    sanitize_browser_headers,
    save_playlist_prefs,
    simplify_tracks,
    sort_tracks,
    suggest_locale,
    verify_logged_in,
)
from sync import SLEEP_BETWEEN_MOVES, compute_moves, execute_moves, verify_sorted

LOCALE_LABELS = {"tr_TR": "Türkçe (tr_TR)", "en_US": "English (en_US)"}
CACHE_TTL = 120  # seconds

st.set_page_config(page_title="Playlist Sorter", page_icon=None, layout="centered")


# ---------------------------------------------------------------- data access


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
    playlists = yt.get_library_playlists(limit=None)
    # Only real, editable playlists (skip auto-generated entries).
    return [p for p in playlists if str(p.get("playlistId", "")).startswith(("PL", "VL"))]


@st.cache_data(ttl=CACHE_TTL, show_spinner="Loading tracks...")
def load_tracks(playlist_id: str):
    yt = get_client()
    try:
        return simplify_tracks(yt.get_playlist(playlist_id, limit=None))
    except Exception as exc:
        if is_auth_error(exc):
            raise AuthExpiredError(AUTH_EXPIRED_MSG) from exc
        raise


def clear_caches() -> None:
    load_library.clear()
    load_tracks.clear()


def fmt_duration(seconds: float) -> str:
    if seconds < 60:
        return f"{seconds:.0f} s"
    return f"{seconds / 60:.1f} min"


@st.cache_data(ttl=3600, show_spinner=False)
def fetch_thumbnail(url: str) -> bytes | None:
    """Download a cover image server-side; browsers sometimes refuse to
    hotlink googleusercontent images from other origins."""
    try:
        response = requests.get(url, timeout=10)
        response.raise_for_status()
        return response.content
    except Exception:
        return None


def playlist_thumbnail(playlist: dict) -> bytes | None:
    """Image bytes of the largest available thumbnail, if any."""
    thumbnails = playlist.get("thumbnails") or []
    if not thumbnails:
        return None
    url = thumbnails[-1].get("url")
    return fetch_thumbnail(url) if url else None


def apply_dark_mode_toggle() -> None:
    """Sidebar dark-mode switch. Streamlit has no public runtime-theme API,
    so this sets the theme base config and reruns, which re-sends the theme
    to the browser."""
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
    """First-run wizard: create browser.json by pasting request headers."""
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


# ---------------------------------------------------------------- auth gate

try:
    library = load_library()
except FileNotFoundError:
    render_credentials_setup()
    st.stop()
except (ValueError, AuthExpiredError) as exc:
    render_credentials_setup(str(exc))
    st.stop()

# ---------------------------------------------------------------- sidebar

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

    # Saved per-playlist preferences win over the name-based suggestion.
    prefs = get_playlist_prefs(playlist_id)
    suggested = suggest_locale(playlist_name)
    default_locale = prefs.get("locale", suggested)

    locale = st.radio(
        "Sort language",
        options=list(LOCALE_LABELS),
        format_func=LOCALE_LABELS.get,
        index=list(LOCALE_LABELS).index(default_locale),
        key=f"locale_{playlist_id}",
    )
    if "locale" in prefs:
        st.caption("Restored from this playlist's saved preferences.")
    else:
        st.caption(
            f"Suggested from the playlist name: {LOCALE_LABELS[suggested]}."
            + (" You overrode the suggestion." if locale != suggested else "")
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

    signed_in = account_name()
    auth_file = detect_auth_file()
    st.caption(
        (f"Account: {signed_in} · " if signed_in else "") + f"credentials: {auth_file}"
    )


# ---------------------------------------------------------------- analysis

try:
    tracks = load_tracks(playlist_id)
except (FileNotFoundError, ValueError, AuthExpiredError) as exc:
    render_credentials_setup(str(exc))
    st.stop()

target = sort_tracks(tracks, locale, ignore_prefixes=ignore_prefixes)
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
        f"Already sorted — all {len(tracks)} tracks match the "
        f"{LOCALE_LABELS[locale]} order. Nothing to do."
    )

# ---------------------------------------------------------------- plan details

if moves:
    st.subheader(f"Planned moves — {len(moving_ids)} of {len(tracks)} tracks")
    st.caption(
        f"Only the tracks that need to move are listed here; the other "
        f"{len(tracks) - len(moving_ids)} stay exactly where they are. "
        f"Syncing applies {len(moves)} move operations, one API call each, "
        f"with a {SLEEP_BETWEEN_MOVES:.1f} s pause between calls. The complete "
        'before/after list is under "Full order" below.'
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
    st.caption(
        "Left: the playlist as it is now. Right: the order after sorting "
        f"({LOCALE_LABELS[locale]}"
        + (', leading "The/A/An" ignored' if ignore_prefixes else "")
        + "). Rows marked with • will move."
    )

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

# ---------------------------------------------------------------- actions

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
            f"Applies the {len(moves)} moves above to this playlist "
            f"(≈ {fmt_duration(est_sync)}). The playlist keeps its URL, "
            "followers and history. The order is re-checked afterwards."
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
            "A previous copy run was interrupted. Resuming continues from the "
            "last successfully added track — nothing is duplicated."
        )
    else:
        st.caption(
            f'Creates a new private playlist "{playlist_name} (Sorted)" with '
            f"all {len(tracks)} tracks in sorted order (≈ {fmt_duration(est_copy)}). "
            "This playlist is not modified."
        )

result = st.container()

if sync_clicked:
    with result:
        progress = st.progress(0.0, text="Preparing moves...")
        start = time.monotonic()
        try:
            execute_moves(
                get_client(),
                playlist_id,
                moves,
                on_progress=lambda i, total, title: progress.progress(
                    i / total, text=f"Move {i} of {total}: {title}"
                ),
            )
            progress.progress(1.0, text="Re-fetching playlist to verify the order...")
            ok, mismatches = verify_sorted(get_client(), playlist_id, locale, ignore_prefixes)
        except AuthExpiredError as exc:
            progress.empty()
            render_credentials_setup(str(exc))
        except Exception as exc:
            progress.empty()
            st.error(
                f"Sync stopped: {exc}\n\nMoves applied so far are kept. "
                "Refresh and sync again to finish the rest."
            )
            clear_caches()
        else:
            progress.empty()
            save_playlist_prefs(playlist_id, locale, ignore_prefixes)
            elapsed = time.monotonic() - start
            if ok:
                st.success(
                    f"Sync complete. {len(moves)} moves applied in "
                    f"{fmt_duration(elapsed)}. Verification: the playlist now "
                    f"matches the {LOCALE_LABELS[locale]} order exactly "
                    "(0 mismatches)."
                )
            else:
                st.warning(
                    f"Sync finished in {fmt_duration(elapsed)}, but verification "
                    f"found {mismatches} tracks still out of place — the playlist "
                    "may have been edited elsewhere meanwhile. Refresh and sync "
                    "again to correct the remainder."
                )
            clear_caches()

if copy_clicked:
    with result:
        progress = st.progress(0.0, text="Creating the target playlist...")
        start = time.monotonic()
        try:
            summary = bulk_sort_playlist(
                get_client(),
                playlist_id,
                locale=locale,
                ignore_prefixes=ignore_prefixes,
                on_progress=lambda done, total: progress.progress(
                    done / total,
                    text=f"Adding tracks in chunks of {CHUNK_SIZE}: {done} of {total} added",
                ),
            )
        except AuthExpiredError as exc:
            progress.empty()
            render_credentials_setup(str(exc))
        except Exception as exc:
            progress.empty()
            st.error(
                f"Copy failed: {exc}\n\nProgress is saved. Press the button "
                "again to resume from the last successfully added track."
            )
        else:
            progress.empty()
            save_playlist_prefs(playlist_id, locale, ignore_prefixes)
            elapsed = time.monotonic() - start
            url = f"https://music.youtube.com/playlist?list={summary['target_playlist_id']}"
            details = [
                f"**{summary['target_title']}** created as a private playlist.",
                f"{summary['tracks_total']} tracks added in {fmt_duration(elapsed)} "
                f"({summary['tracks_added']} in this run).",
            ]
            if summary["skipped_unavailable"]:
                details.append(
                    f"{summary['skipped_unavailable']} tracks were skipped because "
                    "they are unavailable (deleted or region-blocked videos)."
                )
            details.append(f"[Open in YouTube Music]({url})")
            st.success("\n\n".join(details))
            clear_caches()
