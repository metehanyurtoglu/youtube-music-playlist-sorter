# YouTube Music Playlist Sorter

[![tests](https://github.com/metehanyurtoglu/youtube-music-playlist-sorter/actions/workflows/tests.yml/badge.svg)](https://github.com/metehanyurtoglu/youtube-music-playlist-sorter/actions/workflows/tests.yml)

Sorts a YouTube Music playlist by title, artist or album, moving only the tracks
that are out of place. Runs on your own computer, with a web interface or from
the command line.

![Playlist Sorter](screenshot.png)

## Why

YouTube Music has no alphabetical sorting for most users. Title, artist and album
sorting was spotted in the Android app in May 2026, but it is being enabled
account by account and many people still do not have it. This tool works
regardless, and it can also:

- reorder the playlist itself, or make a sorted copy
- sort by Turkish rules, where `ç ğ ı ö ş ü` are separate letters
- ignore a leading "The", "A" or "An"
- preview every move and undo the result
- script it

The official YouTube Data API was not an option: every move costs 50 quota units
and the daily limit is 10,000. This project uses the unofficial
[ytmusicapi](https://github.com/sigma67/ytmusicapi) instead, so a change on
YouTube's side can break it.

## Installation

Requires Python 3.10 or newer.

On Windows, download the project and double-click `start.bat`. It installs the
dependencies on the first run and opens the app.

On other systems:

```bash
git clone https://github.com/metehanyurtoglu/youtube-music-playlist-sorter.git
cd youtube-music-playlist-sorter
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

[PyICU](https://pypi.org/project/PyICU/) is optional. With it, sorting follows
the ICU rules exactly; without it, a built-in approximation is used.

## Connecting your account

Click **Sign in with Google** in the app. A separate Chrome or Edge window opens,
you sign in there, and it closes by itself. When the session expires, click the
button again; Google usually still remembers you in that window.

The app reads only the YouTube Music cookies from that window and never sees your
password. If neither browser is installed, you can paste the request headers from
another browser instead.

> `browser.json` and `browser_profile/` work like a password for your account.
> They stay on your computer and are in `.gitignore`; do not share them.

## Command line

```bash
python -m playlist_sorter list
python -m playlist_sorter sort "My Playlist" --by artist   # shows the moves and asks first
python -m playlist_sorter undo "My Playlist"
python -m playlist_sorter copy "My Playlist" --by album
```

`sort` and `copy` also accept `--desc`, `--locale tr_TR|en_US` and
`--ignore-prefixes`.

## How it works

The longest run of tracks that are already in the right relative order stays put.
Every other track is moved once, directly to its final place, so adding five songs
to a sorted playlist takes about five moves. The playlist is then fetched again
and compared with the expected order.

The original order is saved in `backups/` before the first move. If a sort is
interrupted, the saved order is kept until a later run finishes. Requests are
retried with increasing delays when YouTube throttles them.

## Code

| | |
| --- | --- |
| `app.py`, `ui/` | Web interface (Streamlit) |
| `playlist_sorter/client.py` | Requests to YouTube Music |
| `playlist_sorter/browser_login.py` | Signing in through a browser window |
| `playlist_sorter/collation.py` | Turkish and English sorting rules |
| `playlist_sorter/moves.py` | Works out the fewest moves |
| `playlist_sorter/in_place.py`, `sorted_copy.py` | The two ways to sort |
| `playlist_sorter/__main__.py` | Command line |

```bash
pip install -r requirements-dev.txt
ruff check .
pytest
```

## License

[MIT](LICENSE)
