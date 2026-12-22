"""Access to YouTube Music through the unofficial ytmusicapi."""

import json
import os
import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import ytmusicapi
from ytmusicapi import YTMusic
from ytmusicapi.exceptions import YTMusicServerError

from .collation import turkish_casefold
from .models import Track

AUTH_FILE = Path("browser.json")

# DevTools also copies the URL, x-browser-* and similar lines. Sending those back
# makes YouTube treat the request as anonymous, so everything else is dropped.
REQUIRED_HEADERS = {
    "accept", "accept-language", "authorization", "content-type", "cookie",
    "origin", "referer", "user-agent", "x-goog-authuser", "x-goog-visitor-id",
    "x-origin", "x-youtube-bootstrap-logged-in", "x-youtube-client-name",
    "x-youtube-client-version",
}


class NotConnectedError(RuntimeError):
    """There is no saved session, or YouTube no longer accepts it."""


def save_session(headers: dict[str, str]) -> None:
    kept = {name: value for name, value in headers.items() if name.lower() in REQUIRED_HEADERS}
    AUTH_FILE.write_text(json.dumps(kept, indent=4), encoding="utf-8")
    os.chmod(AUTH_FILE, 0o600)


def parse_copied_headers(text: str) -> dict[str, str]:
    """Read request headers copied from the developer tools of a browser."""
    return json.loads(ytmusicapi.setup(headers_raw=text))


def connect() -> YTMusic:
    if not AUTH_FILE.exists():
        raise NotConnectedError("No account is connected yet.")
    yt = YTMusic(str(AUTH_FILE))
    try:
        # Stale cookies often return an empty library instead of an error. This call fails on them.
        yt.get_account_info()
    except Exception as exc:
        raise NotConnectedError("The session has expired. Connect your account again.") from exc
    return yt


def call_api(
    request: Callable[[], Any], repeatable: bool = True, attempts: int = 4, delay: float = 2.0
) -> Any:
    """Run a request, waiting longer after each failure when YouTube is throttling or down.

    Pass repeatable=False for requests that add something. After a server error
    they may have gone through anyway, so they are only retried when throttled.
    """
    for attempt in range(1, attempts + 1):
        try:
            return request()
        except YTMusicServerError as exc:
            status = _http_status(exc)
            if status in (401, 403):
                raise NotConnectedError("The session has expired. Connect your account again.") from exc
            can_retry = status == 429 or (repeatable and status >= 500)
            if not can_retry or attempt == attempts:
                raise
            time.sleep(delay * 2 ** (attempt - 1))


def _http_status(exc: YTMusicServerError) -> int:
    """ytmusicapi only gives the status code as part of the message."""
    match = re.search(r"HTTP (\d{3})", str(exc))
    return int(match[1]) if match else 0


def fetch_library(yt: YTMusic) -> list[dict[str, Any]]:
    playlists = call_api(lambda: yt.get_library_playlists(limit=None))
    # Auto-generated entries such as "Liked music" cannot be reordered.
    return [p for p in playlists if p.get("playlistId", "").startswith(("PL", "VL"))]


def fetch_tracks(yt: YTMusic, playlist_id: str) -> list[Track]:
    playlist = call_api(lambda: yt.get_playlist(playlist_id, limit=None))
    return [Track.from_api(item) for item in playlist.get("tracks", [])]


def find_playlist(yt: YTMusic, id_or_name: str) -> tuple[str, str]:
    """Return the id and name of a playlist in the library."""
    wanted = turkish_casefold(id_or_name)
    for playlist in fetch_library(yt):
        if playlist["playlistId"] == id_or_name or turkish_casefold(playlist["title"]) == wanted:
            return playlist["playlistId"], playlist["title"]
    raise ValueError(f"There is no playlist called {id_or_name!r} in your library.")
