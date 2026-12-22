"""Create a sorted copy of a playlist without touching the original.

    python bulk_sort.py "My Playlist" --by album
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ytmusicapi.exceptions import YTMusicError

from sorter import (
    SORT_FIELDS,
    SUPPORTED_LOCALES,
    call_api,
    ensure_utf8_stdout,
    fetch_playlist,
    open_ytmusic,
    simplify_tracks,
    sort_tracks,
    suggest_locale,
    turkish_casefold,
    verify_logged_in,
)

CHUNK_SIZE = 50
SLEEP_BETWEEN_CHUNKS = 1.5  # seconds

ProgressFn = Callable[[int, int], None]


def log_path(playlist_id: str) -> Path:
    return Path(f"sync_log_{playlist_id}.json")


def resolve_playlist_id(yt, playlist: str) -> str:
    """Accept a playlist id or the name of a playlist in the library."""
    library = call_api(lambda: yt.get_library_playlists(limit=None))
    wanted = turkish_casefold(playlist)
    for entry in library:
        if turkish_casefold(entry.get("title", "")) == wanted:
            return entry["playlistId"]
    return playlist


def load_resume_state(playlist_id: str) -> dict | None:
    path = log_path(playlist_id)
    if not path.exists():
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_resume_state(playlist_id: str, state: dict) -> None:
    with open(log_path(playlist_id), "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)


def _add_in_chunks(
    yt, state: dict[str, Any], playlist_id: str, on_progress: ProgressFn | None
) -> None:
    planned = state["planned_video_ids"]

    while state["added"] < len(planned):
        chunk = planned[state["added"] : state["added"] + CHUNK_SIZE]
        result = call_api(
            lambda chunk=chunk: yt.add_playlist_items(
                state["target_playlist_id"], videoIds=chunk, duplicates=True
            ),
            repeatable=False,
        )
        status = result.get("status", "") if isinstance(result, dict) else str(result)
        if "SUCCEEDED" not in status:
            raise RuntimeError(f"Could not add tracks (status: {status or 'unknown'})")

        state["added"] += len(chunk)
        save_resume_state(playlist_id, state)
        if on_progress:
            on_progress(state["added"], len(planned))
        if state["added"] < len(planned):
            time.sleep(SLEEP_BETWEEN_CHUNKS)


def bulk_sort_playlist(
    yt,
    playlist_id: str,
    locale: str | None = None,
    ignore_prefixes: bool = False,
    sort_by: str = "title",
    descending: bool = False,
    privacy: str = "PRIVATE",
    on_progress: ProgressFn | None = None,
) -> dict[str, Any]:
    """Create the copy, or finish an interrupted one with the options it started with."""
    state = load_resume_state(playlist_id)

    if state is None:
        playlist = fetch_playlist(yt, playlist_id)
        name = playlist.get("title", playlist_id)
        locale = locale or suggest_locale(name)
        tracks = sort_tracks(simplify_tracks(playlist), locale, ignore_prefixes, sort_by, descending)
        planned = [t["videoId"] for t in tracks if t["videoId"]]

        title = f"{name} (Sorted)"
        target_id = call_api(
            lambda: yt.create_playlist(
                title=title,
                description=f"Copy of '{name}', sorted by {sort_by}.",
                privacy_status=privacy,
            ),
            repeatable=False,
        )
        if not isinstance(target_id, str):
            raise RuntimeError(f"Could not create the playlist: {target_id}")

        state = {
            "target_playlist_id": target_id,
            "target_title": title,
            "planned_video_ids": planned,
            "added": 0,
            "skipped": len(tracks) - len(planned),
        }
        save_resume_state(playlist_id, state)

    _add_in_chunks(yt, state, playlist_id, on_progress)
    log_path(playlist_id).unlink(missing_ok=True)

    return {
        "url": f"https://music.youtube.com/playlist?list={state['target_playlist_id']}",
        "title": state["target_title"],
        "tracks": state["added"],
        "skipped": state["skipped"],
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Create a sorted copy of a playlist.")
    parser.add_argument("playlist", help="playlist id or name in your library")
    parser.add_argument("--by", choices=SORT_FIELDS, default="title", help="field to sort by")
    parser.add_argument("--desc", action="store_true", help="sort from Z to A")
    parser.add_argument("--locale", choices=SUPPORTED_LOCALES,
                        help="sorting rules (default: guessed from the playlist name)")
    parser.add_argument("--ignore-prefixes", action="store_true",
                        help='ignore a leading "The", "A" or "An"')
    parser.add_argument("--privacy", choices=("PRIVATE", "PUBLIC", "UNLISTED"), default="PRIVATE")
    return parser.parse_args()


def run(args: argparse.Namespace) -> int:
    yt = open_ytmusic()
    verify_logged_in(yt)
    playlist_id = resolve_playlist_id(yt, args.playlist)
    if load_resume_state(playlist_id) is not None:
        print("Finishing the interrupted copy with its original options.")

    summary = bulk_sort_playlist(
        yt,
        playlist_id,
        locale=args.locale,
        ignore_prefixes=args.ignore_prefixes,
        sort_by=args.by,
        descending=args.desc,
        privacy=args.privacy,
        on_progress=lambda done, total: print(f"  {done}/{total} tracks added"),
    )
    print(f"{summary['title']}: {summary['tracks']} tracks")
    if summary["skipped"]:
        print(f"{summary['skipped']} unavailable tracks were left out.")
    print(summary["url"])
    return 0


def main() -> int:
    ensure_utf8_stdout()
    try:
        return run(parse_args())
    except (OSError, ValueError, RuntimeError, YTMusicError) as exc:
        print(f"ERROR: {exc}")
        return 1
    except KeyboardInterrupt:
        print("\nStopped. Run the same command again to continue.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
