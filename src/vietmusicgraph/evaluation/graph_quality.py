"""Graph measurements and deterministic review sampling across historical schemas."""

from collections import Counter, defaultdict, deque
from itertools import combinations
from random import Random
from urllib.parse import urlsplit

from vietmusicgraph.knowledge_graph.schema import (
    NODE_TYPES,
    SCHEMA,
    SCHEMA_DOCUMENT,
    relationship_id,
    validate_preview,
)

STRICT = {"source_supported_candidate", "human_verified"}
WORKING = STRICT | {"inferred_candidate"}
DISCOVERY = {"catalog_discovery", "catalog_candidate", "catalog_association"}
PRODUCT_ROLES = {"PERFORMED", "FEATURED_ON", "PRODUCED", "SONGWRITER_OF", "RELEASED"}


def source_name(url):
    try:
        return urlsplit(url or "").hostname or "missing"
    except (ValueError, AttributeError):
        return "invalid"


def evidence_complete(edge):
    return source_name(edge.get("source_url")) not in {"missing", "invalid"} and all(
        str(edge.get(key) or "").strip() for key in ("source_record", "evidence")
    )


def eligibility(edge):
    status = edge.get("validation_status")
    if edge.get("relation") == "CATALOG_ASSOCIATION" or status in DISCOVERY:
        return "discovery"
    if edge.get("source") == edge.get("target") or not evidence_complete(edge):
        return "excluded"
    if status in STRICT and edge.get("attribution_method"):
        return "strict"
    if status in WORKING and edge.get("attribution_method"):
        return "working_only"
    return "excluded"


def connectivity(ids, pairs):
    neighbors = {identifier: set() for identifier in ids}
    degree = Counter()
    for a, b in pairs:
        if a in neighbors and b in neighbors:
            neighbors[a].add(b)
            neighbors[b].add(a)
            degree.update((a, b))
    seen = set()
    components = []
    for identifier in neighbors:
        if identifier in seen:
            continue
        seen.add(identifier)
        queue = [identifier]
        size = 0
        while queue:
            size += 1
            new = neighbors[queue.pop()] - seen
            seen.update(new)
            queue.extend(new)
        components.append(size)
    count = len(neighbors)
    return {
        "isolated": sum(not conn for conn in neighbors.values()),
        "components": len(components),
        "largest_component": max(components, default=0),
        "largest_ratio": max(components, default=0) / count if count else None,
        "component_size_distribution": dict(Counter(components)),
        "degree_distribution": dict(Counter(degree[node] for node in neighbors)),
        "average_degree": sum(degree.values()) / count if count else None,
    }


def readiness(nodes, edges):
    artists = {n["id"] for n in nodes if n.get("type") == "Artist"}
    by_policy = {}
    strict_edges = set()
    for name, policies in (("strict", {"strict"}), ("working", {"strict", "working_only"})):
        products = defaultdict(set)
        for edge in edges:
            if (
                edge["relation"] in PRODUCT_ROLES
                and edge["source"] in artists
                and eligibility(edge) in policies
            ):
                products[edge["target"]].add(edge["source"])
        pairs = {pair for group in products.values() for pair in combinations(sorted(group), 2)}
        if name == "strict":
            strict_edges = pairs
        by_policy[name] = {
            "artists": len(artists),
            "connections": len(pairs),
            "shared_products": sum(len(group) >= 2 for group in products.values()),
            "inferred_only_connections": len(pairs - strict_edges),
            **connectivity(artists, pairs),
        }
    return by_policy


