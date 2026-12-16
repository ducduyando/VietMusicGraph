"""Deploy the merged graph to local Neo4j and independently read it back."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from import_minimal_knowledge_graph import import_rows
from vietmusicgraph.core.io import read_json, sha256 as file_sha256
from vietmusicgraph.core.rights import UsagePolicy
from vietmusicgraph.knowledge_graph.snapshot import read_preview, to_snapshot, verify_run
from vietmusicgraph.knowledge_graph.storage_projection import (
    complete_storage_rows,
    local_storage_authorization,
    policy_storage_rows,
    rights_projection,
)
from vietmusicgraph.workflows.atlas_integration import merge


def run(args):
    expected = read_json(args.experiment)["qa_identity"]["candidate_sha256"]
    authorization_digest = (
        local_storage_authorization(args.authorization, expected) if args.require_complete else None
    )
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
    if digest != expected:
        raise ValueError("Expanded storage target differs from the frozen candidate")
    if args.output.exists():
        raise FileExistsError(args.output)
    if authorization_digest:
        nodes, edges = complete_storage_rows(graph)
        rows = nodes, edges, {}
        policy_digest = None
    else:
        policy = UsagePolicy.load(args.policy)
        licensed, exclusions = rights_projection(graph, policy)
        nodes, edges, remaining = policy_storage_rows(licensed, policy, include_isolates=True)
        if remaining:
            raise ValueError("Licensed projection still contains blocked records")
        rows = nodes, edges, exclusions
        policy_digest = file_sha256(args.policy)
    return import_rows(
        graph,
        "atlas-recording-credit-correction",
        digest,
        policy_digest,
        args.output,
        rows,
        primary=True,
        authorization_digest=authorization_digest,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("baseline", "atlas", "experiment", "output"):
        parser.add_argument("--" + arg, type=Path, required=True)
    parser.add_argument("--policy", type=Path, default=Path("configs/source_rights.yaml"))
    parser.add_argument("--authorization", type=Path, help="Local record documenting the storage basis for this export")
    parser.add_argument("--require-complete", action="store_true")
    args = parser.parse_args()
    if args.require_complete != bool(args.authorization):
        parser.error("--require-complete and --authorization must be used together")
    run(args)
