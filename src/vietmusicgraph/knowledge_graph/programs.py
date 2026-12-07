"""Materialize program-scoped Wikipedia table facts without name-only merges."""

from __future__ import annotations

from collections import Counter

from vietmusicgraph.knowledge_graph.identifiers import stable_id
from vietmusicgraph.preprocessing.normalize import match_key


def _artist(graph, registry, person, review):
    name, title = person["name"].strip(), person.get("wiki_title", "").strip()
    if not name:
        return None
    if not title:
        review.append(
            {
                "name": name,
                "reason": "unlinked_name_not_identity_resolved",
                "source_url": person["source_url"],
                "source_record": person["source_record"],
            }
        )
        return None
    if any(marker in match_key(title) for marker in ("(ban nhạc)", "(nhóm nhạc)", "(band)")):
        review.append(
            {
                "name": name,
                "wiki_title": title,
                "reason": "linked_page_is_collective_not_person",
                "source_url": person["source_url"],
                "source_record": person["source_record"],
            }
        )
        return None
    lang = "en" if "en.wikipedia.org" in person["source_url"] else "vi"
    wiki_url = f"https://{lang}.wikipedia.org/wiki/" + title.replace(" ", "_")
    locked = registry.by_wikipedia_url(wiki_url)
    if locked:
        return graph.node(
            "Artist",
            "itunes:artist:" + locked["itunes_artist_id"],
            locked["name"],
            itunes_artist_id=locked["itunes_artist_id"],
            aliases=locked.get("aliases", ""),
            wikipedia_url=wiki_url,
            identity_status=locked["candidate_status"],
            source_urls=[person["source_url"]],
        )["id"]
    matching = [
        n for n in graph.nodes.values() if n["type"] == "Artist" and n.get("wikipedia_url") == wiki_url
    ]
    if len(matching) == 1:
        return matching[0]["id"]
    same_name = [
        n for n in graph.nodes.values() if n["type"] == "Artist" and match_key(n["name"]) == match_key(name)
    ]
    if same_name:
        review.append(
            {
                "name": name,
                "wiki_title": title,
                "reason": "existing_same_name_needs_cross_source_resolution",
                "source_url": person["source_url"],
                "source_record": person["source_record"],
            }
        )
        return None
    aid = "wikipedia:artist:" + stable_id("page", title if lang == "vi" else wiki_url).split(":")[-1]
    graph.node(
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
        source_urls=[person["source_url"]],
    )
    return aid


def add_program_candidates(graph, registry, seed, extracted):
    """Return counts and review; do not create a season with no resolved facts."""
    review, stats = [], Counter()
    existing_seasons = [
        n
        for n in graph.nodes.values()
        if n["type"] == "Competition"
        and match_key(n.get("series_name", "")) == match_key(seed["series_name"])
        and str(n.get("season")) == str(seed["season"])
    ]
    if len(existing_seasons) > 1:
        raise ValueError("Duplicate competition season in baseline")
    cid = (
        existing_seasons[0]["id"]
        if existing_seasons
        else stable_id("competition:season", seed["series_name"], seed["season"])
    )
    people = []
    for candidate in extracted["cast"]:
        person = _artist(graph, registry, candidate, review)
        if person:
            people.append((person, candidate))
    staged = []
    for candidate in extracted["performances"]:
        resolved = []
        for raw in candidate["performers"]:
            person = _artist(
                graph,
                registry,
                {**raw, "source_url": candidate["source_url"], "source_record": candidate["source_record"]},
                review,
            )
            if person:
                resolved.append(person)
        if resolved:
            staged.append((candidate, list(dict.fromkeys(resolved))))
    if not people and not staged:
        return dict(stats), review, "no_identity_resolved_from_source"
    graph.node(
        "Competition",
        cid,
        f"{seed['series_name']} mùa {seed['season']}",
        series_name=seed["series_name"],
        season=int(seed["season"]),
        year=int(seed["year"]),
        wikipedia_url=seed["source_url"],
        source_pageid=extracted["pageid"],
        source_revid=extracted["revid"],
        source_urls=[extracted["source_url"]],
    )
    for aid, candidate in people:
        graph.edge(
            aid,
            "CONTESTANT_IN",
            cid,
            source_url=candidate["source_url"],
            source_record=candidate["source_record"],
            evidence=candidate["evidence"],
            attribution_method="wikipedia_structured_cast_table",
            validation_status="source_supported_candidate",
            storage_rights="CC-BY-SA_attribution_required",
            competition_id=cid,
            season=int(seed["season"]),
        )
        stats["contestant_edges"] += 1
    for candidate, artist_ids in staged:
        stage_id = stable_id("competition:stage", cid, candidate["stage_name"])
        song_id = stable_id("competition:live-song", cid, candidate["stage_name"], candidate["song_title"])
        graph.node(
            "Album",
            stage_id,
            candidate["stage_name"] + " — " + seed["series_name"],
            album_type="competition_stage",
            competition_id=cid,
            season=int(seed["season"]),
            stage_name=candidate["stage_name"],
            stage_order=candidate["stage_order"],
            source_urls=[candidate["source_url"]],
        )
        graph.node(
            "Song",
            song_id,
            candidate["song_title"],
            title=candidate["song_title"],
            normalized_title=match_key(candidate["song_title"]),
            itunes_track_id="",
            version="competition_live",
            competition_id=cid,
            stage_id=stage_id,
            source_urls=[candidate["source_url"]],
        )
        common = dict(
            source_url=candidate["source_url"],
            source_record=candidate["source_record"],
            attribution_method="wikipedia_structured_stage_table",
            validation_status="source_supported_candidate",
            storage_rights="CC-BY-SA_attribution_required",
            competition_id=cid,
            season=int(seed["season"]),
            stage_scope=candidate["stage_name"],
            stage_order=candidate["stage_order"],
        )
        graph.edge(
            stage_id, "STAGE_OF", cid, evidence="Stage heading and performance table in season page", **common
        )
        graph.edge(stage_id, "CONTAINS", song_id, evidence=candidate["evidence"], **common)
        stats["stage_song_rows"] += 1
        for aid in artist_ids:
            graph.edge(aid, "PERFORMED", song_id, evidence=candidate["evidence"], **common)
            stats["performer_edges"] += 1
            team_name = candidate.get("team", "").strip()
            if team_name and match_key(team_name) not in {"doi", "team", "nha", "nhom"}:
                team_id = stable_id("competition:team", cid, candidate["stage_name"], team_name)
                graph.node(
                    "Collective",
                    team_id,
                    "Team " + team_name,
                    collective_type="stage_team",
                    competition_id=cid,
                    season=int(seed["season"]),
                    stage_scope=candidate["stage_name"],
                    source_urls=[candidate["source_url"]],
                )
                graph.edge(
                    aid,
                    "AFFILIATED_WITH",
                    team_id,
                    evidence=f"{aid} listed in {team_name} for {candidate['stage_name']}",
                    membership_role="performer",
                    **common,
                )
                stats["team_memberships"] += 1
    stats["competition_nodes"] = 1
    return dict(stats), review, "materialized_source_candidates"
