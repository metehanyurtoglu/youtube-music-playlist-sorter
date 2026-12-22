"""Sign in through a real Chrome or Edge window and take over its YouTube Music session.

The window uses its own profile folder. Google stays signed in there, so when the
session expires, opening the window again is usually enough to get a new one.
"""

import json
import os
import shutil
import socket
import subprocess
import time
from pathlib import Path

import requests
from websockets.exceptions import WebSocketException
from websockets.sync.client import connect as connect_websocket

PROFILE_DIR = Path("browser_profile")
SIGN_IN_TIMEOUT = 300  # seconds
START_TIMEOUT = 20

MUSIC_URL = "https://music.youtube.com"
SIGN_IN_URL = (
    "https://accounts.google.com/ServiceLogin?service=youtube&continue="
    "https%3A%2F%2Fwww.youtube.com%2Fsignin%3Faction_handle_signin%3Dtrue%26next%3D"
    "https%253A%252F%252Fmusic.youtube.com%252F"
)
COOKIE_DOMAINS = (".youtube.com", ".music.youtube.com", "music.youtube.com")
# YouTube sets both only after a completed sign-in.
SIGNED_IN_COOKIES = {"__Secure-3PAPISID", "LOGIN_INFO"}


def sign_in() -> dict[str, str]:
    """Open the browser, wait until the user has signed in and return the request headers."""
    port = free_port()
    process = subprocess.Popen(
        [
            find_browser(),
            f"--remote-debugging-port={port}",
            f"--user-data-dir={PROFILE_DIR.resolve()}",
            "--no-first-run",
            "--no-default-browser-check",
            "--new-window",
            SIGN_IN_URL,
        ]
    )
    try:
        version = wait_for_browser(port)
        with connect_websocket(version["webSocketDebuggerUrl"], max_size=None) as browser:
            cookies = wait_for_sign_in(browser)
            send_command(browser, "Browser.close")
    except (OSError, WebSocketException) as exc:
        raise RuntimeError("The browser window was closed before you were signed in.") from exc
    finally:
        stop(process)
    return session_headers(cookies, version["User-Agent"])


def find_browser() -> str:
    for name in ("google-chrome", "chromium", "microsoft-edge"):
        if path := shutil.which(name):
            return path

    program_folders = [os.environ.get(name) for name in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
    candidates = [
        Path(folder, program)
        for program in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe")
        for folder in program_folders
        if folder
    ]
    candidates += [
        Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
        Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
    ]
    for path in candidates:
        if path.exists():
            return str(path)
    raise RuntimeError("Chrome or Edge is needed to sign in, and neither was found.")


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def wait_for_browser(port: int) -> dict[str, str]:
    deadline = time.monotonic() + START_TIMEOUT
    while time.monotonic() < deadline:
        try:
            return requests.get(f"http://127.0.0.1:{port}/json/version", timeout=2).json()
        except requests.RequestException:
            time.sleep(0.3)
    # A second start with the same profile only opens a tab in the window that is already open.
    raise RuntimeError("The browser did not start. Close any sign-in window that is still open and try again.")


def wait_for_sign_in(browser) -> dict[str, str]:
    deadline = time.monotonic() + SIGN_IN_TIMEOUT
    while time.monotonic() < deadline:
        cookies = {
            cookie["name"]: cookie["value"]
            for cookie in send_command(browser, "Storage.getCookies")["cookies"]
            if cookie["domain"] in COOKIE_DOMAINS
        }
        if cookies.keys() >= SIGNED_IN_COOKIES:
            return cookies
        time.sleep(1)
    raise RuntimeError("Signing in took too long. Please try again.")


def send_command(browser, method: str) -> dict:
    """Send a Chrome DevTools Protocol command and return its result."""
    browser.send(json.dumps({"id": 1, "method": method}))
    while True:
        message = json.loads(browser.recv(timeout=10))
        if message.get("id") == 1:
            return message.get("result", {})


def stop(process: subprocess.Popen) -> None:
    try:
        process.wait(timeout=10)
    except subprocess.TimeoutExpired:
        process.terminate()


def session_headers(cookies: dict[str, str], user_agent: str) -> dict[str, str]:
    return {
        "accept": "*/*",
        # ytmusicapi only checks the scheme here and signs every request itself.
        "authorization": "SAPISIDHASH",
        "content-type": "application/json",
        "cookie": "; ".join(f"{name}={value}" for name, value in cookies.items()),
        "origin": MUSIC_URL,
        "user-agent": user_agent,
        "x-goog-authuser": "0",
    }
