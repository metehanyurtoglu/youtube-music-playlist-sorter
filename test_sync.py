import pytest

import bulk_sort
import sync
from sorter import sort_tracks
from sync import compute_moves


def as_tracks(titles):
    return [
        {"title": t, "artists": "", "videoId": f"v{i}", "setVideoId": f"s{i}"}
        for i, t in enumerate(titles)
    ]


def apply_moves(current, moves):
    """Simulate YouTube's move-before semantics on a plain list."""
    items = list(current)
    for move in moves:
        svid = move["track"]["setVideoId"]
        item = next(t for t in items if t["setVideoId"] == svid)
        items.remove(item)
        successor_index = next(
            i for i, t in enumerate(items) if t["setVideoId"] == move["successor"]
        )
        items.insert(successor_index, item)
    return items


def check(titles, locale="en_US"):
    """Apply the computed moves, check the result and return how many were needed."""
    current = as_tracks(titles)
    target = sort_tracks(current, locale)
    moves = compute_moves(current, target)
    result = apply_moves(current, moves)
    assert [t["title"] for t in result] == [t["title"] for t in target]
    return len(moves)


def test_already_sorted_needs_no_moves():
    assert check(["Alpha", "Beta", "Gamma"]) == 0


def test_appended_tracks_move_individually():
    base = ["Air", "Dust", "Fire", "Rain", "Snow", "Wind"]
    appended = ["Cloud", "Moon", "Sun"]
    assert check(base + appended) == 3


def test_single_appended_track():
    assert check(["Air", "Dust", "Fire", "Cloud"]) == 1


def test_appended_track_that_belongs_last():
    assert check(["Air", "Dust", "Zebra"]) == 0


def test_track_that_must_move_to_the_end():
    assert check(["Zebra", "Air", "Dust", "Fire"]) <= 2


def test_last_target_track_is_kept_as_anchor():
    assert check(["Air", "Dust", "Zebra", "Fire"]) == 1


def test_reversed_playlist():
    assert check(["Delta", "Cedar", "Birch", "Alder"]) == 3


def test_interleaved_shuffle():
    check(["Mango", "Apple", "Peach", "Banana", "Lemon", "Cherry"])


def test_large_nearly_sorted():
    base = [f"Song {i:04d}" for i in range(500)]
    appended = ["Song 0123b", "Song 0250b", "Song 0400b"]
    assert check(base + appended) == 3


class FakeYouTube:
    """Keeps one playlist in memory and can fail after a number of requests."""

    def __init__(self, titles, fail_after=None):
        self.items = as_tracks(titles)
        self.added = []
        self.fail_after = fail_after

    def _count_request(self):
        if self.fail_after is not None:
            if self.fail_after == 0:
                raise ConnectionError("offline")
            self.fail_after -= 1

    def get_playlist(self, playlist_id, limit=None):
        return {"title": "Mix", "tracks": [{**t, "artists": []} for t in self.items]}

    def edit_playlist(self, playlist_id, moveItem):
        self._count_request()
        set_video_id, successor = moveItem
        self.items = apply_moves(
            self.items, [{"track": {"setVideoId": set_video_id}, "successor": successor}]
        )
        return "STATUS_SUCCEEDED"

    def create_playlist(self, title, description, privacy_status):
        return "PLcopy"

    def add_playlist_items(self, playlist_id, videoIds, duplicates):
        self._count_request()
        self.added += videoIds
        return {"status": "STATUS_SUCCEEDED"}

    @property
    def titles(self):
        return [t["title"] for t in self.items]


@pytest.fixture(autouse=True)
def workdir(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sync, "SLEEP_BETWEEN_MOVES", 0)
    monkeypatch.setattr(bulk_sort, "SLEEP_BETWEEN_CHUNKS", 0)


def sort_playlist(yt):
    tracks = list(yt.items)
    sync.sort_in_place(yt, "PL1", tracks, compute_moves(tracks, sort_tracks(tracks, "en_US")))


def undo(yt):
    tracks = list(yt.items)
    target = sync.restore_order(tracks, sync.load_backup("PL1")["order"])
    sync.undo_sort(yt, "PL1", compute_moves(tracks, target))


def test_undo_restores_the_original_order():
    yt = FakeYouTube(["Moon", "Air", "Sun", "Dust"])
    sort_playlist(yt)
    assert yt.titles == ["Air", "Dust", "Moon", "Sun"]
    undo(yt)
    assert yt.titles == ["Moon", "Air", "Sun", "Dust"]
    assert sync.load_backup("PL1") is None


def test_undo_after_an_interrupted_sort():
    original = ["Delta", "Cedar", "Birch", "Alder"]
    yt = FakeYouTube(original, fail_after=1)
    with pytest.raises(ConnectionError):
        sort_playlist(yt)
    yt.fail_after = None
    sort_playlist(yt)
    undo(yt)
    assert yt.titles == original


def test_restore_ignores_removed_tracks_and_keeps_new_ones_last():
    air, dust, moon, sun = as_tracks(["Air", "Dust", "Moon", "Sun"])
    order = [moon["setVideoId"], sun["setVideoId"], air["setVideoId"]]
    assert sync.restore_order([air, dust, moon], order) == [moon, air, dust]


def test_interrupted_copy_continues_without_duplicates(monkeypatch):
    monkeypatch.setattr(bulk_sort, "CHUNK_SIZE", 2)
    yt = FakeYouTube(["E", "D", "C", "B", "A"], fail_after=1)
    with pytest.raises(ConnectionError):
        bulk_sort.bulk_sort_playlist(yt, "PL1")
    yt.fail_after = None
    summary = bulk_sort.bulk_sort_playlist(yt, "PL1", descending=True)
    assert yt.added == ["v4", "v3", "v2", "v1", "v0"]
    assert summary["tracks"] == 5
    assert bulk_sort.load_resume_state("PL1") is None
