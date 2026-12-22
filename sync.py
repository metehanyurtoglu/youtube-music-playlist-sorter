"""Sort a playlist in place, moving only the tracks that are out of order.

    python sync.py "My Playlist" --by artist
    python sync.py "My Playlist" --undo
"""

from __future__ import annotations

import argparse
import bisect
import json
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ytmusicapi.exceptions import YTMusicError

from bulk_sort import resolve_playlist_id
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
    verify_logged_in,
)

SLEEP_BETWEEN_MOVES = 0.7  # seconds
BACKUP_DIR = Path("backups")


def _longest_increasing_subsequence(seq: list[int]) -> list[int]:
    """Return the indices of a longest increasing subsequence.

    When several are equally long, prefer one ending in the largest value: the
    API cannot move a track to the very end, so keeping the last one saves a move.
    """
    if not seq:
        return []

    tails: list[int] = []
    tail_values: list[int] = []
    previous = [-1] * len(seq)
    lengths = [0] * len(seq)

    for i, value in enumerate(seq):
        k = bisect.bisect_left(tail_values, value)
        if k == len(tails):
            tails.append(i)
            tail_values.append(value)
        else:
            tails[k] = i
            tail_values[k] = value
        lengths[i] = k + 1
        previous[i] = tails[k - 1] if k > 0 else -1

    largest = seq.index(max(seq))
    end = largest if lengths[largest] == len(tails) else tails[-1]

    indices = []
    while end != -1:
        indices.append(end)
        end = previous[end]
    return indices[::-1]


