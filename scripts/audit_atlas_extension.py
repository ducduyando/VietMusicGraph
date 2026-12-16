"""Compare verified snapshot IDs and candidate records without merging them."""

import argparse
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

from vietmusicgraph.core.io import atomic_json, read_json
from vietmusicgraph.knowledge_graph.schema import SCHEMA, relationship_key
from vietmusicgraph.knowledge_graph.snapshot import verify_run
from vietmusicgraph.preprocessing.normalize import accentless_candidate_key, match_key


def compare(official, extension):
    base_manifest, candidate_manifest = verify_run(official), verify_run(extension)
    base, extra = [read_json(root / "preview.json") for root in (official, extension)]
    old_nodes, nodes = [{row["id"]: row for row in graph["nodes"]} for graph in (base, extra)]
    old_edges, edges = base["edges"], extra["edges"]
    old_keys, keys = [set(map(relationship_key, rows)) for rows in (old_edges, edges)]
    directed = {(row["source"], row["relation"], row["target"]) for row in edges}
    base_predicates, predicates = [{row["relation"] for row in rows} for rows in (old_edges, edges)]
    normalized = [
        Counter((node["type"], match_key(node["name"])) for node in rows.values())
        for rows in (old_nodes, nodes)
    ]
    accentless = {(node["type"], accentless_candidate_key(node["name"])) for node in old_nodes.values()}
    candidates = {
        node["id"]
        for node in nodes.values()
        if (node["type"], accentless_candidate_key(node["name"])) in accentless
    }
    endpoint_mismatches = Counter()
    for row in edges:
        source_types, target_type = SCHEMA[row["relation"]]
        if nodes[row["source"]]["type"] not in source_types or nodes[row["target"]]["type"] != target_type:
            endpoint_mismatches[row["relation"]] += 1
    return {
        "official_manifest": base_manifest["id"],
        "official_count": {
            "nodes": len(old_nodes),
            "edges": len(old_edges),
            "predicates": len(base_predicates),
        },
        "extension_manifest": candidate_manifest["id"],
        "extension_count": {"nodes": len(nodes), "edges": len(edges), "predicates": len(predicates)},
        "node_types": dict(Counter(node["type"] for node in nodes.values())),
        "predicate_counts": dict(Counter(row["relation"] for row in edges)),
        "duplicate_node_ids": len(extra["nodes"]) - len(nodes),
        "duplicate_scoped_edge_keys": len(edges) - len(keys),
        "repeated_unscoped_directed_triples": len(edges) - len(directed),
        "same_type_normalized_name_groups": sum(count > 1 for count in normalized[1].values()),
        "endpoint_schema_mismatches": dict(endpoint_mismatches),
        "exact_id_overlap": len(old_nodes.keys() & nodes.keys()),
        "exact_scoped_edge_key_overlap": len(keys & old_keys),
        "extension_ids_absent_from_official": len(nodes.keys() - old_nodes.keys()),
        "extension_scoped_edge_keys_absent_from_official": len(keys - old_keys),
        "extension_predicates_absent_from_official": sorted(predicates - base_predicates),
        "cross_snapshot_normalized_name_key_overlap": len(normalized[0].keys() & normalized[1].keys()),
        "extension_nodes_with_accentless_name_candidate": len(candidates),
        "source_hosts": dict(Counter(urlsplit(row["source_url"]).hostname for row in edges)),
        "validation_status": dict(Counter(row.get("validation_status") for row in edges)),
        "source_rights": dict(Counter(row.get("storage_rights") for row in edges)),
        "with_evidence": sum(bool(row.get("evidence")) for row in edges),
        "with_source_record": sum(bool(row.get("source_record")) for row in edges),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("official", type=Path)
    parser.add_argument("extension", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    atomic_json(args.output, compare(args.official, args.extension))


if __name__ == "__main__":
    main()
