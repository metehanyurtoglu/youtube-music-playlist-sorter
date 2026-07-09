"""Sync mode: in-place incremental sort.

Computes a minimal set of move operations to bring a playlist into sorted
order (if only 8 new songs were appended, only ~8 moves happen), shows the
plan first, then executes it via edit_playlist move actions.

Usage:
    python sync.py <playlist id or name> [--locale tr_TR|en_US]
                   [--ignore-prefixes] [--yes]
"""

from __future__ import annotations

import argparse
import bisect
import sys
import time
from typing import Any, Callable

from sorter import (
    AuthExpiredError,
    AUTH_EXPIRED_MSG,
    SUPPORTED_LOCALES,
    ensure_utf8_stdout,
    fetch_playlist,
    is_auth_error,
    open_ytmusic,
    simplify_tracks,
    sort_tracks,
    suggest_locale,
    verify_logged_in,
)
from bulk_sort import resolve_playlist_id

SLEEP_BETWEEN_MOVES = 0.7  # seconds


def _longest_increasing_subsequence(seq: list[int]) -> list[int]:
    """Return indices (into seq) of a longest strictly increasing subsequence.

    Among equally long subsequences, prefer one that contains the largest
    value in seq: elements it contains never need to move, and if the
    track that belongs *last* is one of them we avoid the move-to-end
    workaround (the API can only move items *before* another item).
    """
    if not seq:
        return []

    tails: list[int] = []  # tails[k] = index in seq of smallest tail of LIS of length k+1
    prev: list[int] = [-1] * len(seq)
    dp: list[int] = [0] * len(seq)

    for i, value in enumerate(seq):
        k = bisect.bisect_left([seq[t] for t in tails], value)
        if k == len(tails):
            tails.append(i)
        else:
            tails[k] = i
        dp[i] = k + 1
        prev[i] = tails[k - 1] if k > 0 else -1

    max_len = len(tails)
    # Prefer ending at the element holding the maximum value if it achieves
    # a maximal-length subsequence.
    end = tails[-1]
    best_value_index = max(range(len(seq)), key=lambda i: seq[i])
    if dp[best_value_index] == max_len:
        end = best_value_index

    out = []
    while end != -1:
        out.append(end)
        end = prev[end]
    return out[::-1]