def compute_moves(
    current: list[dict[str, Any]], target: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Return the moves that turn `current` into `target`, in the order to apply them.

    Each move places `track` directly before the entry with the setVideoId in
    `successor`; `position` is its final zero-based position.
    """
    if len(current) != len(target):
        raise ValueError("current and target must contain the same tracks")

    target_index = {t["setVideoId"]: i for i, t in enumerate(target)}
    if len(target_index) != len(target):
        raise ValueError("tracks are missing setVideoId or contain duplicates")

    seq = [target_index[t["setVideoId"]] for t in current]
    fixed = [seq[i] for i in _longest_increasing_subsequence(seq)]
    fixed_set = set(fixed)

    def move(position: int, successor: int) -> dict[str, Any]:
        return {
            "track": target[position],
            "successor": target[successor]["setVideoId"],
            "position": position,
        }

    moves = []
    trailing = []
    for position in range(len(target)):
        if position in fixed_set:
            continue
        k = bisect.bisect_right(fixed, position)
        if k == len(fixed):
            trailing.append(position)
        else:
            moves.append(move(position, fixed[k]))

    if trailing:
        # Nothing fixed comes after these, so put them before the last fixed
        # track and then move that track back in front of them.
        moves += [move(position, fixed[-1]) for position in trailing]
        moves.append(move(fixed[-1], trailing[0]))

    return moves


def backup_path(playlist_id: str) -> Path:
    return BACKUP_DIR / f"{playlist_id}.json"


def load_backup(playlist_id: str) -> dict[str, Any] | None:
    path = backup_path(playlist_id)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _write_backup(playlist_id: str, backup: dict[str, Any]) -> None:
    BACKUP_DIR.mkdir(exist_ok=True)
    backup_path(playlist_id).write_text(json.dumps(backup), encoding="utf-8")


def restore_order(tracks: list[dict[str, Any]], order: list[str]) -> list[dict[str, Any]]:
    """Arrange tracks in a saved order. Tracks added since then stay at the end."""
    rank = {set_video_id: i for i, set_video_id in enumerate(order)}
    return sorted(tracks, key=lambda t: rank.get(t["setVideoId"], len(rank)))


def execute_moves(
    yt,
    playlist_id: str,
    moves: list[dict[str, Any]],
    on_progress: Callable[[int, int, str], None] | None = None,
) -> None:
    for i, move in enumerate(moves, start=1):
        track = move["track"]
        if on_progress:
            on_progress(i, len(moves), track["title"])
        item = (track["setVideoId"], move["successor"])
        result = call_api(lambda item=item: yt.edit_playlist(playlist_id, moveItem=item))
        if "SUCCEEDED" not in str(result):
            raise RuntimeError(
                f"Could not move '{track['title']}' ({result!r}). "
                f"{i - 1} of {len(moves)} moves were applied."
            )
        if i < len(moves):
            time.sleep(SLEEP_BETWEEN_MOVES)


def sort_in_place(
    yt,
    playlist_id: str,
    tracks: list[dict[str, Any]],
    moves: list[dict[str, Any]],
    on_progress: Callable[[int, int, str], None] | None = None,
) -> None:
    """Save the current order for undo, then apply the moves."""
    backup = load_backup(playlist_id)
    # After an interrupted run the playlist is half sorted; keep the original order.
    if backup is None or backup["finished"]:
        backup = {
            "saved_at": time.strftime("%Y-%m-%d %H:%M"),
            "order": [t["setVideoId"] for t in tracks],
            "finished": False,
        }
        _write_backup(playlist_id, backup)
    execute_moves(yt, playlist_id, moves, on_progress)
    _write_backup(playlist_id, {**backup, "finished": True})


def undo_sort(
    yt,
    playlist_id: str,
    moves: list[dict[str, Any]],
    on_progress: Callable[[int, int, str], None] | None = None,
) -> None:
    """Apply the moves back to the saved order. The backup is used up afterwards."""
    execute_moves(yt, playlist_id, moves, on_progress)
    backup_path(playlist_id).unlink(missing_ok=True)


def count_mismatches(yt, playlist_id: str, target: list[dict[str, Any]]) -> int:
    """Fetch the playlist again and count the positions that differ from `target`."""
    tracks = simplify_tracks(fetch_playlist(yt, playlist_id))
    differing = sum(a["setVideoId"] != b["setVideoId"] for a, b in zip(tracks, target, strict=False))
    return differing + abs(len(tracks) - len(target))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Sort a playlist in place with minimal moves.")
    parser.add_argument("playlist", help="playlist id or name in your library")
    parser.add_argument("--by", choices=SORT_FIELDS, default="title", help="field to sort by")
    parser.add_argument("--desc", action="store_true", help="sort from Z to A")
    parser.add_argument("--locale", choices=SUPPORTED_LOCALES,
                        help="sorting rules (default: guessed from the playlist name)")
    parser.add_argument("--ignore-prefixes", action="store_true",
                        help='ignore a leading "The", "A" or "An"')
    parser.add_argument("--undo", action="store_true",
                        help="restore the order from before the last sort")
    parser.add_argument("--yes", action="store_true", help="do not ask for confirmation")
    return parser.parse_args()


def run(args: argparse.Namespace) -> int:
    yt = open_ytmusic()
    verify_logged_in(yt)
    playlist_id = resolve_playlist_id(yt, args.playlist)
    playlist = fetch_playlist(yt, playlist_id)
    name = playlist.get("title", playlist_id)
    tracks = simplify_tracks(playlist)
    print(f"{name}: {len(tracks)} tracks")

    if not all(t["setVideoId"] for t in tracks):
        print("ERROR: some tracks cannot be moved. Is this your own playlist?")
        return 1

    if args.undo:
        backup = load_backup(playlist_id)
        if backup is None:
            print("ERROR: no saved order for this playlist.")
            return 1
        print(f"Restoring the order from {backup['saved_at']}")
        target = restore_order(tracks, backup["order"])
    else:
        locale = args.locale or suggest_locale(name)
        print(f"Sorting by {args.by}, {locale}")
        target = sort_tracks(tracks, locale, args.ignore_prefixes, args.by, args.desc)

    moves = compute_moves(tracks, target)
    if not moves:
        print("Nothing to move.")
        return 0

    for move in moves:
        print(f"  {move['track']['title']} -> {move['position'] + 1}")
    if not args.yes and input(f"\nApply {len(moves)} moves? [y/N] ").strip().lower() not in ("y", "yes"):
        print("Nothing changed.")
        return 0

    def report(i: int, total: int, title: str) -> None:
        print(f"  {i}/{total} {title}")

    if args.undo:
        undo_sort(yt, playlist_id, moves, report)
    else:
        sort_in_place(yt, playlist_id, tracks, moves, report)

    mismatches = count_mismatches(yt, playlist_id, target)
    if mismatches:
        print(f"WARNING: {mismatches} tracks are still out of place. Run the command again.")
        return 1
    print("Done." if args.undo else "Done. Use --undo to go back to the previous order.")
    return 0


def main() -> int:
    ensure_utf8_stdout()
    try:
        return run(parse_args())
    except (OSError, ValueError, RuntimeError, YTMusicError) as exc:
        print(f"ERROR: {exc}")
        return 1
    except KeyboardInterrupt:
        print("\nStopped. Moves made so far are kept; --undo restores the old order.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
