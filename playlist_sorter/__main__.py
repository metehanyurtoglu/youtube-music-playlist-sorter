"""Command line interface. Run `python -m playlist_sorter --help` for the options."""

import argparse
import sys

from ytmusicapi import YTMusic
from ytmusicapi.exceptions import YTMusicError

from .client import connect, fetch_library, fetch_tracks, find_playlist
from .collation import SUPPORTED_LOCALES, sort_tracks, suggest_locale
from .in_place import count_misplaced, load_backup, previous_order, sort_in_place, undo_sort
from .models import SORT_FIELDS, SortOptions, Track
from .moves import Move, compute_moves
from .sorted_copy import create_sorted_copy


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    args = parse_args()
    try:
        args.command(connect(), args)
    except (OSError, ValueError, RuntimeError, YTMusicError) as exc:
        print(f"ERROR: {exc}")
        return 1
    except KeyboardInterrupt:
        print("\nStopped. Run the same command again to continue.")
        return 130
    return 0


def parse_args() -> argparse.Namespace:
    sorting = argparse.ArgumentParser(add_help=False)
    sorting.add_argument("--by", choices=SORT_FIELDS, default="title")
    sorting.add_argument("--desc", action="store_true", help="sort from Z to A")
    sorting.add_argument("--locale", choices=SUPPORTED_LOCALES, help="default: guessed from the name")
    sorting.add_argument("--ignore-prefixes", action="store_true", help='ignore "The", "A" and "An"')

    confirming = argparse.ArgumentParser(add_help=False)
    confirming.add_argument("--yes", action="store_true", help="do not ask for confirmation")

    parser = argparse.ArgumentParser(prog="python -m playlist_sorter")
    commands = parser.add_subparsers(required=True, metavar="command")

    listing = commands.add_parser("list", help="list the playlists in your library")
    listing.set_defaults(command=list_playlists)

    sort = commands.add_parser("sort", parents=[sorting, confirming], help="sort a playlist in place")
    sort.set_defaults(command=sort_playlist)

    undo = commands.add_parser("undo", parents=[confirming], help="restore the order before the last sort")
    undo.set_defaults(command=undo_playlist)

    copy = commands.add_parser("copy", parents=[sorting], help="create a sorted copy")
    copy.set_defaults(command=copy_playlist)

    for command in (sort, undo, copy):
        command.add_argument("playlist", help="playlist name or id")
    return parser.parse_args()


def list_playlists(yt: YTMusic, args: argparse.Namespace) -> None:
    for playlist in fetch_library(yt):
        print(f"{playlist['title']:<50} {playlist['playlistId']}")


def sort_playlist(yt: YTMusic, args: argparse.Namespace) -> None:
    playlist_id, name = find_playlist(yt, args.playlist)
    tracks = fetch_tracks(yt, playlist_id)
    target = sort_tracks(tracks, options_from(args, name))
    moves = compute_moves(tracks, target)

    if confirm(moves, args.yes):
        sort_in_place(yt, playlist_id, tracks, moves, print_move)
        report_result(yt, playlist_id, target)


def undo_playlist(yt: YTMusic, args: argparse.Namespace) -> None:
    playlist_id, _ = find_playlist(yt, args.playlist)
    backup = load_backup(playlist_id)
    if backup is None:
        raise ValueError("There is no saved order for this playlist.")

    tracks = fetch_tracks(yt, playlist_id)
    target = previous_order(tracks, backup)
    moves = compute_moves(tracks, target)

    if confirm(moves, args.yes):
        undo_sort(yt, playlist_id, moves, print_move)
        report_result(yt, playlist_id, target)


def copy_playlist(yt: YTMusic, args: argparse.Namespace) -> None:
    playlist_id, name = find_playlist(yt, args.playlist)
    copy = create_sorted_copy(
        yt, playlist_id, name, options_from(args, name),
        on_progress=lambda added, total: print(f"  {added}/{total} tracks added"),
    )
    print(f"{copy.title}: {copy.url}")
    if copy.unavailable:
        print(f"{copy.unavailable} unavailable tracks were left out.")


def options_from(args: argparse.Namespace, playlist_name: str) -> SortOptions:
    locale = args.locale or suggest_locale(playlist_name)
    return SortOptions(locale, args.by, args.desc, args.ignore_prefixes)


def confirm(moves: list[Move], skip_question: bool) -> bool:
    if not moves:
        print("Nothing to move.")
        return False
    for move in moves:
        print(f"  {move.track.title} -> {move.position + 1}")
    return skip_question or input(f"\nApply {len(moves)} moves? [y/N] ").strip().lower() == "y"


def print_move(number: int, total: int, title: str) -> None:
    print(f"  {number}/{total} {title}")


def report_result(yt: YTMusic, playlist_id: str, target: list[Track]) -> None:
    misplaced = count_misplaced(yt, playlist_id, target)
    if misplaced:
        raise RuntimeError(f"{misplaced} tracks are still out of place. Run the command again.")
    print("Done.")


if __name__ == "__main__":
    sys.exit(main())
