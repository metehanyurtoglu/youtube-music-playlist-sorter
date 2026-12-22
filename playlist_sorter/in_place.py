"""Reorder a playlist itself, with undo."""

import json
import time
from collections.abc import Callable
from pathlib import Path

from ytmusicapi import YTMusic

from .client import call_api, fetch_tracks
from .models import Track
from .moves import Move

BACKUP_DIR = Path("backups")
PAUSE_BETWEEN_MOVES = 0.7  # seconds

OnMove = Callable[[int, int, str], None]


def sort_in_place(
    yt: YTMusic, playlist_id: str, tracks: list[Track], moves: list[Move], on_move: OnMove
) -> None:
    """Save the current order for undo, then apply the moves."""
    backup = load_backup(playlist_id)
    # After an interrupted run the playlist is half sorted, so keep the original order.
    if backup is None or backup["finished"]:
        backup = {
            "saved_at": time.strftime("%Y-%m-%d %H:%M"),
            "order": [track.entry_id for track in tracks],
        }

    save_backup(playlist_id, {**backup, "finished": False})
    apply_moves(yt, playlist_id, moves, on_move)
    save_backup(playlist_id, {**backup, "finished": True})


def undo_sort(yt: YTMusic, playlist_id: str, moves: list[Move], on_move: OnMove) -> None:
    apply_moves(yt, playlist_id, moves, on_move)
    backup_path(playlist_id).unlink(missing_ok=True)


def apply_moves(yt: YTMusic, playlist_id: str, moves: list[Move], on_move: OnMove) -> None:
    for number, move in enumerate(moves, start=1):
        on_move(number, len(moves), move.track.title)
        entry_ids = (move.track.entry_id, move.before.entry_id)
        response = call_api(lambda ids=entry_ids: yt.edit_playlist(playlist_id, moveItem=ids))
        if "SUCCEEDED" not in str(response):
            raise RuntimeError(f"Could not move {move.track.title!r}: {response}")
        time.sleep(PAUSE_BETWEEN_MOVES)


def previous_order(tracks: list[Track], backup: dict) -> list[Track]:
    """Arrange the tracks as in the backup. Tracks added since then stay at the end."""
    rank = {entry_id: i for i, entry_id in enumerate(backup["order"])}
    return sorted(tracks, key=lambda track: rank.get(track.entry_id, len(rank)))


def count_misplaced(yt: YTMusic, playlist_id: str, target: list[Track]) -> int:
    """Fetch the playlist again and count the positions that differ from `target`."""
    tracks = fetch_tracks(yt, playlist_id)
    differing = sum(a.entry_id != b.entry_id for a, b in zip(tracks, target, strict=False))
    return differing + abs(len(tracks) - len(target))


def backup_path(playlist_id: str) -> Path:
    return BACKUP_DIR / f"{playlist_id}.json"


def load_backup(playlist_id: str) -> dict | None:
    path = backup_path(playlist_id)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def save_backup(playlist_id: str, backup: dict) -> None:
    BACKUP_DIR.mkdir(exist_ok=True)
    backup_path(playlist_id).write_text(json.dumps(backup), encoding="utf-8")
