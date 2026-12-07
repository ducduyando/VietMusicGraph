"""Resumable artist-first discovery over source records."""

from __future__ import annotations

from vietmusicgraph.knowledge_graph.identifiers import genre_name
from vietmusicgraph.preprocessing.catalog import featured_names, release_kind
from vietmusicgraph.preprocessing.normalize import match_key


class DualSeedBFS:
    """Source-record round robin. A checkpoint stores each artist's next catalog stage."""

    def __init__(self, graph, registry, *, state=None, max_depth=1, max_songs_per_turn=25):
        self.graph, self.registry = graph, registry
        self.state = state or {
            "frontier": [],
            "visited_artist_ids": [],
            "queued_artist_ids": [],
            "work": {},
            "discovery_paths": [],
            "review": [],
            "coverage": {},
        }
        self.max_depth, self.max_songs_per_turn = max_depth, max_songs_per_turn

    def enqueue(self, artist_id, *, depth=0, source="seed", path=None):
        aid = str(artist_id)
        if (
            aid not in self.registry.by_id
            or aid in self.state["visited_artist_ids"]
            or aid in self.state["queued_artist_ids"]
        ):
            return False
        if depth > self.max_depth:
            return False
        self.state["frontier"].append(
            {
                "artist_id": aid,
                "depth": depth,
                "stage": "songs",
                "source": source,
                "path": path or ["itunes:artist:" + aid],
            }
        )
        self.state["queued_artist_ids"].append(aid)
        return True

    def _artist_node(self, aid, depth):
        seed = self.registry.by_id[aid]
        return self.graph.node(
            "Artist",
            "itunes:artist:" + aid,
            seed["name"],
            normalized_name=match_key(seed["name"]),
            aliases=seed.get("aliases", ""),
            itunes_artist_id=aid,
            wikidata_qid=seed.get("wikidata_qid", ""),
            primary_role=seed.get("primary_role", "performer"),
            secondary_roles=seed.get("secondary_roles", ""),
            role_mode="fixed",
            identity_status=seed.get("candidate_status", "identity_locked"),
            seed_source=seed.get("seed_id", "collaborator"),
            bfs_depth=depth,
            source_urls=["https://itunes.apple.com/lookup?id=" + aid],
        )

    def _genre(self, source_id, raw, source_url, record):
        name = genre_name(raw)
        if not name:
            return
        gid = "genre:" + match_key(name)
        self.graph.node(
            "Genre", gid, name, normalized_name=match_key(name), aliases=[], source_urls=[source_url]
        )
        self.graph.edge(
            source_id,
            "HAS_GENRE",
            gid,
            source_url=source_url,
            source_record=record,
            evidence="primaryGenreName=" + str(raw),
            attribution_method="itunes_entity_genre",
            validation_status="source_supported_candidate",
            storage_rights="pending",
        )

    def _song(self, record, *, depth, source_artist_id=None):
        tid = record.get("trackId")
        if not tid or record.get("wrapperType") != "track" or record.get("kind") != "song":
            return None
        sid = "itunes:song:" + str(tid)
        title = record.get("trackName") or sid
        url = record.get("trackViewUrl") or "https://itunes.apple.com/lookup?id=" + str(tid)
        version = (
            "remix"
            if "remix" in match_key(title)
            else "acoustic"
            if "acoustic" in match_key(title)
            else "single"
            if record.get("trackCount") == 1
            else "studio"
        )
        self.graph.node(
            "Song",
            sid,
            title,
            title=title,
            normalized_title=match_key(title),
            itunes_track_id=str(tid),
            isrc=record.get("isrc", ""),
            version=version,
            release_date=record.get("releaseDate", ""),
            duration_ms=record.get("trackTimeMillis"),
            bfs_depth=depth,
            source_urls=[url],
        )
        aid = str(record.get("artistId") or "")
        if aid in self.registry.by_id:
            artist = self._artist_node(aid, depth)
            self.graph.edge(
                artist["id"],
                "CATALOG_ASSOCIATION",
                sid,
                source_url=url,
                source_record=f"trackId={tid};artistId={aid}",
                evidence="iTunes track is listed under this catalog artist",
                attribution_method="itunes_catalog_listing",
                validation_status="catalog_discovery",
                storage_rights="pending",
            )
            role = "PRODUCED" if artist["primary_role"] == "producer" else "PERFORMED"
            self.graph.edge(
                artist["id"],
                role,
                sid,
                source_url=url,
                source_record=f"trackId={tid};artistId={aid}",
                evidence=f"iTunes track.artistId={aid}; default role={artist['primary_role']}",
                attribution_method="artist_default_role",
                validation_status="inferred_candidate",
                storage_rights="pending",
                evidence_type="itunes_catalog_association",
            )
        elif source_artist_id:
            self.state["review"].append(
                {"track_id": str(tid), "artist_id": aid, "reason": "track_artist_id_unresolved"}
            )
        self._genre(sid, record.get("primaryGenreName"), url, f"trackId={tid}")
        for name in featured_names(title):
            candidate = self.registry.resolve_name(name)
            if not candidate:
                continue
            featured_id = candidate["itunes_artist_id"]
            if featured_id == aid:
                continue
            # A title mention is a discovery candidate, not a reason to create
            # an uncrawled Artist beyond this run's depth gate.
            if depth + 1 > self.max_depth and "itunes:artist:" + featured_id not in self.graph.nodes:
                self.state["review"].append(
                    {
                        "track_id": str(tid),
                        "artist_id": featured_id,
                        "name": name,
                        "reason": "outside_max_depth",
                    }
                )
                continue
            artist = self._artist_node(featured_id, depth + 1)
            self.graph.edge(
                artist["id"],
                "FEATURED_ON",
                sid,
                source_url=url,
                source_record=f"trackId={tid};title={title}",
                evidence=f"Title contains featuring notation for {name}",
                attribution_method="title_featuring_parser",
                validation_status="inferred_candidate",
                storage_rights="pending",
                evidence_type="title_not_official_credit",
            )
            path = ["itunes:artist:" + aid, sid, artist["id"]]
            if self.enqueue(featured_id, depth=depth + 1, source="featured_title_candidate", path=path):
                self.state["discovery_paths"].append(path)
        return sid

    def _album(self, record, aid, depth, adapter):
        cid = record.get("collectionId")
        if not cid or release_kind(record) != "multi_track":
            return
        if str(record.get("artistId")) != aid:
            return
        try:
            records = adapter.lookup_album(cid, limit=200)
        except LookupError:
            self.state["review"].append(
                {"collection_id": str(cid), "artist_id": aid, "reason": "tracklist_source_record_unavailable"}
            )
            return
        tracks = list(
            {
                str(r["trackId"]): r
                for r in records
                if r.get("wrapperType") == "track"
                and r.get("kind") == "song"
                and r.get("trackId")
                and str(r.get("collectionId")) == str(cid)
            }.values()
        )
        if release_kind(record, tracks) != "multi_track":
            return
        album_id = "itunes:album:" + str(cid)
        url = record.get("collectionViewUrl") or "https://itunes.apple.com/lookup?id=" + str(cid)
        album_type = "ep" if "- ep" in match_key(record.get("collectionName", "")) else "studio_album"
        self.graph.node(
            "Album",
            album_id,
            record.get("collectionName") or album_id,
            album_type=album_type,
            itunes_collection_id=str(cid),
            release_date=record.get("releaseDate", ""),
            declared_track_count=record.get("trackCount"),
            tracklist_returned_count=len(tracks),
            tracklist_complete=bool(record.get("trackCount") and len(tracks) == int(record["trackCount"])),
            source_urls=[url],
        )
        artist = self._artist_node(aid, depth)
        self.graph.edge(
            artist["id"],
            "RELEASED",
            album_id,
            source_url=url,
            source_record=f"collectionId={cid};artistId={aid}",
            evidence="iTunes collection artistId matches locked Artist ID",
            attribution_method="itunes_release_artist",
            validation_status="source_supported_candidate",
            storage_rights="pending",
        )
        self._genre(album_id, record.get("primaryGenreName"), url, f"collectionId={cid}")
        for record_track in tracks:
            sid = self._song(record_track, depth=depth, source_artist_id=aid)
            if sid:
                self.graph.edge(
                    album_id,
                    "CONTAINS",
                    sid,
                    source_url=url,
                    source_record=f"collectionId={cid};trackId={record_track['trackId']}",
                    evidence="Track in explicit iTunes album lookup tracklist",
                    attribution_method="itunes_tracklist",
                    validation_status="source_supported_candidate",
                    storage_rights="pending",
                )
        return len(tracks)

    def step(self, adapter):
        if not self.state["frontier"]:
            return False
        # Seed first, then competition Artist, then shallower collaborators.
        priority = {"seed": 0, "competition": 1}
        self.state["frontier"].sort(key=lambda x: (priority.get(x["source"], 2), x["depth"]))
        item = self.state["frontier"].pop(0)
        aid, depth = item["artist_id"], item["depth"]
        if getattr(adapter, "is_replay", False) and item["stage"] == "songs" and aid not in adapter.work:
            # A missing replay record does not establish an empty catalog and
            # must not enter visited_artist_ids or become crawled-complete.
            self.state["queued_artist_ids"].remove(aid)
            self.state["coverage"][aid] = {
                "crawl_status": "source_checkpoint_missing",
                "artist_crawled": False,
            }
            self.state["review"].append({"artist_id": aid, "reason": "source_checkpoint_missing"})
            return True
        self._artist_node(aid, depth)
        work = self.state["work"].setdefault(
            aid, {"songs": [], "albums": [], "song_offset": 0, "album_offset": 0, "collections_processed": 0}
        )
        if item["stage"] == "songs":
            records = adapter.lookup_artist_songs(aid, limit=200)
            work["songs"] = [
                r
                for r in records
                if r.get("wrapperType") == "track"
                and r.get("kind") == "song"
                and str(r.get("artistId")) == aid
            ]
            work["song_lookup_returned"] = len(records)
            work["song_limit_hit"] = len(records) >= 200 or bool(
                getattr(adapter, "work", {}).get(aid, {}).get("song_limit_hit")
            )
            item["stage"] = "albums"
        elif item["stage"] == "albums":
            records = adapter.lookup_artist_albums(aid, limit=200)
            work["albums"] = [
                r
                for r in records
                if r.get("wrapperType") == "collection"
                and str(r.get("artistId")) == aid
                and release_kind(r) == "multi_track"
            ]
            work["album_lookup_returned"] = len(records)
            work["album_limit_hit"] = len(records) >= 200 or bool(
                getattr(adapter, "work", {}).get(aid, {}).get("album_limit_hit")
            )
            item["stage"] = "materialize"
        else:
            for record in work["songs"][work["song_offset"] : work["song_offset"] + self.max_songs_per_turn]:
                self._song(record, depth=depth, source_artist_id=aid)
                work["song_offset"] += 1
            if work["album_offset"] < len(work["albums"]):
                record = work["albums"][work["album_offset"]]
                self._album(record, aid, depth, adapter)
                work["album_offset"] += 1
                work["collections_processed"] += 1
            if work["song_offset"] >= len(work["songs"]) and work["album_offset"] >= len(work["albums"]):
                self.state["visited_artist_ids"].append(aid)
                self.state["queued_artist_ids"].remove(aid)
                self.state["coverage"][aid] = {
                    "song_lookup_returned": work.get("song_lookup_returned", 0),
                    "album_lookup_returned": work.get("album_lookup_returned", 0),
                    "unique_song_count": len({r.get("trackId") for r in work["songs"]}),
                    "collections_processed": work["collections_processed"],
                    "lookup_limit_hit": work.get("song_limit_hit", False)
                    or work.get("album_limit_hit", False),
                    "crawl_status": "source_checkpoint_missing"
                    if getattr(adapter, "is_replay", False) and aid not in adapter.work
                    else "potentially_truncated"
                    if work.get("song_limit_hit") or work.get("album_limit_hit")
                    else "lookup_completed_not_full_discography_guarantee",
                }
                return True
        self.state["frontier"].append(item)
        return True
