import pytest

from playlist_sorter import in_place, sorted_copy


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    """Write files to a temporary folder and do not wait between requests."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(in_place, "PAUSE_BETWEEN_MOVES", 0)
    monkeypatch.setattr(sorted_copy, "PAUSE_BETWEEN_CHUNKS", 0)
