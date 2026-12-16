"""Build a licensed evidence projection without modifying the research graph."""

from collections import Counter, defaultdict
from hashlib import sha256
import json
from urllib.parse import parse_qs, urlsplit

from vietmusicgraph.core.rights import UsageBlocked

from .contracts import DataRightsStatus
from .evidence import edge_evidence
from .neo4j import require_storage
from .schema import relationship_id, relationship_key


def local_storage_authorization(path, candidate_digest):
    """Bind the operator's documented storage basis to this exact local export."""
    raw = path.read_bytes()
    decision = json.loads(raw)
    if (
        not isinstance(decision, dict)
        or decision.get("candidate_sha256") != candidate_digest
        or decision.get("scope") != "neo4j_local_graph_metadata"
        or any(
            not isinstance(decision.get(field), str) or not decision[field].strip()
            for field in ("basis_reference", "authorized_by")
        )
    ):
        raise ValueError("Provide a storage basis and responsible operator for this candidate and local export scope")
    return sha256(raw).hexdigest()


def complete_storage_rows(preview):
    """Project topology and provenance without interpreting source-rights metadata."""
    source_fields = ("source_system", "source_license", "storage_rights", "source_revision", "source_record")
    nodes = []
    for node in preview["nodes"]:
        metadata = {key: node[key] for key in source_fields if key in node}
        nodes.append(
            {
                "id": node["id"],
                "kind": node["type"],
                "name": node["name"],
                "source_urls": sorted(set(node.get("source_urls", []))),
                "source_metadata": json.dumps(metadata, ensure_ascii=False, sort_keys=True),
            }
        )
    edges = []
    relation_fields = (*source_fields, "source_url", "relationship_scope", "stage_scope", "competition_id")
    for edge in preview["edges"]:
        provenance = {
            "relationship": {key: edge[key] for key in relation_fields if key in edge},
            "records": [
                {key: value for key, value in record.items() if key != "evidence"} for record in edge_evidence(edge)
            ],
        }
        edges.append(
            {
                "id": relationship_id(edge),
                "source": edge["source"],
                "target": edge["target"],
                "predicate": edge["relation"],
                "provenance": json.dumps(provenance, ensure_ascii=False, sort_keys=True),
            }
        )
    return sorted(nodes, key=lambda row: row["id"]), sorted(edges, key=lambda row: row["id"])


def policy_storage_rows(preview, policy, *, include_isolates=False):
    """Select and encode records that pass the repository's legacy source policy."""
    nodes = {row["id"]: row for row in preview["nodes"]}
    edge_rows = []
    incident = set(nodes) if include_isolates else set()
    exclusions = Counter()
    for edge in preview["edges"]:
        left, right = edge["source"], edge["target"]
        try:
            require_storage(
                {"nodes": [nodes[left], nodes[right]], "edges": [edge], "is_fixture": preview.get("is_fixture", False)},
                policy,
            )
        except UsageBlocked as exc:
            exclusions[str(exc)] += 1
            continue
        incident.update((left, right))
        records = {
            (
                record["source_url"],
                str(
                    record.get("source_revision")
                    or parse_qs(urlsplit(record["source_url"]).query).get("oldid", [""])[0]
                ),
                record.get("source_license") or record["storage_rights"],
            )
            for record in edge_evidence(edge)
        }
        edge_rows.append(
            {
                "id": relationship_id(edge),
                "source": left,
                "target": right,
                "predicate": edge["relation"],
                "provenance": json.dumps(sorted(records), ensure_ascii=False, separators=(",", ":")),
            }
        )
    node_rows = [
        {"id": key, "kind": nodes[key]["type"], "source_urls": sorted(set(nodes[key]["source_urls"]))}
        for key in sorted(incident)
    ]
    return node_rows, sorted(edge_rows, key=lambda row: row["id"]), exclusions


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
