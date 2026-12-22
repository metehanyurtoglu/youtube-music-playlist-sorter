import pytest
from fake_youtube import FakeYouTube

from playlist_sorter import sorted_copy
from playlist_sorter.models import SortOptions
from playlist_sorter.sorted_copy import create_sorted_copy, load_pending


def test_interrupted_copy_continues_without_duplicates(monkeypatch):
    monkeypatch.setattr(sorted_copy, "CHUNK_SIZE", 2)
    yt = FakeYouTube("E", "D", "C", "B", "A", changes_until_offline=1)

    def copy(options):
        return create_sorted_copy(yt, "PL1", "Mix", options, on_progress=lambda added, total: None)

    with pytest.raises(ConnectionError):
        copy(SortOptions())
    assert load_pending("PL1").added == 2

    yt.changes_until_offline = None
    result = copy(SortOptions(descending=True))

    assert yt.copied == ["A", "B", "C", "D", "E"]
    assert (result.title, result.added) == ("Mix (Sorted)", 5)
    assert load_pending("PL1") is None
