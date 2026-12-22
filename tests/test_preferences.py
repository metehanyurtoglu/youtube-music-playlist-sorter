import json

from playlist_sorter.models import SortOptions
from playlist_sorter.preferences import CONFIG_FILE, load_options, save_options


def test_options_are_kept_per_playlist():
    options = SortOptions("tr_TR", "artist", descending=True)
    save_options("PL1", options)
    save_options("PL2", SortOptions())
    assert load_options("PL1", "Mix") == options


def test_new_playlist_gets_a_suggested_language():
    assert load_options("PL1", "Türkçe Pop") == SortOptions("tr_TR")


def test_reads_options_saved_by_the_first_version():
    saved = {"PL1": {"locale": "tr_TR", "ignore_prefixes": True}}
    CONFIG_FILE.write_text(json.dumps({"playlist_preferences": saved}))
    assert load_options("PL1", "Mix") == SortOptions("tr_TR", ignore_prefixes=True)
