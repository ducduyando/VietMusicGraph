"""Reconcile existing music paths and source-scoped Rap Viet team tables.

This module never reads old graph snapshots as a source of new facts. Its only
new competition facts come from the retained MediaWiki revision.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict

from bs4 import BeautifulSoup

from vietmusicgraph.ingestion.adapters.competition_tables import _table_grid
from vietmusicgraph.knowledge_graph.identifiers import stable_id
from vietmusicgraph.preprocessing.normalize import match_key


def album_audit(graph, source_records=()):
    """Audit materialized albums against graph edges and exact source IDs."""
    releases = defaultdict(list)
    contains = defaultdict(set)
    for edge in graph.edges.values():
        if edge["relation"] == "RELEASED":
            releases[edge["target"]].append(edge["source"])
        elif edge["relation"] == "CONTAINS":
            contains[edge["source"]].add(edge["target"])
    tracks = defaultdict(set)
    album_meta = {}
    for record in source_records:
        cid = str(record.get("collectionId") or "")
        if not cid:
            continue
        if record.get("wrapperType") == "collection":
            album_meta[cid] = record
        elif record.get("wrapperType") == "track" and record.get("kind") == "song" and record.get("trackId"):
            tracks[cid].add("itunes:song:" + str(record["trackId"]))
    rows = []
    missing = []
    for album in (n for n in graph.nodes.values() if n["type"] == "Album"):
        aid = album["id"]
        cid = str(album.get("itunes_collection_id") or "")
        expected = int(album.get("declared_track_count") or 0)
        known = tracks[cid] if cid else set()
        absent = sorted(sid for sid in known if sid in graph.nodes and sid not in contains[aid])
        unresolved = sorted(sid for sid in known if sid not in graph.nodes)
        record = album_meta.get(cid, {})
        artist_id = str(record.get("artistId") or "")
        resolved_artist = (
            "itunes:artist:" + artist_id if artist_id and "itunes:artist:" + artist_id in graph.nodes else ""
        )
        commercial = album.get("album_type") != "competition_stage"
        row = {
            "album_id": aid,
            "album_name": album["name"],
            "album_type": album.get("album_type", ""),
            "collection_id": cid,
            "declared_track_count": expected,
            "contains_count": len(contains[aid]),
            "source_track_count": len(known),
            "missing_contains_count": len(absent),
            "source_tracks_without_song_node": len(unresolved),
            "released_count": len(releases[aid]),
            "album_artist_id": artist_id,
            "resolved_artist_id": resolved_artist,
            "missing_released": commercial and not releases[aid],
            "missing_contains": not contains[aid],
            "tracklist_shortfall": max(0, expected - len(contains[aid])) if commercial else 0,
            "endpoint_id_mismatch": bool(cid and aid != "itunes:album:" + cid),
        }
        rows.append(row)
        for sid in absent:
            missing.append(
                {
                    "source": aid,
                    "relation": "CONTAINS",
                    "target": sid,
                    "reason": "exact_source_track_collection_id_without_edge",
                    "collection_id": cid,
                }
            )
        if row["missing_released"]:
            missing.append(
                {
                    "source": resolved_artist,
                    "relation": "RELEASED",
                    "target": aid,
                    "reason": "missing_album_artist_edge" if resolved_artist else "album_artist_unresolved",
                    "collection_id": cid,
                }
            )
    return rows, missing, album_meta, tracks


def backfill_album_edges(graph, audit_rows, album_meta, tracks):
    """Only exact source collection/track IDs and resolved Artist IDs yield edges."""
    added = Counter()
    for row in audit_rows:
        if row["album_type"] == "competition_stage" or not row["collection_id"]:
            continue
        cid, aid = row["collection_id"], row["album_id"]
        record = album_meta.get(cid, {})
        url = record.get("collectionViewUrl") or "https://itunes.apple.com/lookup?id=" + cid
        if row["missing_released"] and row["resolved_artist_id"]:
            graph.edge(
                row["resolved_artist_id"],
                "RELEASED",
                aid,
                source_url=url,
                source_record=f"collectionId={cid};artistId={record['artistId']}",
                evidence="Exact collection artistId resolves to existing Artist node",
                attribution_method="itunes_release_artist_reconciliation",
                validation_status="source_supported_candidate",
                storage_rights="pending",
            )
            added["RELEASED"] += 1
        existing = {
            e["target"] for e in graph.edges.values() if e["source"] == aid and e["relation"] == "CONTAINS"
        }
        for sid in sorted(tracks.get(cid, set()) - existing):
            if sid not in graph.nodes:
                continue
            graph.edge(
                aid,
                "CONTAINS",
                sid,
                source_url=url,
                source_record=f"collectionId={cid};trackId={sid.rsplit(':', 1)[-1]}",
                evidence="Source track.collectionId exactly matches materialized Album collectionId",
                attribution_method="source_collection_id_reconciliation",
                validation_status="source_supported_candidate",
                storage_rights="pending",
            )
            added["CONTAINS"] += 1
    return dict(added)


def _team(graph, competition_id, coach):
    expected = stable_id("competition:team", competition_id, coach["id"])
    return graph.nodes.get(expected)


def _has_edge(graph, source, relation, target, competition_id):
    return any(
        e["source"] == source
        and e["relation"] == relation
        and e["target"] == target
        and e.get("competition_id") == competition_id
        for e in graph.edges.values()
    )


def _mark_membership_role(graph, source, target, competition_id, role):
    for edge in graph.edges.values():
        if (
            edge["relation"] == "AFFILIATED_WITH"
            and edge["source"] == source
            and edge["target"] == target
            and edge.get("competition_id") == competition_id
        ):
            edge.setdefault("membership_role", role)


def reconcile_rap_teams(graph, page, *, allow_source_scoped=True):
    """Read explicit coach columns in each season's 'Vòng chinh phục' table.

    Names without a page ID are scoped to the MediaWiki page and season; they
    are never silently merged with a global iTunes/Wikidata identity. Repeated
    unlinked names in later seasons are sent to review instead of duplicated.
    """
    soup = BeautifulSoup(page.html, "html.parser")
    stats = Counter()
    review = []
    seen_unlinked = {}
    for table_no, table in enumerate(soup.find_all("table"), 1):
        heading = table.find_previous("h3")
        season_match = (
            re.fullmatch(r"Mùa\s*([1-4])", heading.get_text(" ", strip=True), re.IGNORECASE)
            if heading
            else None
        )
        if not season_match:
            continue
        season = int(season_match.group(1))
        cid = {
            int(n["season"]): n["id"]
            for n in graph.nodes.values()
            if n["type"] == "Competition" and n.get("series_name") == "Rap Việt"
        }.get(season)
        if not cid:
            continue
        grid = list(_table_grid(table))
        header = next(
            (
                (ri, row)
                for ri, row in grid
                if sum(
                    "đội " in match_key(cell[0].get_text(" ", strip=True))
                    for col, cell in row.items()
                    if col >= 2 and cell[1] == ri
                )
                >= 3
            ),
            None,
        )
        if not header:
            continue
        header_row, header_cells = header
        intake = next(
            (
                (ri, row)
                for ri, row in grid
                if ri > header_row
                and 0 in row
                and match_key(row[0][0].get_text(" ", strip=True)) == "vòng chinh phục"
            ),
            None,
        )
        if not intake:
            continue
        row_no, row = intake
        for col in sorted(c for c in header_cells if c >= 2):
            label = header_cells[col][0].get_text(" ", strip=True)
            coach_name = re.sub(r"^Đội\s+", "", label, flags=re.IGNORECASE).strip()
            matches = [
                graph.nodes[e["source"]]
                for e in graph.edges.values()
                if e["relation"] == "COACH_IN"
                and e["target"] == cid
                and match_key(graph.nodes[e["source"]]["name"]) == match_key(coach_name)
            ]
            coach = matches[0] if len(matches) == 1 else None
            if not coach and allow_source_scoped:
                coach = graph.node(
                    "Artist",
                    stable_id("wikipedia:scoped-coach", page.pageid, season, match_key(coach_name)),
                    coach_name,
                    normalized_name=match_key(coach_name),
                    aliases="",
                    itunes_artist_id="",
                    primary_role="performer",
                    role_mode="fixed",
                    identity_status="source_scoped_wikipedia_table_candidate",
                    seed_source="competition",
                    source_urls=[page.source_url],
                )
                stats["new_coaches_source_scoped"] += 1
            if not coach:
                review.append(
                    {
                        "season": season,
                        "team": label,
                        "name": coach_name,
                        "reason": "coach_identity_unresolved",
                        "source_url": page.source_url,
                    }
                )
                continue
            source_record = f"pageid:{page.pageid}:revid:{page.revid}:table:{table_no}:row:{row_no}:col:{col}"
            common = dict(
                source_url=page.source_url,
                source_record=source_record,
                attribution_method="wikipedia_structured_team_table",
                validation_status="source_supported_candidate",
                storage_rights="CC-BY-SA_attribution_required",
                competition_id=cid,
                season=season,
                stage_scope="Vòng chinh phục",
            )
            if not _has_edge(graph, coach["id"], "COACH_IN", cid, cid):
                graph.edge(
                    coach["id"],
                    "COACH_IN",
                    cid,
                    evidence=f"{label} is explicit coach column in season {season} team table",
                    **common,
                )
                stats["COACH_IN"] += 1
            team = _team(graph, cid, coach)
            if not team:
                team_id = stable_id("competition:team", cid, coach["id"])
                team = graph.node(
                    "Collective",
                    team_id,
                    label,
                    collective_type="coach_team",
                    competition_id=cid,
                    season=season,
                    stage_scope="Vòng chinh phục",
                    coach_id=coach["id"],
                    source_urls=[page.source_url],
                )
                stats["new_teams"] += 1
            if not _has_edge(graph, coach["id"], "AFFILIATED_WITH", team["id"], cid):
                graph.edge(
                    coach["id"],
                    "AFFILIATED_WITH",
                    team["id"],
                    evidence=f"{label} is explicit coach column in season {season} team table",
                    membership_role="coach",
                    **common,
                )
                stats["coach_memberships"] += 1
            else:
                _mark_membership_role(graph, coach["id"], team["id"], cid, "coach")
            cell = row.get(col, (None,))[0]
            if cell is None:
                continue
            links = {
                match_key(a.get_text(" ", strip=True)): a.get("title")
                for a in cell.find_all("a")
                if a.get("title")
            }
            names = [x.strip() for x in cell.get_text(" ", strip=True).split(",") if x.strip()]
            for name in names:
                if len(name) > 70 or "(" in name:
                    review.append(
                        {
                            "season": season,
                            "team": label,
                            "name": name,
                            "reason": "compound_or_ambiguous_name",
                            "source_url": page.source_url,
                        }
                    )
                    continue
                artist = None
                title = links.get(match_key(name))
                if not artist and title:
                    wiki_url = "https://vi.wikipedia.org/wiki/" + title.replace(" ", "_")
                    existing = [
                        n
                        for n in graph.nodes.values()
                        if n["type"] == "Artist" and n.get("wikipedia_url") == wiki_url
                    ]
                    artist = existing[0] if len(existing) == 1 else None
                    if not artist:
                        artist = graph.node(
                            "Artist",
                            "wikipedia:artist:" + stable_id("page", title).split(":")[-1],
                            name,
                            normalized_name=match_key(name),
                            aliases="",
                            itunes_artist_id="",
                            primary_role="performer",
                            role_mode="fixed",
                            identity_status="wikipedia_linked_candidate",
                            seed_source="competition",
                            wikipedia_url=wiki_url,
                            source_urls=[page.source_url],
                        )
                        stats["new_artists_linked_page"] += 1
                if not artist and allow_source_scoped:
                    key = match_key(name)
                    if key in seen_unlinked:
                        review.append(
                            {
                                "season": season,
                                "team": label,
                                "name": name,
                                "reason": "unlinked_name_repeats_across_teams_or_seasons",
                                "source_url": page.source_url,
                            }
                        )
                        continue
                    artist = graph.node(
                        "Artist",
                        stable_id("wikipedia:scoped-artist", page.pageid, season, key),
                        name,
                        normalized_name=key,
                        aliases="",
                        itunes_artist_id="",
                        primary_role="performer",
                        role_mode="fixed",
                        identity_status="source_scoped_wikipedia_table_candidate",
                        seed_source="competition",
                        source_urls=[page.source_url],
                    )
                    seen_unlinked[key] = artist["id"]
                    stats["new_artists_source_scoped"] += 1
                if not artist:
                    review.append(
                        {
                            "season": season,
                            "team": label,
                            "name": name,
                            "reason": "identity_unresolved",
                            "source_url": page.source_url,
                        }
                    )
                    continue
                evidence = f"{name} appears in {label} column in season {season} Vòng chinh phục row"
                if not _has_edge(graph, artist["id"], "CONTESTANT_IN", cid, cid):
                    graph.edge(
                        artist["id"],
                        "CONTESTANT_IN",
                        cid,
                        evidence=evidence,
                        membership_role="contestant",
                        **common,
                    )
                    stats["CONTESTANT_IN"] += 1
                if not _has_edge(graph, artist["id"], "AFFILIATED_WITH", team["id"], cid):
                    graph.edge(
                        artist["id"],
                        "AFFILIATED_WITH",
                        team["id"],
                        evidence=evidence,
                        membership_role="contestant",
                        **common,
                    )
                    stats["AFFILIATED_WITH"] += 1
                else:
                    _mark_membership_role(graph, artist["id"], team["id"], cid, "contestant")
                if not _has_edge(graph, artist["id"], "COACHED_BY", coach["id"], cid):
                    graph.edge(
                        artist["id"],
                        "COACHED_BY",
                        coach["id"],
                        evidence=evidence,
                        membership_role="contestant",
                        **common,
                    )
                    stats["COACHED_BY"] += 1
                stats["members_resolved"] += 1
    return dict(stats), review
