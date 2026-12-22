"""Remember the last used sort options of each playlist."""

import json
from dataclasses import asdict
from pathlib import Path

from .collation import suggest_locale
from .models import SortOptions

CONFIG_FILE = Path("config.json")


def load_options(playlist_id: str, playlist_name: str) -> SortOptions:
    saved = _read_config().get("playlist_preferences", {}).get(playlist_id)
    return SortOptions(**saved) if saved else SortOptions(locale=suggest_locale(playlist_name))


def save_options(playlist_id: str, options: SortOptions) -> None:
    config = _read_config()
    config.setdefault("playlist_preferences", {})[playlist_id] = asdict(options)
    CONFIG_FILE.write_text(json.dumps(config, indent=2), encoding="utf-8")


def _read_config() -> dict:
    return json.loads(CONFIG_FILE.read_text(encoding="utf-8")) if CONFIG_FILE.exists() else {}