def compute_moves(
    current: list[dict[str, Any]], target: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Compute a minimal list of move operations turning `current` into `target`.

    Each move is {"track": <track dict>, "successor": <setVideoId or track to
    place it before>, "position": <final 0-based position>}. Tracks that are
    part of a longest already-in-order chain stay put; everything else is
    moved directly before its next fixed neighbour.
    """
    if len(current) != len(target):
        raise ValueError("current and target must contain the same tracks")

    target_index = {t["setVideoId"]: i for i, t in enumerate(target)}
    if len(target_index) != len(target):
        raise ValueError("tracks are missing setVideoId or contain duplicates")

    seq = [target_index[t["setVideoId"]] for t in current]
    anchor_positions = sorted(seq[i] for i in _longest_increasing_subsequence(seq))
    anchors = set(anchor_positions)

    moves = []
    tail: list[int] = []  # target positions after the last anchor
    for pos in range(len(target)):
        if pos in anchors:
            continue
        k = bisect.bisect_right(anchor_positions, pos)
        if k == len(anchor_positions):
            tail.append(pos)
            continue
        successor_pos = anchor_positions[k]
        moves.append(
            {
                "track": target[pos],
                "successor": target[successor_pos]["setVideoId"],
                "position": pos,
            }
        )

    if tail:
        # No anchor exists after these tracks, and the API can only move an
        # item *before* another. Place them before the last anchor, then move
        # that anchor up in front of them (one extra move total).
        last_anchor = target[anchor_positions[-1]]
        for pos in tail:
            moves.append(
                {
                    "track": target[pos],
                    "successor": last_anchor["setVideoId"],
                    "position": pos,
                }
            )
        moves.append(
            {
                "track": last_anchor,
                "successor": target[tail[0]]["setVideoId"],
                "position": anchor_positions[-1],
            }
        )

    return moves


def execute_moves(
    yt,
    playlist_id: str,
    moves: list[dict[str, Any]],
    on_progress: Callable[[int, int, str], None] | None = None,
) -> None:
    """Run the move operations against the playlist, in order."""
    for i, move in enumerate(moves, start=1):
        track = move["track"]
        if on_progress:
            on_progress(i, len(moves), track["title"])
        try:
            result = yt.edit_playlist(
                playlist_id, moveItem=(track["setVideoId"], move["successor"])
            )
        except Exception as exc:
            if is_auth_error(exc):
                raise AuthExpiredError(AUTH_EXPIRED_MSG) from exc
            raise
        if "SUCCEEDED" not in str(result):
            raise RuntimeError(
                f"Move failed for '{track['title']}' (response: {result!r}). "
                f"{i - 1}/{len(moves)} moves were applied - re-run sync to continue."
            )
        if i < len(moves):
            time.sleep(SLEEP_BETWEEN_MOVES)


def verify_sorted(yt, playlist_id: str, locale: str, ignore_prefixes: bool) -> tuple[bool, int]:
    """Refetch the playlist and check it matches the target order.

    Returns (ok, mismatch_count).
    """
    tracks = simplify_tracks(fetch_playlist(yt, playlist_id))
    target = sort_tracks(tracks, locale, ignore_prefixes=ignore_prefixes)
    current_ids = [t["setVideoId"] for t in tracks]
    target_ids = [t["setVideoId"] for t in target]
    mismatches = sum(1 for a, b in zip(current_ids, target_ids) if a != b)
    return mismatches == 0, mismatches


def main() -> int:
    ensure_utf8_stdout()

    parser = argparse.ArgumentParser(description="Sort a playlist in place with minimal moves.")
    parser.add_argument("playlist", help="playlist id or library playlist name")
    parser.add_argument("--locale", choices=SUPPORTED_LOCALES,
                        help="collation locale (default: suggested from playlist name)")
    parser.add_argument("--ignore-prefixes", action="store_true",
                        help='ignore leading "The/A/An" when sorting')
    parser.add_argument("--yes", action="store_true",
                        help="skip the confirmation prompt")
    args = parser.parse_args()

    try:
        yt = open_ytmusic()
        verify_logged_in(yt)
        playlist_id = resolve_playlist_id(yt, args.playlist)

        playlist = fetch_playlist(yt, playlist_id)
        name = playlist.get("title", playlist_id)
        locale = args.locale or suggest_locale(name)
        tracks = simplify_tracks(playlist)
        print(f"Playlist: {name} ({len(tracks)} tracks), locale: {locale}")

        missing = [t["title"] for t in tracks if not t["setVideoId"]]
        if missing:
            print(f"ERROR: {len(missing)} tracks have no setVideoId and cannot be moved "
                  "(is this your own playlist?).")
            return 1

        target = sort_tracks(tracks, locale, ignore_prefixes=args.ignore_prefixes)
        moves = compute_moves(tracks, target)

        if not moves:
            print("No changes needed.")
            return 0

        print(f"\n{len(moves)} moves:")
        for move in moves:
            print(f"  '{move['track']['title']}' -> position {move['position'] + 1}")

        if not args.yes:
            answer = input("\nApply these moves? [y/N] ").strip().lower()
            if answer not in ("y", "yes"):
                print("Aborted, nothing changed.")
                return 0

        def report(i: int, total: int, title: str) -> None:
            print(f"  move {i}/{total}: {title}")

        execute_moves(yt, playlist_id, moves, on_progress=report)

        print("\nVerifying...")
        ok, mismatches = verify_sorted(yt, playlist_id, locale, args.ignore_prefixes)
        if ok:
            print(f"Done. {len(moves)} moves applied, playlist is sorted.")
            return 0
        print(f"WARNING: {mismatches} tracks are still out of place after syncing. "
              "Re-run sync to fix the remainder.")
        return 1

    except (FileNotFoundError, ValueError, AuthExpiredError) as exc:
        print(f"ERROR: {exc}")
        return 1
    except KeyboardInterrupt:
        print("\nInterrupted. Re-run sync to continue - already-applied moves are kept.")
        return 130


if __name__ == "__main__":
    sys.exit(main())
