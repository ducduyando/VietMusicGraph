"""Build a licensed evidence projection without modifying the research graph."""

from collections import Counter, defaultdict
from hashlib import sha256
from urllib.parse import parse_qs, urlsplit

from .contracts import DataRightsStatus
from .evidence import edge_evidence
from .neo4j import require_storage
from .schema import relationship_key


def open_source(url):
    parsed = urlsplit(url)
    host = parsed.hostname
    if parsed.scheme != "https":
        return None
    if host and host.endswith(".wikipedia.org"):
        return "wikipedia"
    if host in {"www.wikidata.org", "wikidata.org"}:
        return "wikidata"
    if host == "musicbrainz.org":
        return "musicbrainz"
    return None


def licensed_id(identifier):
    return "licensed:" + sha256(f"vmg-open-assertions:{identifier}".encode()).hexdigest()


def rights_projection(preview, policy):
    """Use only independently licensed assertions, identities and minimal provenance."""
    if preview.get("is_fixture"):
        require_storage(preview, policy)
    node_source = defaultdict(set)
    node_by_id = {node["id"]: node for node in preview["nodes"]}
    edges, outcomes = [], Counter()
    for node in preview["nodes"]:
        for url in node.get("source_urls") or ():
            if (source := open_source(url)) and policy.permitted(source, "kg_storage"):
                node_source[node["id"]].add(url)
    for edge in preview["edges"]:
        records = []
        failures = set()
        for original in edge_evidence(edge):
            url = original["source_url"]
            source = open_source(url)
            if not source or not policy.permitted(source, "kg_storage"):
                failures.add("no_licensed_source")
                continue
            if original["storage_rights"] not in {
                DataRightsStatus.PERMITTED,
                DataRightsStatus.ATTRIBUTION_REQUIRED,
            }:
                failures.add("licensed_source_record_still_pending")
                continue
            if original["validation_status"] not in {"source_supported_candidate", "human_verified"}:
                failures.add("no_explicit_source_assertion")
                continue
            revision = original.get("source_revision") or parse_qs(urlsplit(url).query).get("oldid", [""])[0]
            if source == "wikipedia" and not revision:
                failures.add("wikipedia_revision_unavailable")
                continue
            records.append(
                {**original, "source_revision": revision, "source_license": policy.sources[source]["license"]}
            )
        if not records:
            outcomes[" + ".join(sorted(failures)) or "no_source_assertion"] += 1
            continue
        endpoints = (edge["source"], edge["target"])
        for endpoint in endpoints:
            # An explicit licensed typed assertion identifies both endpoints.
            node_source[endpoint].update(record["source_url"] for record in records)
        primary = records[0]
        edges.append(
            {
                **{k: edge[k] for k in ("source", "target", "relation")},
                **{k: edge[k] for k in ("relationship_scope", "stage_scope", "competition_id") if k in edge},
                **primary,
                "evidence_records": records,
            }
        )
    # Do not persist vendor IDs, including IDs used as canonical graph keys.
    licensed_ids = {i: licensed_id(i) for i in node_source}
    nodes = [
        {"id": licensed_ids[i], "type": node_by_id[i]["type"], "source_urls": sorted(urls)}
        for i, urls in sorted(node_source.items())
    ]
    for edge in edges:
        edge["source"] = licensed_ids[edge["source"]]
        edge["target"] = licensed_ids[edge["target"]]
    result = {"nodes": nodes, "edges": edges}
    if len({relationship_key(edge) for edge in edges}) != len(edges):
        raise ValueError("Duplicate licensed relationship key")
    require_storage(result, policy)
    return result, outcomes
