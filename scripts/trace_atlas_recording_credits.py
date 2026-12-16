import argparse
from collections import Counter, defaultdict
from csv import DictReader
from pathlib import Path

import networkx as nx

from vietmusicgraph.analytics.network_projection import project_artist_network
from vietmusicgraph.core.io import read_json
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.knowledge_graph.schema import relationship_id, relationship_key
from vietmusicgraph.knowledge_graph.snapshot import read_preview, to_snapshot, verify_run
from vietmusicgraph.workflows.atlas_integration import merge


def main():
    parser = argparse.ArgumentParser(
        description="Compare Atlas artist projection before and after credit repair"
    )
    for arg in ("baseline", "atlas", "output"):
        parser.add_argument(arg, type=Path)
    args = parser.parse_args()
    for path in (args.baseline, args.atlas):
        verify_run(path)
    base, atlas = [read_preview(path / "preview.json") for path in (args.baseline, args.atlas)]
    merged, discovery, crosswalk, _ = merge(base, atlas, "atlas-conditional", {})
    to_snapshot(merged)
    retained = {relationship_key(e) for e in merged["edges"]}
    if not all(relationship_key(e) in retained for e in base["edges"]):
        raise ValueError("Official edge missing after merge")
    args.output.mkdir(parents=True, exist_ok=True)
    stats = []
    names = ("official", "atlas_original", "corrected")
    for name, graph in zip(names, (base, atlas, merged), strict=True):
        for policy in ("strict", "working"):
            projected = project_artist_network(graph, policy)
            stats.append(
                {
                    "graph": name,
                    "policy": policy,
                    "nodes": len(graph["nodes"]),
                    "edges": len(graph["edges"]),
                    "artists": len(projected),
                    "collaboration_pairs": projected.number_of_edges(),
                    "isolates": nx.number_of_isolates(projected),
                }
            )

    def group(row):
        return row["relation"], row["attribution_method"], row["validation_status"]

    incoming = Counter(group(row) for row in atlas["edges"])
    excluded = Counter((group(item["relationship"]), item["reason"]) for item in discovery)
    reasons = sorted({reason for _, reason in excluded})
    trace = []
    for (relation, method, status), count in sorted(incoming.items()):
        dropped = {reason: excluded[(relation, method, status), reason] for reason in reasons}
        trace.append(
            {
                "relation": relation,
                "attribution_method": method,
                "validation_status": status,
                "incoming": count,
                "eligible_before_deduplication": count - sum(dropped.values()),
                **dropped,
            }
        )
    history = Path(__file__).resolve().parents[1] / "reports" / "integration"
    previous_counts = read_json(history / "atlas_full_diagnostic.json")["candidate_graph"]
    archived = history.parent / "historical" / "atlas_initial_merge" / "topology.csv"
    with archived.open(encoding="utf-8", newline="") as stream:
        for row in DictReader(stream):
            if row["graph"] == "atlas_candidate" and row["projection"] == "music_credit":
                stats.append(
                    {
                        "graph": "previous_merge",
                        "policy": row["policy"],
                        "nodes": previous_counts["nodes"],
                        "edges": previous_counts["edges"],
                        "artists": int(row["nodes"]),
                        "collaboration_pairs": int(row["edges"]),
                        "isolates": int(row["isolates"]),
                    }
                )
    write_table(args.output / "projection_before_after.csv", stats)
    write_table(args.output / "credit_trace.csv", trace)
    original_pairs = project_artist_network(atlas, "working")
    final_pairs = project_artist_network(merged, "working")
    rejected = defaultdict(set)
    for item in discovery:
        rejected[relationship_key(item["relationship"])].add(item["reason"])
    source_edges = {relationship_id(row): row for row in atlas["edges"]}
    pair_reasons = defaultdict(set)
    for a, b, data in original_pairs.edges(data=True):
        pair = tuple(sorted((crosswalk[a], crosswalk[b])))
        if pair[0] != pair[1] and final_pairs.has_edge(*pair):
            continue
        if pair[0] == pair[1]:
            pair_reasons[pair].add("identity_collapse")
        for support in data["supports"]:
            for identifier in support["relationship_ids"]:
                row = source_edges[identifier]
                resolved = {**row, "source": crosswalk[row["source"]], "target": crosswalk[row["target"]]}
                pair_reasons[pair].update(rejected.get(relationship_key(resolved), ()))
        pair_reasons.setdefault(pair, set())
    buckets = Counter(
        " + ".join(sorted(reasons)) or "no_rejection_mapped" for reasons in pair_reasons.values()
    )
    write_table(
        args.output / "missing_pair_reasons.csv",
        [{"rejected_support_reasons": reason, "pairs": count} for reason, count in sorted(buckets.items())],
    )
    new_artists = set(final_pairs) - {node["id"] for node in base["nodes"]}
    write_table(
        args.output / "new_artist_connectivity.csv",
        [{"new_artists": len(new_artists), "connected": sum(final_pairs.degree(a) > 0 for a in new_artists)}],
    )
    print(stats, flush=True)


if __name__ == "__main__":
    main()
