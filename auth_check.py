"""Check the saved session and list the playlists in the library."""

import sys

from ytmusicapi.exceptions import YTMusicError

from sorter import call_api, ensure_utf8_stdout, open_ytmusic, verify_logged_in


def main() -> int:
    ensure_utf8_stdout()
    try:
        yt = open_ytmusic()
        verify_logged_in(yt)
        playlists = call_api(lambda: yt.get_library_playlists(limit=None))
    except (OSError, ValueError, RuntimeError, YTMusicError) as exc:
        print(f"ERROR: {exc}")
        return 1

    print(f"Connected. {len(playlists)} playlists:")
    for playlist in playlists:
        title, count = playlist.get("title", "?"), str(playlist.get("count", "?"))
        print(f"  {title:<50} {count:>6}  {playlist['playlistId']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
