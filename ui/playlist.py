import math
from contextlib import contextmanager

import pandas as pd
import streamlit as st
from ytmusicapi.exceptions import YTMusicError

from playlist_sorter import in_place, sorted_copy
from playlist_sorter.client import NotConnectedError
from playlist_sorter.collation import sort_tracks
from playlist_sorter.models import SortOptions, Track
from playlist_sorter.moves import Move, compute_moves
from playlist_sorter.preferences import save_options
from ui.data import forget_playlists, get_client, load_cover

REQUEST_SECONDS = 0.5  # rough duration of one request, for the estimates


def show_playlist(playlist: dict, tracks: list[Track], options: SortOptions) -> None:
    target = sort_tracks(tracks, options)
    can_reorder = all(track.entry_id for track in tracks)
    moves = compute_moves(tracks, target) if can_reorder else []

    show_header(playlist, tracks, moves)
    if not can_reorder:
        st.warning("You can only reorder your own playlists. Creating a sorted copy still works.")
    elif not moves:
        st.success("This playlist is already sorted.")
    else:
        show_moves(tracks, moves)
    show_full_order(tracks, target)

    st.divider()
    left, right = st.columns(2)
    with left:
        sort_clicked = show_sort_button(moves)
    with right:
        copy_clicked = show_copy_button(playlist, tracks)
    undo_clicked = can_reorder and show_undo_button(playlist, tracks)

    if sort_clicked:
        run_sort(playlist, tracks, target, moves, options)
    elif copy_clicked:
        run_copy(playlist, options)
    elif undo_clicked:
        run_undo(playlist, tracks)


def show_header(playlist: dict, tracks: list[Track], moves: list[Move]) -> None:
    thumbnails = playlist.get("thumbnails")
    cover = load_cover(thumbnails[-1]["url"]) if thumbnails else None
    if cover:
        st.image(cover, width=120)
    st.header(playlist["title"])

    count, out_of_place = st.columns(2)
    count.metric("Tracks", len(tracks))
    out_of_place.metric("Out of place", len({move.track.entry_id for move in moves}))


def show_moves(tracks: list[Track], moves: list[Move]) -> None:
    current_position = {track.entry_id: i for i, track in enumerate(tracks, start=1)}
    st.subheader("Planned moves")
    st.dataframe(
        pd.DataFrame(
            {
                "Title": move.track.title,
                "Artists": move.track.artists,
                "From": current_position[move.track.entry_id],
                "To": move.position + 1,
            }
            for move in moves
        ),
        hide_index=True,
        width="stretch",
        height=min(38 + 35 * len(moves), 350),
    )


def show_full_order(tracks: list[Track], target: list[Track]) -> None:
    with st.expander("Full order"):
        for column, heading, items in zip(st.columns(2), ("Now", "Sorted"), (tracks, target), strict=True):
            column.caption(heading)
            column.dataframe(
                pd.DataFrame({"Title": track.title, "Artists": track.artists} for track in items),
                height=400,
            )


def show_sort_button(moves: list[Move]) -> bool:
    clicked = st.button("Sort this playlist", type="primary", disabled=not moves, width="stretch")
    if moves:
        duration = format_duration(len(moves) * (in_place.PAUSE_BETWEEN_MOVES + REQUEST_SECONDS))
        st.caption(f"{len(moves)} moves, about {duration}. You can undo this.")
    return clicked


def show_copy_button(playlist: dict, tracks: list[Track]) -> bool:
    if sorted_copy.load_pending(playlist["playlistId"]):
        clicked = st.button("Finish the sorted copy", width="stretch")
        st.caption("The last copy was interrupted. It continues with the options it started with.")
        return clicked

    clicked = st.button("Create a sorted copy", width="stretch")
    chunks = math.ceil(len(tracks) / sorted_copy.CHUNK_SIZE)
    duration = format_duration(chunks * (sorted_copy.PAUSE_BETWEEN_CHUNKS + REQUEST_SECONDS))
    st.caption(f"A new private playlist, about {duration}. This one is not changed.")
    return clicked


def show_undo_button(playlist: dict, tracks: list[Track]) -> bool:
    backup = in_place.load_backup(playlist["playlistId"])
    if backup is None or in_place.previous_order(tracks, backup) == tracks:
        return False
    return st.button(f"Restore the order from {backup['saved_at']}")


def run_sort(
    playlist: dict, tracks: list[Track], target: list[Track], moves: list[Move], options: SortOptions
) -> None:
    playlist_id = playlist["playlistId"]
    progress = st.progress(0.0)
    with reported_errors("The moves made so far are kept. Refresh the data and try again."):
        in_place.sort_in_place(get_client(), playlist_id, tracks, moves, move_reporter(progress))
        save_options(playlist_id, options)
        show_result(playlist_id, target)
    progress.empty()


def run_undo(playlist: dict, tracks: list[Track]) -> None:
    playlist_id = playlist["playlistId"]
    target = in_place.previous_order(tracks, in_place.load_backup(playlist_id))
    progress = st.progress(0.0)
    with reported_errors("The moves made so far are kept. Refresh the data and try again."):
        in_place.undo_sort(get_client(), playlist_id, compute_moves(tracks, target), move_reporter(progress))
        show_result(playlist_id, target)
    progress.empty()


def run_copy(playlist: dict, options: SortOptions) -> None:
    playlist_id = playlist["playlistId"]
    progress = st.progress(0.0, text="Creating the playlist...")

    def report(added: int, total: int) -> None:
        progress.progress(added / total, text=f"{added} of {total} tracks added")

    with reported_errors("Progress is saved. Press the button again to continue."):
        copy = sorted_copy.create_sorted_copy(
            get_client(), playlist_id, playlist["title"], options, report
        )
        save_options(playlist_id, options)
        st.success(f"[{copy.title}]({copy.url}) is ready with {copy.added} tracks.")
        if copy.unavailable:
            st.info(f"{copy.unavailable} unavailable tracks were left out.")
    progress.empty()


def move_reporter(progress) -> in_place.OnMove:
    def report(number: int, total: int, title: str) -> None:
        progress.progress(number / total, text=f"Move {number} of {total}: {title}")

    return report


def show_result(playlist_id: str, target: list[Track]) -> None:
    misplaced = in_place.count_misplaced(get_client(), playlist_id, target)
    if misplaced:
        st.warning(f"{misplaced} tracks are still out of place. Refresh the data and try again.")
    else:
        st.success("Done. The playlist has the new order.")


@contextmanager
def reported_errors(hint: str):
    """Show failures on the page, and load fresh data next time in any case."""
    try:
        yield
    except NotConnectedError:
        raise
    except (OSError, RuntimeError, YTMusicError) as exc:
        st.error(f"{exc}\n\n{hint}")
    finally:
        forget_playlists()


def format_duration(seconds: float) -> str:
    return f"{seconds:.0f} s" if seconds < 60 else f"{seconds / 60:.0f} min"
