"""Collation and locale-suggestion tests for sorter.py.

Run with: pytest test_sorter.py
"""

import pytest

import sorter
from sorter import sort_tracks, strip_prefix, suggest_locale

requires_icu = pytest.mark.skipif(sorter.icu is None, reason="PyICU not installed")


def as_tracks(titles):
    return [
        {"title": t, "artists": "", "videoId": str(i), "setVideoId": str(i)}
        for i, t in enumerate(titles)
    ]


def titles(tracks):
    return [t["title"] for t in tracks]


# Titles chosen so Turkish and English collation produce different orders:
# ç/ğ/ı-İ/ö/ş/ü are distinct letters in Turkish (c < ç, g < ğ, ı < i,
# o < ö, s < ş, u < ü) but accent-variants of the base letter in English.
MIXED = [
    "şarkı", "cuma", "ülke", "Işık", "öykü", "doğa",
    "çise", "iğne", "umut", "sonbahar", "oyun", "dogma",
]

TURKISH_ORDER = [
    "cuma", "çise",          # c < ç
    "dogma", "doğa",         # g < ğ
    "Işık", "iğne",          # ı (I) < i
    "oyun", "öykü",          # o < ö
    "sonbahar", "şarkı",     # s < ş
    "umut", "ülke",          # u < ü
]

ENGLISH_ORDER = [
    "çise", "cuma",          # ç≈c, then i < u
    "doğa", "dogma",         # ğ≈g, then a < m
    "iğne", "Işık",          # ı≈i, then g < s
    "öykü", "oyun",          # ö≈o, then k < u
    "şarkı", "sonbahar",     # ş≈s, then a < o
    "ülke", "umut",          # ü≈u, then l < m
]


@requires_icu
def test_turkish_collation():
    assert titles(sort_tracks(as_tracks(MIXED), "tr_TR")) == TURKISH_ORDER


@requires_icu
def test_english_collation():
    assert titles(sort_tracks(as_tracks(MIXED), "en_US")) == ENGLISH_ORDER


def test_fallback_turkish_collation():
    # The pure-Python fallback must respect Turkish alphabet order too.
    key = sorter._fallback_key("tr_TR")
    assert sorted(MIXED, key=key) == TURKISH_ORDER


def test_fallback_english_is_case_insensitive():
    key = sorter._fallback_key("en_US")
    assert sorted(["banana", "Apple", "cherry"], key=key) == ["Apple", "banana", "cherry"]


@requires_icu
def test_turkish_dotless_i_ordering():
    # Turkish alphabet: I/ı comes before İ/i.
    mixed = ["istanbul", "ırmak", "İzmir", "Isparta"]
    result = titles(sort_tracks(as_tracks(mixed), "tr_TR"))
    dotless = [result.index("ırmak"), result.index("Isparta")]
    dotted = [result.index("İzmir"), result.index("istanbul")]
    assert max(dotless) < min(dotted)


def test_sort_returns_copy_and_keeps_titles_intact():
    tracks = as_tracks(["The Anthem", "Help"])
    result = sort_tracks(tracks, "en_US", ignore_prefixes=True)
    assert result is not tracks
    assert sorted(titles(result)) == sorted(["The Anthem", "Help"])  # titles unchanged


def test_ignore_prefixes_changes_order():
    tracks = as_tracks(["Help", "The Anthem", "A Zebra", "An Apple"])
    without = titles(sort_tracks(tracks, "en_US"))
    with_ignore = titles(sort_tracks(tracks, "en_US", ignore_prefixes=True))
    assert without == ["A Zebra", "An Apple", "Help", "The Anthem"]
    assert with_ignore == ["The Anthem", "An Apple", "Help", "A Zebra"]


def test_same_title_sorts_by_artist():
    tracks = [
        {"title": "Hurt", "artists": "Nine Inch Nails", "videoId": "1", "setVideoId": "1"},
        {"title": "Hurt", "artists": "Johnny Cash", "videoId": "2", "setVideoId": "2"},
        {"title": "Angel", "artists": "Massive Attack", "videoId": "3", "setVideoId": "3"},
    ]
    result = sort_tracks(tracks, "en_US")
    assert [(t["title"], t["artists"]) for t in result] == [
        ("Angel", "Massive Attack"),
        ("Hurt", "Johnny Cash"),
        ("Hurt", "Nine Inch Nails"),
    ]


def test_playlist_prefs_roundtrip(tmp_path):
    config = str(tmp_path / "config.json")
    assert sorter.get_playlist_prefs("PL123", config) == {}
    sorter.save_playlist_prefs("PL123", "tr_TR", True, config)
    assert sorter.get_playlist_prefs("PL123", config) == {
        "locale": "tr_TR",
        "ignore_prefixes": True,
    }
    # Saving another playlist must not clobber the first.
    sorter.save_playlist_prefs("PL456", "en_US", False, config)
    assert sorter.get_playlist_prefs("PL123", config)["locale"] == "tr_TR"


def test_strip_prefix():
    assert strip_prefix("The Wall") == "Wall"
    assert strip_prefix("A Day in the Life") == "Day in the Life"
    assert strip_prefix("An Ending") == "Ending"
    assert strip_prefix("Theory of Everything") == "Theory of Everything"
    assert strip_prefix("Answer") == "Answer"
    assert strip_prefix("The ") == "The "  # article alone is left as-is


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("Yerli", "tr_TR"),
        ("YERLİ MİX", "tr_TR"),
        ("Türkçe Slow", "tr_TR"),
        ("TÜRKÇE POP", "tr_TR"),
        ("Turkish Classics", "tr_TR"),
        ("TR 2024", "tr_TR"),
        ("hits-tr", "tr_TR"),
        ("Yabancı", "en_US"),
        ("Metro TV", "en_US"),  # "tr" inside a word must not match
        ("Rock", "en_US"),
    ],
)
def test_suggest_locale(name, expected):
    assert suggest_locale(name) == expected
