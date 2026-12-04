"""In-memory diagnostic ID sets. Persist counts only, never unapproved KG facts."""
from .models import NODE_TYPES, SCHEMA
from .catalog_rules import release_kind


class CatalogPreview:
    def __init__(self):
        self.artists, self.albums, self.songs, self.relations = set(), set(), set(), set()

    def observe_artist(self, selected_id, records):
        for record in records:
            if record.get("wrapperType") == "artist" and str(record.get("artistId")) == str(selected_id):
                self.artists.add(str(selected_id))

    def observe_songs(self, records, selected_id=None):
        for record in records:
            if record.get("wrapperType") == "track" and record.get("kind") == "song" and record.get("trackId"):
                song_id = str(record["trackId"])
                self.songs.add(song_id)
                if selected_id is not None and str(record.get("artistId")) == str(selected_id):
                    self.relations.add((str(selected_id), "PERFORMED", song_id))

    def observe_albums(self, selected_id, records):
        for record in records:
            if record.get("wrapperType") != "collection" or not record.get("collectionId"):
                continue
            if release_kind(record) != "multi_track":
                continue
            album_id = str(record["collectionId"])
            self.albums.add(album_id)
            if str(record.get("artistId")) == str(selected_id):
                self.relations.add((str(selected_id), "RELEASED", album_id))

    def observe_tracklist(self, selected_id, album_id, records):
        parents = [r for r in records if r.get("wrapperType") == "collection" and str(r.get("collectionId")) == str(album_id)]
        if len(parents) != 1:
            return
        tracks = [r for r in records if str(r.get("collectionId")) == str(album_id)]
        self.observe_songs(tracks, selected_id)
        if release_kind(parents[0], tracks) != "multi_track":
            return
        self.albums.add(str(album_id))
        if str(parents[0].get("artistId")) == str(selected_id):
            self.relations.add((str(selected_id), "RELEASED", str(album_id)))
        for record in tracks:
            if record.get("wrapperType") == "track" and record.get("kind") == "song" and record.get("trackId"):
                self.relations.add((str(album_id), "CONTAINS", str(record["trackId"])))

    def counts(self):
        nodes = {kind: 0 for kind in NODE_TYPES}
        nodes.update(Artist=len(self.artists), Album=len(self.albums), Song=len(self.songs))
        edges = {relation: sum(r[1] == relation for r in self.relations) for relation in SCHEMA}
        return {"resource_counts_by_type": nodes, "relation_candidate_counts": edges,
                "total_catalog_resources": sum(nodes.values()), "total_relation_candidates": len(self.relations),
                "ids_persisted": False, "included_in_verified_kg": False,
                "identity_accuracy": "not_established_by_default_first_result_selection"}
