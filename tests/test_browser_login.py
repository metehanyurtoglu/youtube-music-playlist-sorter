import json

import pytest

from playlist_sorter import browser_login, client


class FakeBrowser:
    """Answers each cookie request with the next list of cookies."""

    def __init__(self, *cookie_lists):
        self.answers = list(cookie_lists)

    def send(self, message):
        assert json.loads(message)["method"] == "Storage.getCookies"

    def recv(self, timeout):
        return json.dumps({"id": 1, "result": {"cookies": self.answers.pop(0)}})


def cookie(name, domain=".youtube.com"):
    return {"name": name, "value": f"{name}-value", "domain": domain}


def test_waits_until_sign_in_is_complete(monkeypatch):
    monkeypatch.setattr(browser_login.time, "sleep", lambda seconds: None)
    google_only = [cookie("__Secure-3PAPISID", ".google.com"), cookie("VISITOR_INFO1_LIVE")]
    signed_in = google_only + [cookie("__Secure-3PAPISID"), cookie("LOGIN_INFO")]

    cookies = browser_login.wait_for_sign_in(FakeBrowser(google_only, google_only, signed_in))

    assert cookies.keys() == {"VISITOR_INFO1_LIVE", "__Secure-3PAPISID", "LOGIN_INFO"}


def test_gives_up_when_nobody_signs_in(monkeypatch):
    monkeypatch.setattr(browser_login, "SIGN_IN_TIMEOUT", 0)
    with pytest.raises(RuntimeError, match="too long"):
        browser_login.wait_for_sign_in(FakeBrowser())


def test_session_is_accepted_by_ytmusicapi():
    headers = browser_login.session_headers({"__Secure-3PAPISID": "abc", "LOGIN_INFO": "x"}, "Test browser")
    client.save_session(headers | {"x-goog-visitor-id": "test"})  # otherwise it is fetched from YouTube

    yt = client.YTMusic(str(client.AUTH_FILE))
    assert yt.headers["authorization"].startswith("SAPISIDHASH ")
    assert "LOGIN_INFO=x" in yt.headers["cookie"]
