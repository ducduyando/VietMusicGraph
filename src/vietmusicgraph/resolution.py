"""Custom seeds are valid inputs; cross-source identity matches require review."""
import csv
import json
from pathlib import Path
import re
from urllib.parse import urlparse, urlunparse
from uuid import uuid5, NAMESPACE_URL
from .identity import IdentityRegistry
from .models import Node
from .normalize import match_key

SOURCES = {"wikipedia", "wikidata", "apple_music", "itunes", "custom"}


def source_ids_for(node, source):
    """One canonical entity may own several explicitly reviewed source profiles."""
    values = list(node.properties.get("source_id_sets", {}).get(source, []))
    primary = node.properties.get("source_ids", {}).get(source)
    if primary:
        values.insert(0, primary)
    return list(dict.fromkeys(str(value) for value in values if value))


def select_itunes_profiles(artists, reviewed_ids=(), rejected_ids=(), strategy="first_result"):
    """User's default controls discovery only; never labels a match human-reviewed."""
    rejected = {str(v) for v in rejected_ids}
    reviewed = list(dict.fromkeys(str(v) for v in reviewed_ids if str(v) not in rejected))
    if reviewed:
        return reviewed, "reviewed_mapping"
    if strategy == "reviewed_only":
        return [], "no_reviewed_mapping"
    if strategy != "first_result":
        raise ValueError("Unknown profile selection strategy")
    for artist in artists:
        value = artist.get("artistId")
        if value is not None and str(value) not in rejected:
            return [str(value)], "first_result_unreviewed"
    return [], "no_artist_candidate"


def rank_itunes_candidates(seed, artists, songs=(), albums=(), verified_profile_ids=(), rejected_profile_ids=()):
    """Rank discovery suggestions; even first/exact-name results are not verified."""
    from collections import Counter
    names = {match_key(n) for n in [seed["name"], *seed.get("aliases", "").split("|")] if n.strip()}
    song_hits = Counter(str(r["artistId"]) for r in songs if r.get("artistId"))
    album_hits = Counter(str(r["artistId"]) for r in albums if r.get("artistId"))
    verified = {str(value) for value in verified_profile_ids}
    rejected = {str(value) for value in rejected_profile_ids}
    proposals = []
    seen = set()
    for index, artist in enumerate(artists, 1):
        value = artist.get("artistId")
        if value is None or str(value) in seen:
            continue
        profile_id = str(value)
        seen.add(profile_id)
        proposals.append({"artistId": profile_id, "artistName": artist.get("artistName", ""), "source_rank": index,
                          "exact_name_or_alias": match_key(artist.get("artistName", "")) in names,
                          "song_query_hits": song_hits[profile_id], "album_query_hits": album_hits[profile_id],
                          "status": "rejected_profile" if profile_id in rejected else "reviewed_profile" if profile_id in verified else "needs_review", "auto_verified": False})
    proposals.sort(key=lambda r: (r["status"] == "rejected_profile", r["status"] != "reviewed_profile", not r["exact_name_or_alias"],
                                  -(r["song_query_hits"] + r["album_query_hits"]), r["source_rank"]))
    return proposals


def normalized_url(value):
    parsed = urlparse(value.strip())
    if parsed.scheme not in {"https", "http"} or not parsed.hostname or parsed.username or parsed.password:
        return ""
    return urlunparse(("https", parsed.hostname.casefold(), parsed.path.rstrip("/"), "", "", ""))


