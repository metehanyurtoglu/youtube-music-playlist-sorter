"""Tests for the minimal-move computation in sync.py.

Run with: pytest test_sync.py
"""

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
    """compute_moves must transform current into target; returns move count."""
    current = as_tracks(titles)
    target = sort_tracks(current, locale)
    moves = compute_moves(current, target)
    result = apply_moves(current, moves)
    assert [t["title"] for t in result] == [t["title"] for t in target]
    return len(moves)


def test_already_sorted_needs_no_moves():
    assert check(["Alpha", "Beta", "Gamma"]) == 0


def test_appended_tracks_move_individually():
    # A sorted playlist with 3 songs appended at the end: exactly 3 moves.
    base = ["Air", "Dust", "Fire", "Rain", "Snow", "Wind"]
    appended = ["Cloud", "Moon", "Sun"]
    assert check(base + appended) == 3


def test_single_appended_track():
    assert check(["Air", "Dust", "Fire", "Cloud"]) == 1


def test_appended_track_that_belongs_last():
    # "Zebra" appended and already belongs at the end: nothing to do.
    assert check(["Air", "Dust", "Zebra"]) == 0


def test_track_that_must_move_to_the_end():
    # "Zebra" sits first but belongs last. The API cannot move an item to the
    # end directly, so this costs one extra move - correctness over count.
    assert check(["Zebra", "Air", "Dust", "Fire"]) <= 2


def test_last_target_track_is_kept_as_anchor():
    # ["Air", "Dust", "Zebra", "Fire"]: keeping Zebra fixed allows a single
    # move (Fire before Zebra) instead of the move-to-end workaround.
    assert check(["Air", "Dust", "Zebra", "Fire"]) == 1


def test_reversed_playlist():
    assert check(["Delta", "Cedar", "Birch", "Alder"]) == 3


def test_interleaved_shuffle():
    check(["Mango", "Apple", "Peach", "Banana", "Lemon", "Cherry"])


def test_large_nearly_sorted():
    base = [f"Song {i:04d}" for i in range(500)]
    appended = ["Song 0123b", "Song 0250b", "Song 0400b"]
    assert check(base + appended) == 3
