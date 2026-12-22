"""Create a sorted copy of a playlist. The original is never changed."""

import json
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

from ytmusicapi import YTMusic

from .client import call_api, fetch_tracks
from .collation import sort_tracks
from .models import SortOptions

PENDING_DIR = Path("pending_copies")
CHUNK_SIZE = 50
PAUSE_BETWEEN_CHUNKS = 1.5  # seconds

OnProgress = Callable[[int, int], None]


@dataclass
class SortedCopy:
    playlist_id: str
    title: str
    video_ids: list[str]
    unavailable: int
    added: int = 0

    @property
    def url(self) -> str:
        return f"https://music.youtube.com/playlist?list={self.playlist_id}"


def create_sorted_copy(
    yt: YTMusic, playlist_id: str, name: str, options: SortOptions, on_progress: OnProgress
) -> SortedCopy:
    """Create the copy, or finish an interrupted one with the options it started with."""
    copy = load_pending(playlist_id) or start_copy(yt, playlist_id, name, options)

    while copy.added < len(copy.video_ids):
        add_next_chunk(yt, copy)
        save_pending(playlist_id, copy)
        on_progress(copy.added, len(copy.video_ids))
        time.sleep(PAUSE_BETWEEN_CHUNKS)

    pending_path(playlist_id).unlink(missing_ok=True)
    return copy


def start_copy(yt: YTMusic, playlist_id: str, name: str, options: SortOptions) -> SortedCopy:
    tracks = sort_tracks(fetch_tracks(yt, playlist_id), options)
    video_ids = [track.video_id for track in tracks if track.video_id]
    title = f"{name} (Sorted)"
    description = f"Copy of '{name}', sorted by {options.sort_by}."

    copy_id = call_api(lambda: yt.create_playlist(title, description), repeatable=False)
    if not isinstance(copy_id, str):
        raise RuntimeError(f"Could not create the playlist: {copy_id}")
    copy = SortedCopy(copy_id, title, video_ids, unavailable=len(tracks) - len(video_ids))
    save_pending(playlist_id, copy)
    return copy


def add_next_chunk(yt: YTMusic, copy: SortedCopy) -> None:
    chunk = copy.video_ids[copy.added : copy.added + CHUNK_SIZE]
    response = call_api(
        lambda: yt.add_playlist_items(copy.playlist_id, videoIds=chunk, duplicates=True),
        repeatable=False,
    )
    if "SUCCEEDED" not in str(response):
        raise RuntimeError(f"Could not add tracks: {response}")
    copy.added += len(chunk)


def pending_path(playlist_id: str) -> Path:
    return PENDING_DIR / f"{playlist_id}.json"


def load_pending(playlist_id: str) -> SortedCopy | None:
    path = pending_path(playlist_id)
    return SortedCopy(**json.loads(path.read_text(encoding="utf-8"))) if path.exists() else None


def save_pending(playlist_id: str, copy: SortedCopy) -> None:
    PENDING_DIR.mkdir(exist_ok=True)
    pending_path(playlist_id).write_text(json.dumps(asdict(copy)), encoding="utf-8")
