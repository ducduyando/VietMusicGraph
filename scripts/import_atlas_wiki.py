"""Import only attributed Wikipedia assertions after checking the frozen local preview."""

from argparse import ArgumentParser
from pathlib import Path
from app.backend.neo4j_view import _connection
from vietmusicgraph.core.io import atomic_json
from vietmusicgraph.core.rights import UsagePolicy
from vietmusicgraph.knowledge_graph.atlas_wikipedia import projection
from vietmusicgraph.knowledge_graph.neo4j import import_rebuild
from vietmusicgraph.knowledge_graph.snapshot import read_preview, verify_run

if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--env", type=Path, required=True)
    args = parser.parse_args()
    manifest = verify_run(args.snapshot)
    preview = projection(read_preview(args.snapshot / "preview.json"))
    driver, db = _connection(args.env)
    with driver:
        receipt = import_rebuild(
            driver, preview, database=db, policy=UsagePolicy.load("configs/source_rights.yaml")
        )
    receipt.update(scope="wikipedia_only", snapshot_hash=manifest["checksums"]["preview.json"])
    atomic_json(args.snapshot / "import_receipt.json", receipt)
    print(receipt)
