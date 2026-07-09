"""Playlist fetching and locale-aware collation.

All string comparison goes through make_collator(), backed by PyICU when
available and by a built-in approximation otherwise.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any, Callable

from ytmusicapi import YTMusic
from ytmusicapi.auth.oauth import OAuthCredentials

try:
    import icu
except ImportError:
    icu = None

AUTH_FILE = "browser.json"
OAUTH_FILE = "oauth.json"
CONFIG_FILE = "config.json"

AUTH_EXPIRED_MSG = (
    "Session expired - re-run authentication setup: `ytmusicapi oauth` "
    "(oauth.json) or `ytmusicapi browser` (browser.json)."
)

AUTH_MISSING_MSG = (
    "No credentials found. Set up authentication first:\n"
    "  oauth (recommended, auto-refreshing): `ytmusicapi oauth`, plus your\n"
    "    client id/secret in config.json - see README\n"
    "  browser headers: `ytmusicapi browser`"
)

SUPPORTED_LOCALES = ("tr_TR", "en_US")

# English articles skipped when computing sort keys with ignore_prefixes.
IGNORED_PREFIXES = ("the ", "a ", "an ")

# Playlist-name hints that suggest Turkish collation. "tr" is handled
# separately because it must match as a whole word ("Metro TV" must not).
TURKISH_HINTS = ("yerli", "türkçe", "turkish")

# Manually copying headers from Chrome DevTools drags in non-header junk
# (the request URL, "music.youtube.com", x-browser-*, content-encoding...)
# that makes YouTube treat requests as anonymous. Only these are headers
# ytmusicapi actually needs.
BROWSER_HEADER_KEEP = {
    "accept", "accept-language", "authorization", "content-type", "cookie",
    "origin", "referer", "user-agent", "x-goog-authuser", "x-goog-visitor-id",
    "x-origin", "x-youtube-bootstrap-logged-in", "x-youtube-client-name",
    "x-youtube-client-version",
}


class AuthExpiredError(RuntimeError):
    """YouTube Music rejected our session headers (browser.json stale)."""


def ensure_utf8_stdout() -> None:
    """Turkish titles need UTF-8 on the Windows console."""
    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure:
        reconfigure(encoding="utf-8")


def is_auth_error(exc: Exception) -> bool:
    """Heuristic: does this exception look like an expired/invalid session?"""
    text = str(exc).lower()
    return any(marker in text for marker in ("401", "403", "unauthorized", "forbidden"))


def detect_auth_file() -> str | None:
    """Return the credentials file to use: oauth.json wins over browser.json."""
    for candidate in (OAUTH_FILE, AUTH_FILE):
        if Path(candidate).exists():
            return candidate
    return None


def load_oauth_credentials(config_file: str = CONFIG_FILE) -> OAuthCredentials:
    """Read the Google API client id/secret needed to refresh oauth tokens."""
    if not Path(config_file).exists():
        raise FileNotFoundError(
            f"{config_file} not found - oauth needs your Google API client id/secret. "
            "See README ('OAuth setup')."
        )
    with open(config_file, encoding="utf-8") as f:
        config = json.load(f)
    client_id = config.get("oauth_client_id", "")
    client_secret = config.get("oauth_client_secret", "")
    if not client_id or not client_secret or "PASTE" in client_id:
        raise ValueError(
            f"Fill in oauth_client_id and oauth_client_secret in {config_file} "
            "(see README, 'OAuth setup')."
        )
    return OAuthCredentials(client_id=client_id, client_secret=client_secret)


def sanitize_browser_headers(auth_file: str) -> None:
    """Drop non-header junk from browser.json (in place, only if needed)."""
    path = Path(auth_file)
    with open(path, encoding="utf-8") as f:
        headers = json.load(f)
    cleaned = {k: v for k, v in headers.items() if k.lower() in BROWSER_HEADER_KEEP}
    if cleaned.keys() != headers.keys():
        with open(path, "w", encoding="utf-8") as f:
            json.dump(cleaned, f, ensure_ascii=True, indent=4, sort_keys=True)


def open_ytmusic(auth_file: str | None = None) -> YTMusic:
    """Create a YTMusic client from oauth.json (preferred) or browser.json."""
    auth_file = auth_file or detect_auth_file()
    if auth_file is None:
        raise FileNotFoundError(AUTH_MISSING_MSG)
    if Path(auth_file).name == OAUTH_FILE:
        return YTMusic(auth_file, oauth_credentials=load_oauth_credentials())
    sanitize_browser_headers(auth_file)
    return YTMusic(auth_file)


def verify_logged_in(yt: YTMusic) -> None:
    """Fail fast if the session is not actually authenticated.

    Stale browser.json cookies do not always produce an HTTP error: YouTube
    may silently treat requests as anonymous (empty library, logged_in=0).
    get_account_info() only works when authenticated, so use it as a probe.
    """
    try:
        yt.get_account_info()
    except Exception as exc:
        raise AuthExpiredError(AUTH_EXPIRED_MSG) from exc


def fetch_playlist(yt: YTMusic, playlist_id: str) -> dict[str, Any]:
    """Fetch the full playlist dict (title, trackCount, tracks, ...) with
    auth-expiry translated into a clear error."""
    try:
        return yt.get_playlist(playlist_id, limit=None)
    except Exception as exc:
        if is_auth_error(exc):
            raise AuthExpiredError(AUTH_EXPIRED_MSG) from exc
        raise


def simplify_tracks(playlist: dict[str, Any]) -> list[dict[str, Any]]:
    """Reduce a full playlist dict to the track fields this tool needs:
    title, artists (display string), videoId, and setVideoId (required
    for move operations in sync mode)."""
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
                "videoId": item.get("videoId"),
                "setVideoId": item.get("setVideoId"),
            }
        )
    return tracks


def get_playlist_tracks(yt: YTMusic, playlist_id: str) -> list[dict[str, Any]]:
    """Fetch all tracks of a playlist as simplified track dicts."""
    return simplify_tracks(fetch_playlist(yt, playlist_id))


# Turkish alphabet order for the fallback collator (q, w, x slotted in
# at their Latin positions, matching ICU's tr_TR tailoring).
_TURKISH_ALPHABET = "abcçdefgğhıijklmnoöpqrsştuüvwxyz"
_TURKISH_RANK = {ch: i for i, ch in enumerate(_TURKISH_ALPHABET)}


def _fallback_key(locale: str) -> Callable[[str], Any]:
    """Pure-Python sort key used when PyICU is not installed.

    Good enough for song titles: Turkish letters sort in Turkish alphabet
    order with correct ı/i handling; other characters sort by code point
    ahead of letters (like ICU, digits and punctuation come first).
    """
    if locale == "tr_TR":
        def key(text: str) -> Any:
            return tuple(
                (1, _TURKISH_RANK[ch]) if ch in _TURKISH_RANK else (0, ord(ch))
                for ch in turkish_casefold(text)
            )
        return key
    return lambda text: text.casefold()


def make_collator(locale: str) -> Callable[[str], Any]:
    """Return a sort-key function for the given locale ("tr_TR" or "en_US").

    Every sort in the project obtains its key function here, so the
    collation backend can be swapped in one place.
    """
    if locale not in SUPPORTED_LOCALES:
        raise ValueError(f"Unsupported locale {locale!r}, expected one of {SUPPORTED_LOCALES}")
    if icu is not None:
        return icu.Collator.createInstance(icu.Locale(locale)).getSortKey
    return _fallback_key(locale)


def strip_prefix(title: str) -> str:
    """Drop a leading English article ("The ", "A ", "An ") for sorting."""
    lowered = title.lower()
    for prefix in IGNORED_PREFIXES:
        if lowered.startswith(prefix) and len(title) > len(prefix):
            return title[len(prefix):]
    return title


def sort_tracks(
    tracks: list[dict[str, Any]], locale: str, ignore_prefixes: bool = False
) -> list[dict[str, Any]]:
    """Return a sorted copy of the track list (titles are never altered).

    Sorts by title, with artists as a tie-breaker so identically named
    songs end up grouped by artist.
    """
    key = make_collator(locale)

    def track_key(track: dict[str, Any]) -> Any:
        title = track["title"]
        if ignore_prefixes:
            title = strip_prefix(title)
        return (key(title), key(track.get("artists") or ""))

    return sorted(tracks, key=track_key)


def turkish_casefold(text: str) -> str:
    """Casefold with Turkish dotted/dotless I handled correctly."""
    return text.replace("İ", "i").replace("I", "ı").casefold()


def load_config(config_file: str = CONFIG_FILE) -> dict[str, Any]:
    if not Path(config_file).exists():
        return {}
    with open(config_file, encoding="utf-8") as f:
        return json.load(f)


def get_playlist_prefs(playlist_id: str, config_file: str = CONFIG_FILE) -> dict[str, Any]:
    """Saved per-playlist preferences ({} when none were stored yet)."""
    return load_config(config_file).get("playlist_preferences", {}).get(playlist_id, {})


def save_playlist_prefs(
    playlist_id: str,
    locale: str,
    ignore_prefixes: bool,
    config_file: str = CONFIG_FILE,
) -> None:
    """Remember the locale/options last used for a playlist in config.json."""
    config = load_config(config_file)
    config.setdefault("playlist_preferences", {})[playlist_id] = {
        "locale": locale,
        "ignore_prefixes": ignore_prefixes,
    }
    with open(config_file, "w", encoding="utf-8") as f:
        json.dump(config, f, indent=2)


def suggest_locale(playlist_name: str) -> str:
    """Suggest "tr_TR" for Turkish-looking playlist names, else "en_US".

    Only a default suggestion; the UI lets the user override it.
    """
    folded = turkish_casefold(playlist_name)
    if any(hint in folded for hint in TURKISH_HINTS):
        return "tr_TR"
    if "tr" in re.split(r"[\W_]+", folded):
        return "tr_TR"
    return "en_US"


if __name__ == "__main__":
    # Quick demo: the same titles sorted under both locales.
    ensure_utf8_stdout()

    sample = [
        "şarkı", "cuma", "ülke", "Işık", "öykü", "doğa", "çise",
        "iğne", "umut", "sonbahar", "oyun", "dogma", "İzmir", "ırmak",
    ]
    tracks = [{"title": t, "artists": "", "videoId": None, "setVideoId": None} for t in sample]

    for loc in SUPPORTED_LOCALES:
        print(f"--- {loc} ---")
        for track in sort_tracks(tracks, loc):
            print(f"  {track['title']}")
        print()
