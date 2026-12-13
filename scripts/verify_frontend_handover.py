"""Cross-check frozen graph, evaluation and application artifacts without running inference."""

import argparse
from collections import Counter
from pathlib import Path

from vietmusicgraph.core.io import atomic_json, read_json, sha256
from vietmusicgraph.knowledge_graph.evidence import edge_evidence
from vietmusicgraph.knowledge_graph.schema import relationship_id
from vietmusicgraph.knowledge_graph.snapshot import verify_run


def verify(root, results):
    g0 = root / "data/snapshots/G0"
    g2 = results / "career-relations-full-inference/snapshots/G2"
    sna = results / "final-career-sna"
    qa = results / "final-career-qa"
    manifests = {stage: verify_run(path) for stage, path in (("G0", g0), ("G2", g2))}
    network = read_json(sna / "run_manifest.json")
    benchmark = read_json(qa / "run_manifest.json")
    if manifests["G2"]["id"] != "career-relations-full-inference-g2":
        raise ValueError("Unexpected official snapshot")
    graph = read_json(g2 / "preview.json")
    if (len(graph["nodes"]), len(graph["edges"])) != (5771, 10083):
        raise ValueError("Official snapshot counts differ")
    for stage, path in (("G0", g0), ("G2", g2)):
        expected = {"id": manifests[stage]["id"], "sha256": sha256(path / "preview.json")}
        if expected != network["identity"]["snapshots"][stage] or expected != benchmark["snapshots"][stage]:
            raise ValueError(f"Snapshot checksum differs across {stage}, SNA and GraphRAG")
        if benchmark["analytics_sha256"][stage] != sha256(sna / f"{stage}_artist_metrics.json"):
            raise ValueError(f"{stage} GraphRAG analytics checksum differs")
    for relative, expected in network["outputs"].items():
        if sha256(sna / relative) != expected:
            raise ValueError(f"Changed measured SNA artifact: {relative}")
    if sha256(qa / "benchmark_questions.jsonl") != benchmark["question_sha256"]:
        raise ValueError("Frozen QA questions differ")
    published = Path("reports/research_execution/career_relations")
    references = {}
    for name, location in (
        ("ai_evaluation", "career-ai-evaluation"),
        ("heldout_audit", "career-heldout-evaluation"),
    ):
        ref = read_json(published / name / "reference_manifest.json")
        if sha256(results / location / "codex_reference.csv") != ref["reference_sha256"]:
            raise ValueError(f"Frozen AI reference changed: {name}")
        references[name] = {
            "sha256": ref["reference_sha256"],
            "samples": ref["samples"],
            "origin": ref["annotation_origin"],
        }
    edge_ids = {relationship_id(edge) for edge in graph["edges"]}
    counters = Counter()
    for edge in graph["edges"]:
        if not any(row["source_url"].startswith(("http://", "https://")) for row in edge_evidence(edge)):
            raise ValueError(f"Edge without HTTP provenance: {relationship_id(edge)}")
        if not set(edge.get("supporting_edge_ids", ())) <= edge_ids:
            raise ValueError(f"Dangling support: {relationship_id(edge)}")
        counters[edge["relation"]] += 1
    return {
        "snapshots": network["identity"]["snapshots"],
        "official_nodes": len(graph["nodes"]),
        "official_edges": len(graph["edges"]),
        "edge_counts_with_provenance_by_relation": dict(counters),
        "sna_output_checksums_verified": len(network["outputs"]),
        "graphrag_questions": read_json(qa / "summary.json")["questions"],
        "graphrag_question_sha256": benchmark["question_sha256"],
        "references": references,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-root", type=Path, required=True)
    parser.add_argument("--results", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = verify(args.data_root, args.results)
    atomic_json(args.output, result)
    print(
        f"Verified {result['official_nodes']} nodes, {result['official_edges']} edges and both evaluation manifests"
    )


if __name__ == "__main__":
    main()
