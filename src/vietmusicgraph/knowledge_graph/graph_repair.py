"""Source-bound partial Album recovery and scoped team display names."""

from collections import Counter, defaultdict

from vietmusicgraph.preprocessing.normalize import match_key


def source_index(records):
    albums, tracks = {}, defaultdict(dict)
    for record in records:
        cid = str(record.get("collectionId") or "")
        if not cid:
            continue
        if record.get("wrapperType") == "collection":
            albums[cid] = record
        elif record.get("wrapperType") == "track" and record.get("kind") == "song" and record.get("trackId"):
            tracks[cid][str(record["trackId"])] = record
    return albums, tracks


def recover_partial_albums(graph, registry_rows, records):
    """Create incomplete Albums only when source IDs, type and Artist agree.

    Existing Song IDs are reused. Missing tracks are recorded, never invented.
    """
    albums, tracks = source_index(records)
    audit = []
    added = Counter()
    for row in registry_rows:
        if row["recovery_status"] != "resolved_partial":
            continue
        cid = row["collection_id"]
        album = albums.get(cid)
        track_records = tracks.get(cid, {})
        status = "pending"
        reason = ""
        if not album:
            reason = "album_metadata_missing"
        elif str(album.get("collectionId")) != cid:
            reason = "collection_id_mismatch"
        elif album.get("collectionType") != "Album" or int(album.get("trackCount") or 0) <= 1:
            reason = "not_source_declared_multitrack_album"
        elif match_key(album.get("collectionName") or "").endswith("- single"):
            reason = "multitrack_single_title_needs_review"
        elif row.get("expected_artist_id") and str(album.get("artistId")) != row["expected_artist_id"]:
            reason = "artist_id_conflict"
        elif "itunes:artist:" + str(album.get("artistId")) not in graph.nodes:
            reason = "album_artist_identity_unresolved"
        elif not track_records:
            reason = "no_exact_collection_track_records"
        elif not any("itunes:song:" + tid in graph.nodes for tid in track_records):
            reason = "no_existing_song_node_for_source_tracks"
        elif len(track_records) >= int(album.get("trackCount")):
            reason = "not_partial_or_source_count_conflict"
        else:
            album_id = "itunes:album:" + cid
            if album_id in graph.nodes:
                reason = "already_materialized"
            else:
                source_url = album.get("collectionViewUrl") or "https://itunes.apple.com/lookup?id=" + cid
                title = album.get("collectionName") or row.get("title") or album_id
                kind = "ep" if match_key(title).endswith("- ep") else "studio_album"
                graph.node(
                    "Album",
                    album_id,
                    title,
                    album_type=kind,
                    itunes_collection_id=cid,
                    release_date=album.get("releaseDate", ""),
                    declared_track_count=int(album["trackCount"]),
                    tracklist_returned_count=len(track_records),
                    tracklist_complete=False,
                    collection_recovery_method="partial_exact_collection_id",
                    source_urls=[source_url],
                )
                artist_id = "itunes:artist:" + str(album["artistId"])
                common = dict(
                    source_url=source_url,
                    source_record=f"collectionId={cid};artistId={album['artistId']}",
                    storage_rights="pending",
                    validation_status="source_supported_candidate",
                )
                graph.edge(
                    artist_id,
                    "RELEASED",
                    album_id,
                    evidence="Source Album artistId matches existing Artist; tracklist is partial",
                    attribution_method="itunes_release_artist_partial",
                    **common,
                )
                added["RELEASED"] += 1
                added["Album"] += 1
                for tid, track in sorted(track_records.items()):
                    song_id = "itunes:song:" + tid
                    if song_id not in graph.nodes:
                        added["source_tracks_not_materialized"] += 1
                        continue
                    url = track.get("trackViewUrl") or source_url
                    graph.edge(
                        album_id,
                        "CONTAINS",
                        song_id,
                        source_url=url,
                        source_record=f"collectionId={cid};trackId={tid}",
                        evidence=f"Exact source track.collectionId={cid}; observed {len(track_records)} of declared {album['trackCount']} tracks",
                        attribution_method="itunes_partial_tracklist",
                        validation_status="source_supported_candidate",
                        storage_rights="pending",
                    )
                    added["CONTAINS"] += 1
                status = "materialized_partial"
        audit.append(
            {
                "collection_id": cid,
                "title": row.get("title", ""),
                "declared_track_count": int(album.get("trackCount") or 0) if album else 0,
                "observed_track_count": len(track_records),
                "status": status,
                "reason": reason,
                "album_id": "itunes:album:" + cid if status == "materialized_partial" else "",
                "source_url": (album or {}).get("collectionViewUrl") or row.get("source_url", ""),
            }
        )
    return audit, dict(added)


def normalize_team_names(graph):
    """Keep IDs and edges; make season/stage explicit in Neo4j's name caption."""
    changed = []
    for node in graph.nodes.values():
        if node["type"] != "Collective" or not node.get("competition_id"):
            continue
        competition = graph.nodes.get(node["competition_id"])
        if not competition:
            continue
        original = node["name"]
        base = original.strip()
        for prefix in ("Team ", "Đội "):
            if base.casefold().startswith(prefix.casefold()):
                base = base[len(prefix) :].strip()
                break
        scope = node.get("stage_scope") or ""
        suffix = f"{competition.get('series_name') or competition['name']} mùa {node.get('season') or competition.get('season')}"
        if node.get("collective_type") == "performance_team" and scope:
            suffix += " · " + scope
        canonical = f"Team {base} — {suffix}"
        if original != canonical:
            node.setdefault("source_label", original)
            node["name"] = canonical
            node["normalized_name"] = match_key(canonical)
            changed.append(
                {
                    "team_id": node["id"],
                    "before": original,
                    "after": canonical,
                    "competition_id": node["competition_id"],
                    "season": node.get("season", ""),
                    "stage_scope": scope,
                }
            )
    return changed


def uncontained_song_reasons(graph, records, registry_rows):
    _, track_index = source_index(records)
    by_tid = {tid: record for coll in track_index.values() for tid, record in coll.items()}
    registry = {r["collection_id"]: r for r in registry_rows}
    contained = {e["target"] for e in graph.edges.values() if e["relation"] == "CONTAINS"}
    counts = Counter()
    for node in graph.nodes.values():
        if node["type"] != "Song" or node["id"] in contained:
            continue
        tid = str(node.get("itunes_track_id") or "")
        record = by_tid.get(tid)
        if not record:
            reason = "live_or_source_song_without_collection_record"
        elif int(record.get("trackCount") or 0) == 1:
            reason = "one_track_single_song_only"
        else:
            cid = str(record.get("collectionId") or "")
            reason = "multi_" + registry.get(cid, {}).get("recovery_status", "collection_not_in_registry")
        counts[reason] += 1
    return dict(counts)
