"""Playlist access and locale-aware sorting shared by the UI and the CLI tools."""

from __future__ import annotations

import json
import os
import re
import sys
import time
import unicodedata
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ytmusicapi import YTMusic
from ytmusicapi.exceptions import YTMusicServerError

try:
    import icu
except ImportError:
    icu = None

AUTH_FILE = "browser.json"
CONFIG_FILE = "config.json"

AUTH_EXPIRED_MSG = "Session expired. Copy fresh request headers in the app (streamlit run app.py)."
AUTH_MISSING_MSG = f"{AUTH_FILE} not found. Run `streamlit run app.py` once to connect your account."

SUPPORTED_LOCALES = ("tr_TR", "en_US")
SORT_FIELDS = ("title", "artist", "album")

IGNORED_PREFIXES = ("the ", "a ", "an ")

TURKISH_HINTS = ("yerli", "türkçe", "turkish")

# DevTools also copies the URL, x-browser-* and similar lines. Sending those back
# makes YouTube treat the request as anonymous, so everything else is dropped.
BROWSER_HEADER_KEEP = {
    "accept", "accept-language", "authorization", "content-type", "cookie",
    "origin", "referer", "user-agent", "x-goog-authuser", "x-goog-visitor-id",
    "x-origin", "x-youtube-bootstrap-logged-in", "x-youtube-client-name",
    "x-youtube-client-version",
}


class AuthExpiredError(RuntimeError):
    """YouTube Music no longer accepts the saved session."""


def ensure_utf8_stdout() -> None:
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure:
        reconfigure(encoding="utf-8")


def http_status(exc: Exception) -> int | None:
    """ytmusicapi only exposes the status code inside the error message."""
    match = re.search(r"HTTP (\d{3})", str(exc)) if isinstance(exc, YTMusicServerError) else None
    return int(match[1]) if match else None


def call_api(
    request: Callable[[], Any], repeatable: bool = True, attempts: int = 4, delay: float = 2.0
) -> Any:
    """Run a request, backing off when YouTube throttles or fails temporarily.

    Pass repeatable=False for requests that add something. After a server error
    they may have gone through anyway, so they are only retried when throttled.
    """
    for attempt in range(1, attempts + 1):
        try:
            return request()
        except YTMusicServerError as exc:
            status = http_status(exc)
            if status in (401, 403):
                raise AuthExpiredError(AUTH_EXPIRED_MSG) from exc
            retryable = status is not None and (status == 429 or (repeatable and status >= 500))
            if not retryable or attempt == attempts:
                raise
            time.sleep(delay * 2 ** (attempt - 1))


def sanitize_browser_headers(auth_file: str) -> None:
    path = Path(auth_file)
    with open(path, encoding="utf-8") as f:
        headers = json.load(f)
    cleaned = {k: v for k, v in headers.items() if k.lower() in BROWSER_HEADER_KEEP}
    if cleaned.keys() != headers.keys():
        with open(path, "w", encoding="utf-8") as f:
            json.dump(cleaned, f, ensure_ascii=True, indent=4, sort_keys=True)
    os.chmod(path, 0o600)


def open_ytmusic(auth_file: str = AUTH_FILE) -> YTMusic:
    if not Path(auth_file).exists():
        raise FileNotFoundError(AUTH_MISSING_MSG)
    sanitize_browser_headers(auth_file)
    return YTMusic(auth_file)


def verify_logged_in(yt: YTMusic) -> None:
    """Stale cookies often give an empty library instead of an error; this call fails on them."""
    try:
        yt.get_account_info()
    except Exception as exc:
        raise AuthExpiredError(AUTH_EXPIRED_MSG) from exc


def fetch_playlist(yt: YTMusic, playlist_id: str) -> dict[str, Any]:
    return call_api(lambda: yt.get_playlist(playlist_id, limit=None))


