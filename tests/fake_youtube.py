from playlist_sorter.models import Track


def make_tracks(*titles: str) -> list[Track]:
    return [Track(title, "", "", f"video-{title}", f"entry-{title}") for title in titles]


def titles(tracks: list[Track]) -> list[str]:
    return [track.title for track in tracks]


class FakeYouTube:
    """Keeps one playlist in memory and goes offline after a number of changes."""

    def __init__(self, *titles: str, changes_until_offline: int | None = None):
        self.titles = list(titles)
        self.copied: list[str] = []
        self.changes_until_offline = changes_until_offline

    def get_account_info(self):
        return {"accountName": "Test"}

    def get_library_playlists(self, limit):
        return [{"playlistId": "PL1", "title": "Mix"}]

    def get_playlist(self, playlist_id, limit):
        return {
            "tracks": [
                {"title": title, "videoId": f"video-{title}", "setVideoId": f"entry-{title}"}
                for title in self.titles
            ]
        }

    def edit_playlist(self, playlist_id, moveItem):
        self._change()
        moved, before = (entry_id.removeprefix("entry-") for entry_id in moveItem)
        self.titles.remove(moved)
        self.titles.insert(self.titles.index(before), moved)
        return "STATUS_SUCCEEDED"

    def create_playlist(self, title, description):
        return "PLcopy"

    def add_playlist_items(self, playlist_id, videoIds, duplicates):
        self._change()
        self.copied += [video_id.removeprefix("video-") for video_id in videoIds]
        return {"status": "STATUS_SUCCEEDED"}

    def _change(self):
        if self.changes_until_offline == 0:
            raise ConnectionError("offline")
        if self.changes_until_offline is not None:
            self.changes_until_offline -= 1
