"""Targeted album reconciliation from retained source records and optional live lookup."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime

from vietmusicgraph.knowledge_graph.identifiers import genre_name
from vietmusicgraph.preprocessing.normalize import match_key

STATUSES = {
    "resolved_complete",
    "resolved_partial",
    "single_song_only",
    "duplicate",
    "unavailable_in_storefront",
    "ambiguous_identity",
    "pending_retry",
    "rejected_with_reason",
}


def utc_now():
    return datetime.now(UTC).isoformat()


def track_rows(records, collection_id):
    return {
        str(r["trackId"]): r
        for r in records
        if r.get("wrapperType") == "track"
        and r.get("kind") == "song"
        and r.get("trackId")
        and str(r.get("collectionId")) == str(collection_id)
    }


def release_type_conflict(album):
    """A multi-track collection labeled Single needs classification review."""
    if album.get("collectionType") != "Album":
        return "source_release_type_not_album"
    if match_key(album.get("collectionName") or "").endswith("- single"):
        return "release_type_conflict_multi_track_title_single"
    return ""


class CollectionRecoveryRegistry:
    def __init__(self, baseline_nodes, source, pending_ids, known_rows):
        self.rows = {}
        self.album_records = {}
        self.track_records = defaultdict(dict)
        self.pending_ids = {str(x) for x in pending_ids}
        self.known_ids = {str(x["collection_id"]) for x in known_rows}
        self.additional_ids = set()
        for work in source.get("work", {}).values():
            for album in work.get("albums", []):
                cid = str(album.get("collectionId") or "")
                if cid.isdigit():
                    self.album_records[cid] = album
                    self._row(cid, "artist_album_lookup")
        for record in source.get("record_index", {}).values():
            cid = str(record.get("collectionId") or "")
            if cid.isdigit() and record.get("trackId"):
                self.track_records[cid][str(record["trackId"])] = record
                self._row(cid, "song_collection_id")
        for node in baseline_nodes:
            if node["type"] == "Album" and node.get("itunes_collection_id"):
                cid = str(node["itunes_collection_id"])
                self._row(cid, "existing_album")
                self.rows[cid]["recovery_status"] = "duplicate"
                self.rows[cid]["failure_reason"] = "already_materialized_in_baseline"
        for cid in self.pending_ids:
            self._row(cid, "v1_pending_tracklist")
        for known in known_rows:
            cid = str(known["collection_id"])
            row = self._row(cid, "known_album_user_seed")
            row["title"] = known["title"]
            row["artist_id"] = str(known["artist_itunes_id"])
            row["expected_artist_id"] = str(known["artist_itunes_id"])
            row["artist_name"] = known["artist_name"]
            row["expected_track_count"] = int(known["expected_track_count"])
            row["source_url"] = known["source_url"]
            row["release_year"] = str(known["release_year"])
        for cid, row in self.rows.items():
            album = self.album_records.get(cid)
            if album:
                row["artist_id"] = str(album.get("artistId") or row["artist_id"])
                row["artist_name"] = album.get("artistName") or row["artist_name"]
                row["title"] = album.get("collectionName") or row["title"]
                row["release_type"] = album.get("collectionType") or "unknown"
                row["expected_track_count"] = int(album.get("trackCount") or row["expected_track_count"] or 0)
                row["source_url"] = album.get("collectionViewUrl") or row["source_url"]
            row["observed_track_count"] = len(self.track_records.get(cid, {}))

    def _row(self, cid, origin):
        row = self.rows.setdefault(
            cid,
            {
                "collection_id": cid,
                "artist_id": "",
                "artist_name": "",
                "expected_artist_id": "",
                "title": "",
                "release_type": "unknown",
                "storefront": "VN",
                "expected_track_count": 0,
                "observed_track_count": 0,
                "source_url": "https://itunes.apple.com/lookup?id=" + cid,
                "recovery_status": "pending_retry",
                "last_attempt": "",
                "failure_reason": "",
                "candidate_sources": set(),
                "release_year": "",
            },
        )
        row["candidate_sources"].add(origin)
        return row

    def mark(self, cid, status, reason="", storefront=None):
        if status not in STATUSES:
            raise ValueError("Invalid collection recovery status")
        row = self.rows[str(cid)]
        row["recovery_status"] = status
        row["failure_reason"] = reason
        row["last_attempt"] = utc_now()
        if storefront:
            row["storefront"] = storefront
        return row

    def export_rows(self):
        return [
            {**row, "candidate_sources": "|".join(sorted(row["candidate_sources"]))}
            for row in sorted(self.rows.values(), key=lambda x: x["collection_id"])
        ]


def add_genre(graph, entity_id, raw, source_url, source_record):
    name = genre_name(raw)
    if not name:
        return
    gid = "genre:" + match_key(name)
    graph.node("Genre", gid, name, normalized_name=match_key(name), aliases=[], source_urls=[source_url])
    graph.edge(
        entity_id,
        "HAS_GENRE",
        gid,
        source_url=source_url,
        source_record=source_record,
        evidence="primaryGenreName=" + str(raw),
        attribution_method="itunes_entity_genre",
        validation_status="source_supported_candidate",
        storage_rights="pending",
    )


def materialize_album(graph, row, album_record, records, *, evidence_method):
    """Requires exact ID, a source Album record, all declared track IDs and Artist identity."""
    cid = row["collection_id"]
    count = int(album_record.get("trackCount") or 0)
    tracks = track_rows(records, cid)
    if count < 2 or len(tracks) != count:
        raise ValueError("Not a complete multi-track collection")
    artist_id = "itunes:artist:" + str(album_record.get("artistId"))
    if artist_id not in graph.nodes or graph.nodes[artist_id]["type"] != "Artist":
        raise ValueError("Album Artist identity not in baseline")
    if str(row.get("expected_artist_id") or row.get("artist_id") or "") not in {
        "",
        str(album_record.get("artistId")),
    }:
        raise ValueError("Known Artist ID conflicts with source Album ID")
    title = album_record.get("collectionName") or row.get("title") or cid
    album_type = "ep" if match_key(title).endswith("- ep") else "studio_album"
    aid = "itunes:album:" + cid
    url = album_record.get("collectionViewUrl") or row["source_url"]
    graph.node(
        "Album",
        aid,
        title,
        album_type=album_type,
        itunes_collection_id=cid,
        release_date=album_record.get("releaseDate", ""),
        declared_track_count=count,
        tracklist_returned_count=len(tracks),
        tracklist_complete=True,
        collection_recovery_method=evidence_method,
        source_urls=[url],
    )
    graph.edge(
        artist_id,
        "RELEASED",
        aid,
        source_url=url,
        source_record=f"collectionId={cid};artistId={album_record['artistId']}",
        evidence="Album lookup metadata has matching collection artistId",
        attribution_method="itunes_release_artist",
        validation_status="source_supported_candidate",
        storage_rights="pending",
    )
    add_genre(graph, aid, album_record.get("primaryGenreName"), url, f"collectionId={cid}")
    created_songs = 0
    reused_songs = 0
    for tid, track in tracks.items():
        sid = "itunes:song:" + tid
        turl = track.get("trackViewUrl") or "https://itunes.apple.com/lookup?id=" + tid
        if sid in graph.nodes:
            reused_songs += 1
        else:
            created_songs += 1
            graph.node(
                "Song",
                sid,
                track.get("trackName") or sid,
                title=track.get("trackName") or sid,
                normalized_title=match_key(track.get("trackName") or sid),
                itunes_track_id=tid,
                version="studio",
                release_date=track.get("releaseDate", ""),
                duration_ms=track.get("trackTimeMillis"),
                source_urls=[turl],
            )
        graph.edge(
            aid,
            "CONTAINS",
            sid,
            source_url=turl,
            source_record=f"collectionId={cid};trackId={tid}",
            evidence=f"Source track.collectionId={cid}; {len(tracks)} distinct tracks match Album trackCount={count}",
            attribution_method=evidence_method,
            validation_status="source_supported_candidate",
            storage_rights="pending",
        )
        add_genre(graph, sid, track.get("primaryGenreName"), turl, f"trackId={tid}")
        credited_id = "itunes:artist:" + str(track.get("artistId"))
        if credited_id in graph.nodes and graph.nodes[credited_id]["type"] == "Artist":
            role = "PRODUCED" if graph.nodes[credited_id].get("primary_role") == "producer" else "PERFORMED"
            graph.edge(
                credited_id,
                role,
                sid,
                source_url=turl,
                source_record=f"trackId={tid};artistId={track['artistId']}",
                evidence=f"Track artistId={track['artistId']}; fixed role={graph.nodes[credited_id].get('primary_role', 'performer')}",
                attribution_method="artist_default_role",
                validation_status="inferred_candidate",
                storage_rights="pending",
                evidence_type="itunes_catalog_association",
            )
    return {"new_songs": created_songs, "reused_songs": reused_songs, "contains_edges": len(tracks)}