def load_pilot_identities(seed_path, mapping_path, policy=None, allowed_sources=None):
    from .graph import read_csv
    seeds = read_csv(seed_path)
    registry = IdentityRegistry()
    registry.catalog_matches = {}  # Reviewed input IDs kept outside persisted KG mappings.
    registry.catalog_rejections = {}
    registry.catalog_owners = {}
    seen_seeds = set()
    for row in seeds:
        row["seed_id"] = row.get("seed_id") or row.get("local_id", "")
        if not row["seed_id"]:
            raise ValueError("Custom seed requires a stable local_id")
        row["entity_id"] = row.get("entity_id") or f"vmg:artist:{uuid5(NAMESPACE_URL, 'vietmusicgraph:seed:' + row['seed_id'])}"
        row["requires_manual_review"] = row.get("requires_manual_review", str(row.get("identity_status") == "ambiguous").lower())
        if row["seed_id"] in seen_seeds:
            raise ValueError("Duplicate seed ID")
        seen_seeds.add(row["seed_id"])
        if not row["entity_id"].startswith("vmg:artist:") or not row["name"].strip():
            raise ValueError("Custom seed requires a stored entity ID and name, not a Wikipedia ID")
        props = {"aliases": [a.strip() for a in row.get("aliases", "").split("|") if a.strip()],
                 "official_url": normalized_url(row.get("official_url", "")), "verification_status": "seed_only",
                 "ambiguous": row.get("requires_manual_review", "").lower() == "true", "storage_rights": "permitted",
                 "source_ids": {"custom": row["seed_id"]}, "usage_basis": "User supplied seed name; identity not independently verified"}
        node = Node(row["entity_id"], "Artist", row["name"], "custom", f"urn:vmg:seed:{row['seed_id']}", row["seed_id"], properties=props)
        registry.register(node, external_ids=[("custom", row["seed_id"])])
    grouped = {}
    for row in read_csv(mapping_path):
        if row["verification_status"] not in {"verified", "rejected"}:
            continue
        if allowed_sources is not None and row["source_system"] not in allowed_sources:
            raise ValueError("Verified mapping uses a source excluded from the current pipeline")
        if row["source_system"] not in SOURCES:
            raise ValueError("Mapping source outside experimental pipeline")
        if not row["reviewed_by"].strip() or not normalized_url(row["evidence_url"]):
            raise ValueError("Verified mapping needs reviewer and evidence URL")
        if row["verification_status"] == "rejected":
            if row["source_system"] != "itunes":
                raise ValueError("Rejected catalog profile must use the iTunes namespace")
            if row["entity_id"] not in registry.nodes:
                continue  # Global mapping can contain artists outside a custom seed subset.
            rejected = registry.catalog_rejections.setdefault(row["entity_id"], [])
            if row["source_id"] not in rejected:
                rejected.append(row["source_id"])
            continue
        if row["source_system"] == "wikidata" and not re.fullmatch(r"Q[1-9][0-9]*", row["source_id"]):
            raise ValueError("Invalid QID")
        if row["source_system"] == "wikipedia" and not row["source_id"].isdigit():
            raise ValueError("Invalid Wikipedia page ID")
        if row["source_system"] in {"itunes", "apple_music"} and not (policy and policy.permitted(row["source_system"], "kg_storage")):
            if row["entity_id"] not in registry.nodes:
                continue
            if row["node_type"] != "Artist":
                raise ValueError("Catalog-only profile bindings must refer to a configured Artist seed")
            if not row["source_id"].isdigit():
                raise ValueError("Catalog artist profile ID must be numeric")
            key = (row["source_system"], row["source_id"])
            if key in registry.catalog_owners and registry.catalog_owners[key] != row["entity_id"]:
                raise ValueError("One source profile cannot belong to two different artists")
            registry.catalog_owners[key] = row["entity_id"]
            values = registry.catalog_matches.setdefault(row["entity_id"], [])
            if row["source_id"] not in values:
                values.append(row["source_id"])
            continue
        grouped.setdefault(row["entity_id"], []).append(row)
    for entity_id, rows in grouped.items():
        first = rows[0]
        node = registry.nodes.get(entity_id)
        if node is None:
            node = Node(entity_id, first["node_type"], first["name"], first["source_system"], first["evidence_url"], first["source_id"],
                        properties={"storage_rights": "permitted", "source_ids": {}})
        elif first["source_system"] == "custom":
            node.source_url = first["evidence_url"]
        if any(r["node_type"] != node.node_type for r in rows):
            raise ValueError("Conflicting mapped node types")
        node.properties["verification_status"] = "human_verified"
        node.properties["identity_reviewers"] = sorted({r["reviewed_by"] for r in rows})
        node.properties["recording_identity_confirmed"] = any(r.get("recording_identity_confirmed", "").lower() == "true" for r in rows)
        node.properties["event_performance_confirmed"] = any(r.get("event_performance_confirmed", "").lower() == "true" for r in rows)
        titles, external = [], []
        for row in rows:
            source = row["source_system"]
            node.properties["source_ids"].setdefault(source, row["source_id"])
            values = node.properties.setdefault("source_id_sets", {}).setdefault(source, [])
            if row["source_id"] not in values:
                values.append(row["source_id"])
            external.append(("wikipedia:vi" if source == "wikipedia" else source, row["source_id"]))
            if row.get("wikipedia_title"):
                titles.append(row["wikipedia_title"])
                node.properties["wikipedia_title"] = row["wikipedia_title"]
            if row.get("official_url"):
                node.properties["official_url"] = normalized_url(row["official_url"])
        registry.register(node, wiki_titles=titles, external_ids=external)
    for entity_id, rejected in registry.catalog_rejections.items():
        accepted = registry.catalog_matches.get(entity_id, []) + source_ids_for(registry.nodes[entity_id], "itunes")
        if set(rejected) & set(accepted):
            raise ValueError("A profile cannot be both accepted and rejected for the same artist")
    return seeds, registry


def assess_match(seed, candidate, known_node=None, source="wikidata"):
    """Suggest only. Names/aliases, including exact matches, never auto-merge."""
    candidate_name = candidate.get("name", candidate.get("label", candidate.get("title", "")))
    aliases = [seed["name"]] + seed.get("aliases", "").split("|")
    same_name = match_key(candidate_name) in {match_key(a) for a in aliases if a}
    supplied_url = normalized_url(seed.get("official_url", ""))
    official_match = bool(supplied_url and supplied_url == normalized_url(candidate.get("official_url", "")))
    candidate_id = str(candidate.get("id", candidate.get("pageid", "")))
    exact_id = bool(known_node and candidate_id in source_ids_for(known_node, source))
    ambiguous = seed.get("requires_manual_review", "").lower() == "true"
    accepted = exact_id and known_node.properties.get("verification_status") == "human_verified"
    return {"status": "verified_mapping" if accepted else "manual_review_required" if ambiguous or same_name or official_match else "candidate_only",
            "normalized_name_match": same_name, "official_url_match": official_match, "source_id_match": exact_id,
            "confidence": 1.0 if accepted else 0.8 if official_match else 0.5 if same_name else 0.0,
            "confidence_is_probability": False, "auto_merge": False}
