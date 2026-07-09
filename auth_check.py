"""Connection/auth test utility.

Connects to YouTube Music (oauth.json preferred, browser.json as fallback)
and lists your library playlists (name + track count) to the console.

Usage:
    python auth_check.py
"""

import sys

from sorter import (
    AUTH_EXPIRED_MSG,
    detect_auth_file,
    ensure_utf8_stdout,
    open_ytmusic,
    verify_logged_in,
)


def main() -> int:
    ensure_utf8_stdout()

    try:
        yt = open_ytmusic()
    except (FileNotFoundError, ValueError) as exc:
        print(f"ERROR: {exc}")
        return 1

    print(f"Using credentials from: {detect_auth_file()}")

    try:
        verify_logged_in(yt)  # stale credentials can silently look "anonymous"
        playlists = yt.get_library_playlists(limit=None)
    except Exception as exc:
        print(f"ERROR: could not talk to YouTube Music ({type(exc).__name__}: {exc})")
        print(AUTH_EXPIRED_MSG)
        return 1

    if not playlists:
        print("Connected, but no playlists were found in your library.")
        return 0

    print(f"Connected. Found {len(playlists)} playlists:\n")
    for pl in playlists:
        title = pl.get("title", "<untitled>")
        count = pl.get("count", "?")
        playlist_id = pl.get("playlistId", "?")
        print(f"  {title:<50} {count!s:>6} tracks   (id: {playlist_id})")

    return 0


if __name__ == "__main__":
    sys.exit(main())
