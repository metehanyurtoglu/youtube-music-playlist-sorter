import pytest
from fake_youtube import FakeYouTube, make_tracks

from playlist_sorter.client import fetch_tracks
from playlist_sorter.collation import sort_tracks
from playlist_sorter.in_place import count_misplaced, load_backup, previous_order, sort_in_place, undo_sort
from playlist_sorter.models import SortOptions
from playlist_sorter.moves import compute_moves


def ignore_progress(*args):
    pass


def sort(yt):
    tracks = fetch_tracks(yt, "PL1")
    target = sort_tracks(tracks, SortOptions())
    sort_in_place(yt, "PL1", tracks, compute_moves(tracks, target), ignore_progress)
    return target


def undo(yt):
    tracks = fetch_tracks(yt, "PL1")
    target = previous_order(tracks, load_backup("PL1"))
    undo_sort(yt, "PL1", compute_moves(tracks, target), ignore_progress)


def test_sort_and_undo():
    yt = FakeYouTube("Moon", "Air", "Sun", "Dust")

    target = sort(yt)
    assert yt.titles == ["Air", "Dust", "Moon", "Sun"]
    assert count_misplaced(yt, "PL1", target) == 0

    undo(yt)
    assert yt.titles == ["Moon", "Air", "Sun", "Dust"]
    assert load_backup("PL1") is None


def test_undo_after_an_interrupted_sort():
    yt = FakeYouTube("Delta", "Cedar", "Birch", "Alder", changes_until_offline=1)
    with pytest.raises(ConnectionError):
        sort(yt)

    yt.changes_until_offline = None
    sort(yt)
    undo(yt)
    assert yt.titles == ["Delta", "Cedar", "Birch", "Alder"]


def test_previous_order_when_tracks_were_added_and_removed():
    air, dust, moon, sun = make_tracks("Air", "Dust", "Moon", "Sun")
    backup = {"order": [moon.entry_id, sun.entry_id, air.entry_id]}
    assert previous_order([air, dust, moon], backup) == [moon, air, dust]
