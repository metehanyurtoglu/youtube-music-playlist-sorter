"""Bulk sort mode: create a sorted *copy* of a playlist.

The original playlist is never modified. Tracks are added to the copy in
chunks with sleeps in between (rate-limit protection), and progress is
logged to sync_log_<playlistid>.json so an interrupted run can resume
without duplicating tracks.

Usage:
    python bulk_sort.py <playlist id or name> [--locale tr_TR|en_US]
                        [--ignore-prefixes] [--privacy PRIVATE|PUBLIC|UNLISTED]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Callable

from sorter import (
    AUTH_EXPIRED_MSG,
    AuthExpiredError,
    SUPPORTED_LOCALES,
    ensure_utf8_stdout,
    fetch_playlist,
    is_auth_error,
    open_ytmusic,
    simplify_tracks,
    sort_tracks,
    suggest_locale,
    turkish_casefold,
    verify_logged_in,
)

CHUNK_SIZE = 50
SLEEP_BETWEEN_CHUNKS = 1.5  # seconds

# on_progress(tracks_added_so_far, total_tracks_planned)
ProgressFn = Callable[[int, int], None]


def log_path(playlist_id: str) -> Path:
    return Path(f"sync_log_{playlist_id}.json")


def resolve_playlist_id(yt, playlist_arg: str) -> str:
    """Accept a playlist name (matched against the library, Turkish-aware
    case-insensitive) or a raw playlist id."""
    try:
        library = yt.get_library_playlists(limit=None)
    except Exception as exc:
        if is_auth_error(exc):
            raise AuthExpiredError(AUTH_EXPIRED_MSG) from exc
        raise

    wanted = turkish_casefold(playlist_arg)
    for pl in library:
        if turkish_casefold(pl.get("title", "")) == wanted:
            return pl["playlistId"]
    return playlist_arg  # assume it is already an id


def load_resume_state(playlist_id: str) -> dict | None:
    path = log_path(playlist_id)
    if not path.exists():
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_resume_state(playlist_id: str, state: dict) -> None:
    with open(log_path(playlist_id), "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)


def _add_in_chunks(yt, state: dict, playlist_id: str, on_progress: ProgressFn | None) -> None:
    """Add the remaining planned videoIds to the target playlist, updating
    the resume log after every successful chunk."""
    plan = state["planned_video_ids"]
    added = state["added_video_ids"]
    target = state["target_playlist_id"]
    remaining = plan[len(added):]

    for i in range(0, len(remaining), CHUNK_SIZE):
        chunk = remaining[i : i + CHUNK_SIZE]

        try:
            result = yt.add_playlist_items(target, videoIds=chunk, duplicates=True)
        except Exception as exc:
            if is_auth_error(exc):
                raise AuthExpiredError(AUTH_EXPIRED_MSG) from exc
            raise

        status = result.get("status", "") if isinstance(result, dict) else str(result)
        if "SUCCEEDED" not in status:
            raise RuntimeError(f"add_playlist_items failed (status: {status or 'unknown'})")

        added.extend(chunk)
        save_resume_state(playlist_id, state)
        if on_progress:
            on_progress(len(added), len(plan))

        if i + CHUNK_SIZE < len(remaining):
            time.sleep(SLEEP_BETWEEN_CHUNKS)


def bulk_sort_playlist(
    yt,
    playlist_id: str,
    locale: str | None = None,
    ignore_prefixes: bool = False,
    privacy: str = "PRIVATE",
    on_progress: ProgressFn | None = None,
) -> dict:
    """Create a sorted copy of the playlist (resuming an interrupted run if
    a sync log exists). Returns a summary dict:

    {target_playlist_id, target_title, locale, tracks_added, tracks_total,
     skipped_unavailable, resumed}
    """
    state = load_resume_state(playlist_id)
    resumed = state is not None
    skipped = 0

    if state is None:
        playlist = fetch_playlist(yt, playlist_id)
        name = playlist.get("title", playlist_id)
        locale = locale or suggest_locale(name)
        tracks = simplify_tracks(playlist)

        sorted_tracks = sort_tracks(tracks, locale, ignore_prefixes=ignore_prefixes)
        planned = [t["videoId"] for t in sorted_tracks if t["videoId"]]
        skipped = len(sorted_tracks) - len(planned)

        target_title = f"{name} (Sorted)"
        target_id = yt.create_playlist(
            title=target_title,
            description=f"Alphabetically sorted copy of '{name}' ({locale}).",
            privacy_status=privacy,
        )
        if not isinstance(target_id, str):
            raise RuntimeError(f"create_playlist failed: {target_id}")

        state = {
            "source_playlist_id": playlist_id,
            "target_playlist_id": target_id,
            "target_title": target_title,
            "locale": locale,
            "planned_video_ids": planned,
            "added_video_ids": [],
        }
        save_resume_state(playlist_id, state)

    added_before = len(state["added_video_ids"])
    _add_in_chunks(yt, state, playlist_id, on_progress)
    log_path(playlist_id).unlink(missing_ok=True)  # success: clean up

    return {
        "target_playlist_id": state["target_playlist_id"],
        "target_title": state["target_title"],
        "locale": state["locale"],
        "tracks_added": len(state["added_video_ids"]) - added_before,
        "tracks_total": len(state["added_video_ids"]),
        "skipped_unavailable": skipped,
        "resumed": resumed,
    }


def main() -> int:
    ensure_utf8_stdout()

    parser = argparse.ArgumentParser(description="Create a sorted copy of a playlist.")
    parser.add_argument("playlist", help="playlist id or library playlist name")
    parser.add_argument("--locale", choices=SUPPORTED_LOCALES,
                        help="collation locale (default: suggested from playlist name)")
    parser.add_argument("--ignore-prefixes", action="store_true",
                        help='ignore leading "The/A/An" when sorting')
    parser.add_argument("--privacy", choices=("PRIVATE", "PUBLIC", "UNLISTED"),
                        default="PRIVATE", help="privacy of the sorted copy")
    args = parser.parse_args()

    start = time.monotonic()

    try:
        yt = open_ytmusic()
        verify_logged_in(yt)
        playlist_id = resolve_playlist_id(yt, args.playlist)

        if load_resume_state(playlist_id) is not None:
            print("Resuming interrupted run...")

        def report(done: int, total: int) -> None:
            print(f"  {done}/{total} tracks added...")

        summary = bulk_sort_playlist(
            yt,
            playlist_id,
            locale=args.locale,
            ignore_prefixes=args.ignore_prefixes,
            privacy=args.privacy,
            on_progress=report,
        )

        elapsed = time.monotonic() - start
        print()
        print("Done.")
        print(f"  New playlist : {summary['target_title']}")
        print(f"  URL          : https://music.youtube.com/playlist?list={summary['target_playlist_id']}")
        print(f"  Tracks added : {summary['tracks_added']} this run "
              f"({summary['tracks_total']} total)")
        if summary["skipped_unavailable"]:
            print(f"  Skipped      : {summary['skipped_unavailable']} unavailable tracks")
        print(f"  Duration     : {elapsed:.1f}s")
        return 0

    except (FileNotFoundError, ValueError, AuthExpiredError) as exc:
        print(f"ERROR: {exc}")
        return 1
    except KeyboardInterrupt:
        print("\nInterrupted. Progress is saved - re-run the same command to resume.")
        return 130
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}")
        print("Progress (if any) is saved - re-run the same command to resume.")
        return 1


if __name__ == "__main__":
    sys.exit(main())