def simplify_tracks(playlist: dict[str, Any]) -> list[dict[str, Any]]:
    """Keep only the fields used for sorting and moving. setVideoId identifies the playlist entry."""
    tracks = []
    for item in playlist.get("tracks", []):
        tracks.append(
            {
                "title": item.get("title") or "",
                "artists": ", ".join(
                    artist["name"]
                    for artist in (item.get("artists") or [])
                    if artist.get("name")
                ),
                "album": (item.get("album") or {}).get("name") or "",
                "videoId": item.get("videoId"),
                "setVideoId": item.get("setVideoId"),
            }
        )
    return tracks


# q, w and x sit at their Latin positions, as in ICU's Turkish collation.
_TURKISH_ALPHABET = "abcçdefgğhıijklmnoöpqrsştuüvwxyz"
_TURKISH_RANK = {ch: i for i, ch in enumerate(_TURKISH_ALPHABET)}


def _turkish_key(text: str) -> Any:
    return tuple(
        (1, _TURKISH_RANK[ch]) if ch in _TURKISH_RANK else (0, ord(ch))
        for ch in turkish_casefold(text)
    )


def _english_key(text: str) -> Any:
    folded = text.casefold().replace("ı", "i")
    base = "".join(ch for ch in unicodedata.normalize("NFKD", folded) if not unicodedata.combining(ch))
    return (base, folded)


def make_collator(locale: str) -> Callable[[str], Any]:
    """Return a sort-key function: ICU when PyICU is installed, an approximation otherwise."""
    if locale not in SUPPORTED_LOCALES:
        raise ValueError(f"Unsupported locale {locale!r}, expected one of {SUPPORTED_LOCALES}")
    if icu is not None:
        return icu.Collator.createInstance(icu.Locale(locale)).getSortKey
    return _turkish_key if locale == "tr_TR" else _english_key


def strip_prefix(title: str) -> str:
    lowered = title.lower()
    for prefix in IGNORED_PREFIXES:
        if lowered.startswith(prefix) and len(title) > len(prefix):
            return title[len(prefix):]
    return title


def sort_tracks(
    tracks: list[dict[str, Any]],
    locale: str,
    ignore_prefixes: bool = False,
    sort_by: str = "title",
    descending: bool = False,
) -> list[dict[str, Any]]:
    """Return a sorted copy. Equal entries fall back to artist, album and title order."""
    collate = make_collator(locale)

    def key(text: str) -> Any:
        return collate(strip_prefix(text) if ignore_prefixes else text)

    def track_key(track: dict[str, Any]) -> Any:
        title, artist, album = key(track["title"]), key(track["artists"]), key(track.get("album", ""))
        if sort_by == "artist":
            return (artist, album, title)
        if sort_by == "album":
            return (not track.get("album"), album, artist, title)  # videos have no album
        return (title, artist, album)

    if sort_by not in SORT_FIELDS:
        raise ValueError(f"Unsupported sort field {sort_by!r}, expected one of {SORT_FIELDS}")
    return sorted(tracks, key=track_key, reverse=descending)


def turkish_casefold(text: str) -> str:
    return text.replace("İ", "i").replace("I", "ı").casefold()


def load_config(config_file: str = CONFIG_FILE) -> dict[str, Any]:
    if not Path(config_file).exists():
        return {}
    with open(config_file, encoding="utf-8") as f:
        return json.load(f)


def get_playlist_prefs(playlist_id: str, config_file: str = CONFIG_FILE) -> dict[str, Any]:
    return load_config(config_file).get("playlist_preferences", {}).get(playlist_id, {})


def save_playlist_prefs(
    playlist_id: str, prefs: dict[str, Any], config_file: str = CONFIG_FILE
) -> None:
    config = load_config(config_file)
    config.setdefault("playlist_preferences", {})[playlist_id] = prefs
    with open(config_file, "w", encoding="utf-8") as f:
        json.dump(config, f, indent=2)


def suggest_locale(playlist_name: str) -> str:
    folded = turkish_casefold(playlist_name)
    if any(hint in folded for hint in TURKISH_HINTS):
        return "tr_TR"
    # Whole word only, so "Metro TV" stays English.
    if "tr" in re.split(r"[\W_]+", folded):
        return "tr_TR"
    return "en_US"

