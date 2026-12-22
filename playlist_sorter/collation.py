"""Alphabetical order for Turkish and English."""

import re
import unicodedata
from collections.abc import Callable
from typing import Any

from .models import SORT_FIELDS, SortOptions, Track

try:
    import icu
except ImportError:
    icu = None

SUPPORTED_LOCALES = ("tr_TR", "en_US")
IGNORED_PREFIXES = ("the ", "a ", "an ")
TURKISH_HINTS = ("yerli", "türkçe", "turkish")

# q, w and x sit at their Latin positions, as in ICU's Turkish collation.
TURKISH_ALPHABET = "abcçdefgğhıijklmnoöpqrsştuüvwxyz"
TURKISH_RANK = {letter: rank for rank, letter in enumerate(TURKISH_ALPHABET)}


def sort_tracks(tracks: list[Track], options: SortOptions) -> list[Track]:
    if options.sort_by not in SORT_FIELDS:
        raise ValueError(f"Unknown sort field: {options.sort_by}")

    collate = make_collator(options.locale)

    def key(text: str) -> Any:
        return collate(strip_prefix(text) if options.ignore_prefixes else text)

    def track_key(track: Track) -> tuple:
        title, artist, album = key(track.title), key(track.artists), key(track.album)
        if options.sort_by == "artist":
            return artist, album, title
        if options.sort_by == "album":
            has_no_album = not track.album  # music videos; keep them after the albums
            return has_no_album, album, artist, title
        return title, artist, album

    return sorted(tracks, key=track_key, reverse=options.descending)


def make_collator(locale: str) -> Callable[[str], Any]:
    """Return a sort-key function. PyICU gives exact results; without it we get close."""
    if locale not in SUPPORTED_LOCALES:
        raise ValueError(f"Unknown locale: {locale}")
    if icu is not None:
        return icu.Collator.createInstance(icu.Locale(locale)).getSortKey
    return turkish_key if locale == "tr_TR" else english_key


def turkish_key(text: str) -> list[tuple[int, int]]:
    """Digits and punctuation first, then letters in alphabet order."""
    return [
        (1, TURKISH_RANK[char]) if char in TURKISH_RANK else (0, ord(char))
        for char in turkish_casefold(text)
    ]


def english_key(text: str) -> tuple[str, str]:
    """Compare without accents first, and use them only to break ties."""
    folded = text.casefold().replace("ı", "i")
    decomposed = unicodedata.normalize("NFKD", folded)
    without_accents = "".join(char for char in decomposed if not unicodedata.combining(char))
    return without_accents, folded


def turkish_casefold(text: str) -> str:
    return text.replace("İ", "i").replace("I", "ı").casefold()


def strip_prefix(title: str) -> str:
    for prefix in IGNORED_PREFIXES:
        if title.lower().startswith(prefix) and len(title) > len(prefix):
            return title[len(prefix):]
    return title


def suggest_locale(playlist_name: str) -> str:
    name = turkish_casefold(playlist_name)
    words = re.split(r"[\W_]+", name)
    if "tr" in words or any(hint in name for hint in TURKISH_HINTS):
        return "tr_TR"
    return "en_US"
