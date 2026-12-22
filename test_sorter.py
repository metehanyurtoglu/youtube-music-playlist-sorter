import pytest
from ytmusicapi.exceptions import YTMusicServerError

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


# These titles sort differently in Turkish, where ç ğ ı ö ş ü are letters of their own.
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
    assert sorted(MIXED, key=sorter._turkish_key) == TURKISH_ORDER


def test_fallback_english_collation():
    assert sorted(MIXED, key=sorter._english_key) == ENGLISH_ORDER


def test_fallback_english_is_case_insensitive():
    assert sorted(["banana", "Apple", "cherry"], key=sorter._english_key) == ["Apple", "banana", "cherry"]


@requires_icu
def test_turkish_dotless_i_ordering():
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


ALBUMS = [
    {"title": "Hurt", "artists": "Johnny Cash", "album": "American IV"},
    {"title": "Angel", "artists": "Massive Attack", "album": "Mezzanine"},
    {"title": "Live set", "artists": "Bicep", "album": ""},
    {"title": "Teardrop", "artists": "Massive Attack", "album": "Mezzanine"},
]


@pytest.mark.parametrize(
    ("sort_by", "expected"),
    [
        ("title", ["Angel", "Hurt", "Live set", "Teardrop"]),
        ("artist", ["Live set", "Hurt", "Angel", "Teardrop"]),
        ("album", ["Hurt", "Angel", "Teardrop", "Live set"]),
    ],
)
def test_sort_fields(sort_by, expected):
    assert titles(sort_tracks(ALBUMS, "en_US", sort_by=sort_by)) == expected


def test_descending():
    assert titles(sort_tracks(ALBUMS, "en_US", descending=True)) == ["Teardrop", "Live set", "Hurt", "Angel"]


def test_unknown_sort_field():
    with pytest.raises(ValueError):
        sort_tracks(ALBUMS, "en_US", sort_by="year")


def failing(*statuses):
    """A request that fails with each status in turn and then succeeds."""
    responses = list(statuses)
    calls = []

    def request():
        calls.append(1)
        if responses:
            raise YTMusicServerError(f"Server returned HTTP {responses.pop(0)}: error.")
        return "ok"

    return request, calls


def test_call_api_retries_when_throttled():
    request, calls = failing(429, 503)
    assert sorter.call_api(request, delay=0) == "ok"
    assert len(calls) == 3


def test_call_api_gives_up():
    request, calls = failing(*[500] * 9)
    with pytest.raises(YTMusicServerError):
        sorter.call_api(request, delay=0)
    assert len(calls) == 4


def test_call_api_does_not_repeat_additions_after_server_errors():
    request, calls = failing(500)
    with pytest.raises(YTMusicServerError):
        sorter.call_api(request, repeatable=False, delay=0)
    assert len(calls) == 1


def test_call_api_reports_expired_session():
    request, _ = failing(401)
    with pytest.raises(sorter.AuthExpiredError):
        sorter.call_api(request, delay=0)


def test_playlist_prefs_are_kept_per_playlist(tmp_path):
    config = str(tmp_path / "config.json")
    assert sorter.get_playlist_prefs("PL123", config) == {}
    sorter.save_playlist_prefs("PL123", {"locale": "tr_TR", "sort_by": "artist"}, config)
    sorter.save_playlist_prefs("PL456", {"locale": "en_US"}, config)
    assert sorter.get_playlist_prefs("PL123", config) == {"locale": "tr_TR", "sort_by": "artist"}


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
