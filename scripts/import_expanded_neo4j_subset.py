"""Import and independently read back the storage-cleared expanded projection."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from import_minimal_knowledge_graph import import_verified_preview
from vietmusicgraph.core.io import read_json
from vietmusicgraph.knowledge_graph.snapshot import read_preview, to_snapshot, verify_run
from vietmusicgraph.workflows.atlas_integration import merge


def run(args):
    for path in (args.baseline, args.atlas):
        verify_run(path)
    graph, _, _, _ = merge(
        read_preview(args.baseline / "preview.json"),
        read_preview(args.atlas / "preview.json"),
        "atlas-conditional",
        {},
    )
    to_snapshot(graph)
    digest = sha256(json.dumps(graph, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    if digest != read_json(args.experiment)["qa_identity"]["candidate_sha256"]:
        raise ValueError("Expanded storage target differs from the frozen candidate")
    if args.output.exists():
        raise FileExistsError(args.output)
    return import_verified_preview(
        graph,
        "atlas-recording-credit-correction",
        digest,
        args.policy,
        args.output,
        licensed_projection=not args.require_complete,
        require_complete=args.require_complete,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("baseline", "atlas", "experiment", "policy", "output"):
        parser.add_argument("--" + arg, type=Path, required=True)
    parser.add_argument("--require-complete", action="store_true")
    run(parser.parse_args())
