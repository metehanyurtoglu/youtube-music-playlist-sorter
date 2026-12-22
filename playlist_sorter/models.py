from dataclasses import dataclass
from typing import Any

SORT_FIELDS = ("title", "artist", "album")


@dataclass(frozen=True)
class Track:
    title: str
    artists: str
    album: str
    video_id: str | None
    entry_id: str | None  # YouTube's setVideoId: identifies this entry, not the song

    @classmethod
    def from_api(cls, item: dict[str, Any]) -> "Track":
        artists = [artist["name"] for artist in item.get("artists") or [] if artist.get("name")]
        return cls(
            title=item.get("title") or "",
            artists=", ".join(artists),
            album=(item.get("album") or {}).get("name") or "",
            video_id=item.get("videoId"),
            entry_id=item.get("setVideoId"),
        )


@dataclass(frozen=True)
class SortOptions:
    locale: str = "en_US"
    sort_by: str = "title"
    descending: bool = False
    ignore_prefixes: bool = False
