from collections import Counter


class SourceCheckpointReplay:
    """Replays source records saved in v5; never reads its nodes or edges."""

    def __init__(self, source):
        self.is_replay = True
        self.work = source["work"]
        self.completed_collections = set(str(x) for x in source["completed_collection_ids"])
        self.tracks_by_collection = {}
        for record in source["record_index"].values():
            if record.get("trackId") and record.get("collectionId"):
                self.tracks_by_collection.setdefault(str(record["collectionId"]), {})[
                    str(record["trackId"])
                ] = record
        self.calls = Counter()

    def lookup_artist_songs(self, aid, limit=200):
        self.calls["artist_songs_replayed"] += 1
        return self.work.get(str(aid), {}).get("songs", [])[:limit]

    def lookup_artist_albums(self, aid, limit=200):
        self.calls["artist_albums_replayed"] += 1
        return self.work.get(str(aid), {}).get("albums", [])[:limit]

    def lookup_album(self, cid, limit=200):
        self.calls["album_tracklists_replayed"] += 1
        if str(cid) not in self.completed_collections:
            raise LookupError("album_tracklist_not_in_source_checkpoint")
        return list(self.tracks_by_collection.get(str(cid), {}).values())[:limit]
