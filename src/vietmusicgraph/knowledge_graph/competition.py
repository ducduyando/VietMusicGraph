"""Conservative competition extraction from cached or live MediaWiki revisions."""

from __future__ import annotations

import re

from bs4 import BeautifulSoup

from vietmusicgraph.ingestion.adapters.competition_tables import (
    Season,
    _table_grid,
    parse_rap_overview,
    parse_sayhi_season,
)
from vietmusicgraph.knowledge_graph.identifiers import stable_id
from vietmusicgraph.preprocessing.normalize import accentless_candidate_key, match_key

RAP_QIDS = {1: "Q101244687", 2: "Q108889865", 3: "Q118630626", 4: "Q128980691"}
SAYHI_QID = "Q126485633"


def seasons_from_seeds(rows):
    seasons = []
    for row in rows:
        if str(row.get("enabled", "true")).lower() not in {"1", "true", "yes"}:
            continue
        name, number = row["series_name"], int(row["season"])
        qid = row["wikidata_qid"]
        seasons.append(
            Season(
                qid,
                name,
                number,
                int(row["year"]) if row.get("year") else None,
                f"{name} mùa {number}",
                None,
                [],
                0,
            )
        )
    return seasons


def _competition_node(graph, season, source_url):
    return graph.node(
        "Competition",
        season.id,
        season.title,
        series_name=season.series_name,
        season=season.season,
        year=season.year,
        wikidata_qid=season.qid,
        wikipedia_url=source_url,
        source_urls=[source_url],
    )


def _artist(graph, registry, name, title, url):
    wiki_url = "https://vi.wikipedia.org/wiki/" + title.replace(" ", "_") if title else ""
    candidate = registry.by_wikipedia_url(wiki_url)
    if candidate:
        aid = candidate["itunes_artist_id"]
        return graph.node(
            "Artist",
            "itunes:artist:" + aid,
            candidate["name"],
            normalized_name=match_key(candidate["name"]),
            aliases=candidate.get("aliases", ""),
            itunes_artist_id=aid,
            primary_role=candidate.get("primary_role", "performer"),
            secondary_roles=candidate.get("secondary_roles", ""),
            role_mode="fixed",
            identity_status=candidate.get("candidate_status", "auto_resolved"),
            seed_source=candidate.get("seed_id", "competition"),
            source_urls=[url],
        )
    if not title or any(marker in match_key(title) for marker in ("(ban nhạc)", "(nhóm nhạc)", "(band)")):
        return None
    aid = "wikipedia:artist:" + stable_id("page", title).split(":")[-1]
    return graph.node(
        "Artist",
        aid,
        name,
        normalized_name=match_key(name),
        aliases="",
        itunes_artist_id="",
        primary_role="performer",
        secondary_roles="",
        role_mode="fixed",
        identity_status="wikipedia_page_candidate",
        seed_source="competition",
        wikipedia_url=wiki_url,
        source_urls=[url],
    )


def add_competition_facts(graph, registry, seasons, rap_page=None, sayhi_page=None):
    facts = []
    for season in seasons:
        url = (
            rap_page.source_url
            if season.series_name == "Rap Việt" and rap_page
            else (sayhi_page.source_url if sayhi_page else "https://www.wikidata.org/wiki/" + season.qid)
        )
        _competition_node(graph, season, url)
    if rap_page:
        facts.extend(parse_rap_overview(rap_page, seasons))
    if sayhi_page:
        for season in seasons:
            if season.series_name == "Anh Trai Say Hi":
                facts.extend(parse_sayhi_season(sayhi_page, season))
    accepted = 0
    for fact in facts:
        person = _artist(
            graph, registry, fact["artist_name"], fact.get("artist_wikipedia_title"), fact["source_url"]
        )
        if not person:
            continue
        cid = fact["competition_id"]
        if cid not in graph.nodes:
            continue
        base = dict(
            source_url=fact["source_url"],
            source_record=fact["source_record"],
            evidence=fact["evidence"],
            attribution_method="wikipedia_structured_table",
            validation_status="source_supported_candidate",
            storage_rights="CC-BY-SA_attribution_required",
            competition_id=cid,
            season=fact["season"],
        )
        relation = fact["relation"]
        if relation == "COACHED_BY":
            coach = _artist(
                graph, registry, fact.get("coach_name"), fact.get("coach_wikipedia_title"), fact["source_url"]
            )
            if not coach:
                continue
            graph.edge(person["id"], "COACHED_BY", coach["id"], **base)
            team_id = stable_id("competition:team", cid, coach["id"])
            graph.node(
                "Collective",
                team_id,
                "Team " + coach["name"],
                collective_type="coach_team",
                competition_id=cid,
                season=fact["season"],
                stage_scope="season",
                coach_id=coach["id"],
                source_urls=[fact["source_url"]],
            )
            graph.edge(person["id"], "AFFILIATED_WITH", team_id, **{**base, "stage_scope": "season"})
            accepted += 2
        elif relation in {"CONTESTANT_IN", "COACH_IN", "JUDGE_IN"}:
            graph.edge(person["id"], relation, cid, **base)
            accepted += 1
    return {"facts_parsed": len(facts), "relationships_added_attempted": accepted}


