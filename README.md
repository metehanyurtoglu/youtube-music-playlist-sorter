# 🎵 YouTube Music Playlist Sorter

[![tests](https://github.com/metehanyurtoglu/youtube-music-playlist-sorter/actions/workflows/tests.yml/badge.svg)](https://github.com/metehanyurtoglu/youtube-music-playlist-sorter/actions/workflows/tests.yml)

Sort your YouTube Music playlists alphabetically — something YouTube Music
still can't do on its own. Comes with a clean web interface, Turkish and
English sorting rules, and a smart sync mode that only moves the tracks
that are out of place.

![YouTube Music Playlist Sorter](screenshot.png)

## ✨ Features

- 🖥️ **Web interface** — pick a playlist, preview exactly which tracks will
  move, then sort with one click and a live progress bar.
- 🔀 **Sync in place** — moves only the out-of-place tracks. Added 5 songs to
  a sorted playlist? Only ~5 moves happen, and the playlist keeps its URL,
  followers and history.
- 📄 **Sorted copy** — creates a new `<name> (Sorted)` playlist and never
  touches the original. Interrupted runs resume without duplicating anything.
- 🌍 **Language-aware sorting** — Turkish (`ç ğ ı ö ş ü` as proper letters,
  `ı` before `i`) or English rules, suggested automatically from the playlist
  name. Identical titles are tie-broken by artist.
- 🔑 **Easy sign-in** — the app walks you through connecting your own
  YouTube Music account on first launch. No API keys, no quotas.
- 🌙 **Dark mode**, playlist cover art, per-playlist preference memory, and an
  optional "ignore leading The/A/An" rule.
- ⌨️ **CLI included** — both modes are also available as terminal commands
  for scripting.

## 🚀 Installation

Requires [Python 3.10+](https://www.python.org/downloads/).

### Windows — quick start

1. ⬇️ Download the project: **Code → Download ZIP** (or `git clone`) and
   extract it.
2. ▶️ Double-click **`start.bat`**.

That's it — the first run installs everything automatically and opens the app
in your browser.

### Manual setup (all platforms)

```bash
git clone https://github.com/metehanyurtoglu/youtube-music-playlist-sorter.git
cd youtube-music-playlist-sorter
python -m venv venv
venv\Scripts\activate          # Windows  (Linux/macOS: source venv/bin/activate)
pip install -r requirements.txt
streamlit run app.py
```

> 💡 Optional: install [PyICU](https://pypi.org/project/PyICU/) for exact ICU
> collation. Without it a built-in approximation is used — the Turkish
> alphabet is still handled correctly. On Windows grab a prebuilt wheel from
> [cgohlke/pyicu-build](https://github.com/cgohlke/pyicu-build/releases);
> on Linux/macOS `pip install PyICU` (needs `libicu-dev` or equivalent).

## 🔑 First run — connect your account

The app signs in with the same request headers your browser uses. On first
launch it shows a guided setup screen:

1. 🕵️ Open a **private/incognito window** and sign in at
   [music.youtube.com](https://music.youtube.com).
2. 🔧 Press **F12** → **Network** tab → type `browse` into the filter →
   refresh the page.
3. 📋 Click a **POST** request named `browse`, scroll to **Request Headers**,
   select the whole section and copy it (the long `cookie` line must be
   included).
4. 🚪 Close the incognito window **without logging out** — this keeps the
   copied session valid much longer.
5. 📥 Paste everything into the setup screen and click **Save and connect**.

Your credentials are stored locally as `browser.json` and are never sent
anywhere except to YouTube itself.

> ⚠️ **`browser.json` contains your YouTube session cookies.** Anyone who has
> it can act as your account. It is `.gitignore`d — never commit or share it.
> When the session eventually expires (typically after weeks), the app tells
> you and shows the setup screen again.

## 📖 Usage

1. 🎧 Pick a playlist in the sidebar.
2. 🌍 Check the sort language — it's suggested from the playlist name, and
   your choice is remembered per playlist.
3. 👀 Review the plan: the metrics row shows how many tracks are out of
   place, and the table lists exactly which tracks will move where. The full
   before/after comparison is one click away.
4. Choose an action:
   - 🔀 **Sync in place** — sorts the playlist itself with the minimum number
     of moves, then re-checks the result.
   - 📄 **Create sorted copy** — builds a new private `<name> (Sorted)`
     playlist, leaving the original untouched.

### Command line

```bash
# Preview and apply an in-place sort (shows the plan, asks for confirmation)
python sync.py "My Playlist" --locale tr_TR

# Create a sorted copy
python bulk_sort.py "My Playlist" --locale en_US --ignore-prefixes

# Check the connection and list your playlists
python auth_check.py
```

## 🤔 Why does this exist?

- YouTube Music has **no alphabetical sorting** for your own playlists.
- The official YouTube Data API is not a realistic option: reordering a
  1000-track playlist costs ~50,000 quota units against a 10,000/day limit.
  This tool uses the unofficial
  [ytmusicapi](https://github.com/sigma67/ytmusicapi) instead — no quotas.
- Alphabetical order depends on language: in Turkish `ç ğ ı ö ş ü` are
  separate letters with their own positions, which generic sorting gets wrong.

## 🧠 How syncing works

The current and target orders are diffed with a longest-increasing-subsequence
pass: tracks already in relative order stay put, everything else is moved
directly to its final position — one API move per misplaced track. Moves are
rate-limited, and the playlist is re-fetched afterwards to verify the result.

## 🛠️ Development

```
app.py          Streamlit web UI (entry point)
sorter.py       shared core: playlist fetching + collation rules
bulk_sort.py    sorted-copy mode (CLI + library function)
sync.py         in-place sync mode (CLI + library function)
auth_check.py   connection test utility
test_*.py       pytest suites
start.bat       one-click launcher for Windows
```

```bash
pip install -r requirements-dev.txt
pytest
```

Tests cover the collation rules (Turkish and English), the minimal-move
computation, and the preference storage. CI runs them on Windows and Linux.

## 📄 License

[MIT](LICENSE)