def audit_graph(preview):
    nodes = [
        {**row, "id": row.get("id") or row.get("node_id"), "type": row.get("type") or row.get("node_type")}
        for row in preview["nodes"]
    ]
    edges = [
        {
            **row,
            "source": row.get("source") or row.get("source_id"),
            "target": row.get("target") or row.get("target_id"),
            "relation": row.get("relation") or row.get("type"),
        }
        for row in preview["edges"]
    ]
    extras = preview.get("catalog_associations") or preview.get("catalog_links") or []
    kinds = {n["id"]: n["type"] for n in nodes if n["id"]}
    keys = Counter(
        (
            e["source"],
            e["relation"],
            e["target"],
            e.get("stage_scope") or e.get("competition_id") or e.get("context") or "",
        )
        for e in edges
    )
    identity = Counter(
        (n["type"], key, str(n[key]))
        for n in nodes
        for key in ("itunes_artist_id", "itunes_track_id", "itunes_collection_id", "wikidata_qid")
        if n.get(key)
    )
    pairs = [(e["source"], e["target"]) for e in edges if e["source"] in kinds and e["target"] in kinds]
    supplemental = [(e.get("source"), e.get("target")) for e in extras]
    connected = connectivity(kinds, pairs + supplemental)
    semantic = [e for e in edges if eligibility(e) != "discovery"]
    nonloop = {(a, b) for a, b in pairs + supplemental if a in kinds and b in kinds and a != b}
    try:
        validate_preview(preview)
        schema = "pass"
    except (ValueError, KeyError, TypeError) as exc:
        schema = str(exc).splitlines()[0][:180]
    integrity = {
        "duplicate_node_ids": sum(n["id"] is not None for n in nodes) - len(kinds),
        "duplicate_relationship_keys": sum(count - 1 for count in keys.values()),
        "dangling_relationships": len(edges) - len(pairs),
        "self_loops": sum(e["source"] == e["target"] for e in edges),
        "invalid_node_types": sum(n["type"] not in NODE_TYPES for n in nodes),
        "invalid_relationship_types": sum(e["relation"] not in SCHEMA for e in edges),
        "invalid_direction": sum(
            e["relation"] in SCHEMA
            and e["source"] in kinds
            and e["target"] in kinds
            and (
                kinds[e["source"]] not in SCHEMA[e["relation"]][0]
                or kinds[e["target"]] != SCHEMA[e["relation"]][1]
            )
            for e in edges
        ),
        "missing_required_nodes": sum(
            not all(n.get(k) for k in SCHEMA_DOCUMENT["entity_required"]) for n in nodes
        ),
        "missing_required_edges": sum(
            not all(e.get(k) for k in SCHEMA_DOCUMENT["relationship_required"]) for e in edges
        ),
        "missing_evidence": sum(not e.get("evidence") for e in edges),
        "missing_edge_provenance": sum(
            not e.get("source_record") or source_name(e.get("source_url")) in {"missing", "invalid"}
            for e in edges
        ),
        "missing_node_provenance": sum(
            not (n.get("source_urls") or n.get("source_url") or n.get("properties", {}).get("source_urls"))
            for n in nodes
        ),
        "external_id_conflicts": sum(c - 1 for c in identity.values()),
    }
    n = len(kinds)
    return {
        "nodes": len(nodes),
        "relationships": len(edges) + len(extras),
        "semantic_relationships": len(semantic),
        "discovery_relationships": len(edges) - len(semantic) + len(extras),
        "schema_validation": schema,
        "nodes_by_type": dict(Counter(str(row["type"]) for row in nodes)),
        "relationships_by_type": dict(
            Counter(str(row["relation"]) for row in edges) + Counter({"CATALOG_LAYER": len(extras)})
        ),
        "relationships_by_status": dict(
            Counter(str(row.get("validation_status")) for row in edges)
            + Counter({"catalog_discovery": len(extras)})
        ),
        "relationships_by_source": dict(
            Counter(source_name(row.get("source_url")) for row in edges + extras)
        ),
        "relationships_by_rights": dict(Counter(str(row.get("storage_rights")) for row in edges + extras)),
        "eligibility": dict(Counter(eligibility(row) for row in edges) + Counter({"discovery": len(extras)})),
        "integrity": integrity,
        "connectivity": {**connected, "directed_density": len(nonloop) / (n * (n - 1)) if n > 1 else None},
        "artist_network_readiness": readiness(nodes, edges),
    }


def stratified(rows, key, limit, seed):
    groups = defaultdict(list)
    for row in rows:
        groups[key(row)].append(row)
    rng = Random(seed)
    queues = []
    for name in sorted(groups, key=str):
        bucket = groups[name]
        rng.shuffle(bucket)
        queues.append(deque(bucket))
    return_list = []
    while queues and len(return_list) < limit:
        for queue in queues:
            return_list.append(queue.popleft())
            if len(return_list) == limit:
                break
        queues = [queue for queue in queues if queue]
    return return_list


def review_rows(preview, seed, *, names=None):
    if names is None:
        names = {n["id"]: n["name"] for n in preview["nodes"]}
    nodes = stratified(
        preview["nodes"], lambda n: (n["type"], source_name((n.get("source_urls") or [""])[0])), 100, seed
    )
    edges = stratified(
        preview["edges"],
        lambda e: (e["relation"], e["validation_status"], source_name(e["source_url"])),
        200,
        seed,
    )

    def review_node(n):
        url = (n.get("source_urls") or [""])[0]
        return {
            "sample_id": f"entity:{n['id']}",
            "entity_id": n["id"],
            "subject": n["name"],
            "entity_type": n["type"],
            "source_url": url,
            "original_status": n.get("identity_status", ""),
            **({"integration_origin": n["integration_origin"]} if "integration_origin" in n else {}),
            "reviewer_decision": "",
            "reviewer_notes": "",
        }

    def review_edge(e):
        identifier = relationship_id(e)
        return {
            "sample_id": f"relationship:{identifier}",
            "edge_id": identifier,
            "subject": names[e["source"]],
            "relationship": e["relation"],
            "object": names[e["target"]],
            "evidence": e["evidence"],
            "source_url": e["source_url"],
            "original_status": e["validation_status"],
            **({"integration_origin": e["integration_origin"]} if "integration_origin" in e else {}),
            "reviewer_decision": "",
            "reviewer_notes": "",
        }

    return list(map(review_node, nodes)), list(map(review_edge, edges))
