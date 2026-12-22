from pathlib import Path

import pytest
from fake_youtube import FakeYouTube
from streamlit.testing.v1 import AppTest

from playlist_sorter import client
from ui import data

APP = str(Path(__file__).parent.parent / "app.py")


@pytest.fixture(autouse=True)
def no_cache():
    data.forget_session()


def click(app, label):
    next(button for button in app.button if button.label.startswith(label)).click()
    app.run()
    assert not app.exception


def test_sort_and_undo(monkeypatch):
    yt = FakeYouTube("Moon", "Air", "Sun")
    monkeypatch.setattr(client, "connect", lambda: yt)
    app = AppTest.from_file(APP, default_timeout=30).run()

    click(app, "Sort this playlist")
    assert yt.titles == ["Air", "Moon", "Sun"]

    app.run()
    click(app, "Restore the order")
    assert yt.titles == ["Moon", "Air", "Sun"]


def test_copy(monkeypatch):
    yt = FakeYouTube("Moon", "Air", "Sun")
    monkeypatch.setattr(client, "connect", lambda: yt)
    click(AppTest.from_file(APP, default_timeout=30).run(), "Create a sorted copy")
    assert yt.copied == ["Air", "Moon", "Sun"]


def test_asks_to_connect_without_a_session():
    app = AppTest.from_file(APP, default_timeout=30).run()
    assert app.header[0].value == "Connect to YouTube Music"
