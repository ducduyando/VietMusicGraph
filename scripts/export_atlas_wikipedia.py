"""Export the attributed Wikipedia subgraph from a verified Atlas preview."""

from argparse import ArgumentParser
from pathlib import Path

from vietmusicgraph.core.rights import UsagePolicy
from vietmusicgraph.knowledge_graph.atlas_wikipedia import projection
from vietmusicgraph.knowledge_graph.neo4j import require_storage
from vietmusicgraph.knowledge_graph.snapshot import export_run, read_preview, verify_run


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()

    manifest = verify_run(args.snapshot)
    preview = projection(read_preview(args.snapshot / "preview.json"))
    require_storage(preview, UsagePolicy.load("configs/source_rights.yaml"))
    preview["baseline_run_id"] = manifest.get("parent_snapshot")
    export_run(
        args.output,
        preview,
        configuration={
            "source_snapshot": manifest["id"],
            "source_sha256": manifest["checksums"]["preview.json"],
            "scope": "wikipedia_only",
        },
        code_commit=manifest.get("code_commit"),
        sources=["https://vi.wikipedia.org/", "https://en.wikipedia.org/"],
        rights="CC-BY-SA_attribution_required",
        lifecycle="wikipedia_export",
    )
    verified = verify_run(args.output)
    print(verified["record_counts"])


if __name__ == "__main__":
    main()
