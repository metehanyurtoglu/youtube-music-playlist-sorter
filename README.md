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

The app asks for the request headers of a signed-in browser session on the first
run and explains where to find them. They are saved in `browser.json` and only
sent to YouTube.

> `browser.json` works like a password for your account. It is in `.gitignore`;
> do not share it.

## Command line

```bash
python sync.py "My Playlist" --by artist        # sort in place, asks before changing anything
python sync.py "My Playlist" --undo             # go back to the order before the last sort
python bulk_sort.py "My Playlist" --by album    # create a sorted copy
python auth_check.py                            # test the connection
```

`--desc`, `--locale tr_TR|en_US` and `--ignore-prefixes` work with both sorting
commands.

## How it works

The longest run of tracks that are already in the right relative order stays put.
Every other track is moved once, directly to its final place, so adding five songs
to a sorted playlist takes about five moves. The playlist is then fetched again
and compared with the expected order.

The original order is saved in `backups/` before the first move. If a sort is
interrupted, the saved order is kept until a later run finishes. Requests are
retried with increasing delays when YouTube throttles them.

## Development

```bash
pip install -r requirements-dev.txt
ruff check .
pytest
```

## License

[MIT](LICENSE)
