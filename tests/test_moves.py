import random

import pytest
from fake_youtube import make_tracks

from playlist_sorter.moves import compute_moves


def moves_needed(order: list[str]) -> int:
    """Apply the computed moves, check the result and return how many there were."""
    tracks = make_tracks(*order)
    target = sorted(tracks, key=lambda track: track.title)
    moves = compute_moves(tracks, target)

    for move in moves:
        tracks.remove(move.track)
        tracks.insert(tracks.index(move.before), move.track)
    assert tracks == target
    return len(moves)


@pytest.mark.parametrize(
    ("order", "expected"),
    [
        ([], 0),
        (["Air", "Dust", "Fire"], 0),
        (["Air", "Dust", "Fire", "Cloud"], 1),
        (["Air", "Dust", "Zebra", "Fire"], 1),
        (["Delta", "Cedar", "Birch", "Alder"], 3),
        (["Zebra", "Air", "Dust", "Fire"], 2),  # one extra, because nothing can be placed last directly
    ],
)
def test_number_of_moves(order, expected):
    assert moves_needed(order) == expected


def test_adding_to_a_long_sorted_playlist():
    songs = [f"Song {i:04}" for i in range(500)]
    assert moves_needed(songs + ["Song 0123b", "Song 0250b", "Song 0400b"]) == 3


def test_random_orders():
    rng = random.Random(1)
    for size in range(2, 40):
        songs = [f"Song {i:02}" for i in range(size)]
        rng.shuffle(songs)
        assert moves_needed(songs) <= size


def test_different_playlists_are_rejected():
    with pytest.raises(ValueError):
        compute_moves(make_tracks("Air", "Dust"), make_tracks("Air"))
