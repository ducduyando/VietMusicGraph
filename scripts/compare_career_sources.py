"""Compare nested evidence-origin graph configurations on the same schema."""

from argparse import ArgumentParser
from collections import Counter
from pathlib import Path

from vietmusicgraph.core.tables import write_table
from vietmusicgraph.knowledge_graph.evidence import edge_evidence
from vietmusicgraph.knowledge_graph.snapshot import read_preview, summarize, verify_run
from vietmusicgraph.workflows.career_relations import TOPIC


def compare(baseline, extended, output):
    verify_run(baseline)
    verify_run(extended)
    old = read_preview(baseline / "preview.json")
    new = read_preview(extended / "preview.json")
    accepted = {"inherited"}
    inherited = {row["id"] for row in old["nodes"]}
    layers = [
        ("E0", "G0", ()),
        ("E1", "infobox", ("infobox",)),
        ("E2", "career_text", ("career_text", "article_text", "derived")),
        ("E2+CC0", "wikidata", ("wikidata",)),
        ("E3", "news", ("news",)),
        ("E4", "official", ("official",)),
    ]
    rows = []
    for stage, source, additions in layers:
        accepted.update(additions)
        edges = [row for row in new["edges"] if row.get("evidence_origin", "inherited") in accepted]
        ids = inherited | {edge[key] for edge in edges for key in ("source", "target")}
        nodes = [node for node in new["nodes"] if node["id"] in ids]
        metrics = summarize({**new, "edges": edges, "nodes": nodes})
        counts = Counter(row["relation"] for row in edges)
        rows.append(
            {
                "configuration": stage,
                "source_increment": source,
                "nodes": len(nodes),
                "edges": len(edges),
                "connected_components": metrics["weak_components"],
                "news_evidence": sum(
                    record["attribution_method"] == "news_source_checked_factual_note"
                    for row in edges
                    for record in edge_evidence(row)
                )
                if stage in {"E3", "E4"}
                else 0,
                "official_evidence": sum(
                    record["attribution_method"] == "official_source_checked_factual_note"
                    for row in edges
                    for record in edge_evidence(row)
                )
                if stage == "E4"
                else 0,
                **{name: counts[name] for name in TOPIC},
            }
        )
    write_table(output, rows)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("baseline", type=Path)
    p.add_argument("extended", type=Path)
    p.add_argument("output", type=Path)
    args = p.parse_args()
    compare(args.baseline, args.extended, args.output)
