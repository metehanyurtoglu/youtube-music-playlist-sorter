"""Work out the fewest moves that put a playlist in the wanted order."""

from bisect import bisect_left, bisect_right
from dataclasses import dataclass

from .models import Track


@dataclass(frozen=True)
class Move:
    track: Track
    before: Track  # the API can only place an entry before another one
    position: int  # final zero-based position


def compute_moves(current: list[Track], target: list[Track]) -> list[Move]:
    """Return the moves that turn `current` into `target`, in the order to apply them.

    The longest run of tracks that are already in the right relative order stays
    where it is. Every other track moves once, directly to its final place.
    """
    target_position = {track.entry_id: i for i, track in enumerate(target)}
    if len(target_position) != len(target) or len(current) != len(target):
        raise ValueError("Both lists must contain the same tracks, each with its own entry id.")

    staying = longest_increasing_run([target_position[track.entry_id] for track in current])
    moves = []
    after_last = []

    for position, track in enumerate(target):
        next_staying = bisect_right(staying, position)
        if next_staying > 0 and staying[next_staying - 1] == position:
            continue
        if next_staying == len(staying):
            after_last.append(position)
        else:
            moves.append(Move(track, target[staying[next_staying]], position))

    if after_last:
        # Nothing that stays comes after these, so there is nothing to place them before.
        # Put them before the last staying track, then move that one back in front of them.
        last = staying[-1]
        moves += [Move(target[position], target[last], position) for position in after_last]
        moves.append(Move(target[last], target[after_last[0]], last))

    return moves


def longest_increasing_run(numbers: list[int]) -> list[int]:
    """Return a longest increasing subsequence of distinct numbers.

    If one of them ends in the largest number, that one is returned, because
    keeping the last track in place saves a move.
    """
    if not numbers:
        return []

    smallest_end: list[int] = []  # smallest_end[n] ends a run of length n + 1
    length: dict[int, int] = {}
    previous: dict[int, int | None] = {}

    for number in numbers:
        n = bisect_left(smallest_end, number)
        smallest_end[n:n + 1] = [number]
        length[number] = n + 1
        previous[number] = smallest_end[n - 1] if n > 0 else None

    largest = max(numbers)
    number = largest if length[largest] == len(smallest_end) else smallest_end[-1]

    run = []
    while number is not None:
        run.append(number)
        number = previous[number]
    return run[::-1]