def _member_names(cell):
    # Hyperlinks identify individual people. Plain text is accepted only when
    # a whole cell uniquely resolves to a locked iTunes identity.
    links = []
    for a in cell.find_all("a", href=re.compile(r"^/wiki/")):
        name = a.get_text(" ", strip=True)
        title = a.get("title")
        if name and title and len(name) < 80:
            links.append((name, title))
    if links:
        return list(dict.fromkeys(links))
    text = cell.get_text(" ", strip=True)
    return [(text, None)] if text and len(text) < 80 else []


def add_sayhi_stages(graph, registry, page, season):
    """Only a table with explicit song and member columns yields a live Song."""
    soup = BeautifulSoup(page.html, "html.parser")
    stats = {"stages": 0, "songs": 0, "lineup_edges": 0, "rejected_rows": 0}
    for table_index, table in enumerate(soup.find_all("table"), 1):
        heading = table.find_previous("h3")
        if not heading:
            continue
        match = re.search(r"Live Stage\s*(\d+)", heading.get_text(" ", strip=True), re.IGNORECASE)
        if not match:
            continue
        order = int(match.group(1))
        rows = list(_table_grid(table))
        header = None
        for row_index, row in rows:
            labels = {
                i: accentless_candidate_key(cell[0].get_text(" ", strip=True))
                for i, cell in row.items()
                if cell[1] == row_index
            }
            song_col = next((i for i, label in labels.items() if "bai hat bieu dien" in label), None)
            member_col = next((i for i, label in labels.items() if label in {"thanh vien", "anh trai"}), None)
            if song_col is not None and member_col is not None:
                header = (
                    row_index,
                    song_col,
                    member_col,
                    next((i for i, label in labels.items() if label in {"doi", "lien quan"}), None),
                )
                break
        if not header:
            continue
        album_id = f"competition:stage:{season.qid}:{order}"
        if album_id not in graph.nodes:
            stats["stages"] += 1
        graph.node(
            "Album",
            album_id,
            f"Live Stage {order} — {season.title}",
            album_type="competition_stage",
            competition_id=season.id,
            season=season.season,
            stage_name=f"Live Stage {order}",
            stage_order=order,
            source_urls=[page.source_url],
        )
        graph.edge(
            album_id,
            "STAGE_OF",
            season.id,
            source_url=page.source_url,
            source_record=f"pageid:{page.pageid}:revid:{page.revid}:stage:{order}",
            evidence=f"Live Stage {order} section contains a performance table",
            attribution_method="wikipedia_stage_heading",
            validation_status="source_supported_candidate",
            storage_rights="CC-BY-SA_attribution_required",
            competition_id=season.id,
            season=season.season,
            stage_order=order,
        )
        header_row, song_col, member_col, team_col = header
        for row_index, row in rows:
            if row_index <= header_row or song_col not in row or member_col not in row:
                continue
            song_cell = row[song_col][0]
            raw = song_cell.get_text(" ", strip=True)
            title_match = re.search(r'["“]([^"”]{2,100})["”]', raw)
            if not title_match:
                stats["rejected_rows"] += 1
                continue
            title = title_match.group(1).strip()
            sid = stable_id("competition:live-song", season.id, order, title)
            if sid not in graph.nodes:
                stats["songs"] += 1
            graph.node(
                "Song",
                sid,
                title,
                title=title,
                normalized_title=match_key(title),
                itunes_track_id="",
                version="competition_live",
                competition_id=season.id,
                stage_id=album_id,
                source_urls=[page.source_url],
            )
            source_record = f"pageid:{page.pageid}:revid:{page.revid}:table:{table_index}:row:{row_index}"
            common = dict(
                source_url=page.source_url,
                source_record=source_record,
                attribution_method="wikipedia_structured_lineup",
                validation_status="source_supported_candidate",
                storage_rights="CC-BY-SA_attribution_required",
                competition_id=season.id,
                season=season.season,
                stage_order=order,
                stage_scope=f"Live Stage {order}",
            )
            graph.edge(
                album_id, "CONTAINS", sid, evidence=f"{title} listed in Live Stage {order} table", **common
            )
            member_cell = row[member_col][0]
            for name, wiki_title in _member_names(member_cell):
                artist = _artist(graph, registry, name, wiki_title, page.source_url)
                if not artist:
                    stats["rejected_rows"] += 1
                    continue
                graph.edge(
                    artist["id"],
                    "PERFORMED",
                    sid,
                    evidence=f"{name} in performer column for {title}",
                    **common,
                )
                stats["lineup_edges"] += 1
                if team_col is not None and team_col in row:
                    team_label = row[team_col][0].get_text(" ", strip=True)
                    if team_label and len(team_label) < 70:
                        team_id = stable_id("competition:team", season.id, order, team_label)
                        graph.node(
                            "Collective",
                            team_id,
                            team_label,
                            collective_type="performance_team",
                            competition_id=season.id,
                            season=season.season,
                            stage_scope=f"Live Stage {order}",
                            source_urls=[page.source_url],
                        )
                        graph.edge(
                            artist["id"],
                            "AFFILIATED_WITH",
                            team_id,
                            evidence=f"{name} listed under {team_label} in stage table",
                            **common,
                        )
    return stats
