import pytest
from fake_youtube import make_tracks, titles

from playlist_sorter import collation
from playlist_sorter.collation import sort_tracks, strip_prefix, suggest_locale
from playlist_sorter.models import SortOptions, Track

MIXED = ["şarkı", "cuma", "ülke", "Işık", "öykü", "doğa", "çise", "iğne", "umut", "sonbahar", "oyun", "dogma"]
TURKISH = ["cuma", "çise", "dogma", "doğa", "Işık", "iğne", "oyun", "öykü", "sonbahar", "şarkı", "umut", "ülke"]
ENGLISH = ["çise", "cuma", "doğa", "dogma", "iğne", "Işık", "öykü", "oyun", "şarkı", "sonbahar", "ülke", "umut"]

ALBUM_TRACKS = [
    Track("Hurt", "Johnny Cash", "American IV", None, None),
    Track("Angel", "Massive Attack", "Mezzanine", None, None),
    Track("Live set", "Bicep", "", None, None),
    Track("Teardrop", "Massive Attack", "Mezzanine", None, None),
]


@pytest.mark.parametrize(("locale", "expected"), [("tr_TR", TURKISH), ("en_US", ENGLISH)])
@pytest.mark.parametrize("use_icu", [True, False])
def test_language_rules(locale, expected, use_icu, monkeypatch):
    if use_icu and collation.icu is None:
        pytest.skip("PyICU is not installed")
    if not use_icu:
        monkeypatch.setattr(collation, "icu", None)

    assert titles(sort_tracks(make_tracks(*MIXED), SortOptions(locale))) == expected


@pytest.mark.parametrize(
    ("options", "expected"),
    [
        (SortOptions(), ["Angel", "Hurt", "Live set", "Teardrop"]),
        (SortOptions(descending=True), ["Teardrop", "Live set", "Hurt", "Angel"]),
        (SortOptions(sort_by="artist"), ["Live set", "Hurt", "Angel", "Teardrop"]),
        (SortOptions(sort_by="album"), ["Hurt", "Angel", "Teardrop", "Live set"]),
    ],
)
def test_sort_fields(options, expected):
    assert titles(sort_tracks(ALBUM_TRACKS, options)) == expected


def test_same_title_is_ordered_by_artist():
    tracks = [Track("Hurt", artist, "", None, None) for artist in ("Nine Inch Nails", "Johnny Cash")]
    assert [track.artists for track in sort_tracks(tracks, SortOptions())] == ["Johnny Cash", "Nine Inch Nails"]


def test_ignore_prefixes():
    tracks = make_tracks("Help", "The Anthem", "A Zebra", "An Apple")
    result = sort_tracks(tracks, SortOptions(ignore_prefixes=True))
    assert titles(result) == ["The Anthem", "An Apple", "Help", "A Zebra"]


@pytest.mark.parametrize(
    ("title", "expected"),
    [("The Wall", "Wall"), ("An Ending", "Ending"), ("Theory", "Theory"), ("The ", "The ")],
)
def test_strip_prefix(title, expected):
    assert strip_prefix(title) == expected


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("YERLİ MİX", "tr_TR"),
        ("Türkçe Slow", "tr_TR"),
        ("hits-tr", "tr_TR"),
        ("Yabancı", "en_US"),
        ("Metro TV", "en_US"),
    ],
)
def test_suggest_locale(name, expected):
    assert suggest_locale(name) == expected
