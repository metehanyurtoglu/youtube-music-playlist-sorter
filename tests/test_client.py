import json

import pytest
from ytmusicapi.exceptions import YTMusicServerError

from playlist_sorter import client
from playlist_sorter.client import NotConnectedError, call_api


def failing(*statuses):
    """Return a request that fails with each status in turn and then succeeds."""
    remaining = list(statuses)

    def request():
        if remaining:
            raise YTMusicServerError(f"Server returned HTTP {remaining.pop(0)}: error.")
        return "ok"

    return request


def test_retries_when_throttled_or_down():
    assert call_api(failing(429, 503), delay=0) == "ok"


def test_gives_up_after_four_attempts():
    with pytest.raises(YTMusicServerError):
        call_api(failing(500, 500, 500, 500), delay=0)


def test_additions_are_not_repeated_after_a_server_error():
    assert call_api(failing(429), repeatable=False, delay=0) == "ok"
    with pytest.raises(YTMusicServerError):
        call_api(failing(500), repeatable=False, delay=0)


def test_expired_session():
    with pytest.raises(NotConnectedError):
        call_api(failing(401), delay=0)


def test_only_required_headers_are_saved():
    copied = "cookie: __Secure-3PAPISID=abc\nx-goog-authuser: 0\nx-browser-year: 2026"
    client.save_session(client.parse_copied_headers(copied))
    saved = json.loads(client.AUTH_FILE.read_text())
    assert "cookie" in saved
    assert "x-browser-year" not in saved
