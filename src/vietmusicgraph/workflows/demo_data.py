"""Build an offline application fixture entirely from invented records."""

from vietmusicgraph.analytics.network_analysis import run_network_analysis
from vietmusicgraph.core.io import atomic_json, sha256
from vietmusicgraph.knowledge_graph.builder import RebuildGraph
from vietmusicgraph.knowledge_graph.snapshot import export_run, verify_run

NODES = (
    ("Artist", "artist:demo-a", "Khánh Mây"),
    ("Artist", "artist:demo-b", "Lâm Gió"),
    ("Artist", "artist:demo-c", "Hà Sương"),
    ("Artist", "artist:demo-d", "Minh Trúc"),
    ("Song", "song:demo-a", "Sắc Trời Minh Họa"),
    ("Song", "song:demo-b", "Bản Nhạc Mẫu"),
    ("Song", "song:demo-c", "Giai Điệu Thử Nghiệm"),
    ("Album", "album:demo-a", "Tuyển Tập Mẫu"),
    ("Competition", "competition:demo-a", "Sân Khấu Giả Lập"),
)
EDGES = (
    ("artist:demo-a", "PERFORMED", "song:demo-a"),
    ("artist:demo-b", "PERFORMED", "song:demo-a"),
    ("artist:demo-c", "PRODUCED", "song:demo-a"),
    ("artist:demo-b", "PERFORMED", "song:demo-b"),
    ("artist:demo-c", "PRODUCED", "song:demo-b"),
    ("artist:demo-d", "PERFORMED", "song:demo-b"),
    ("artist:demo-a", "PERFORMED", "song:demo-c"),
    ("artist:demo-a", "RELEASED", "album:demo-a"),
    ("album:demo-a", "CONTAINS", "song:demo-a"),
    ("artist:demo-a", "CONTESTANT_IN", "competition:demo-a"),
    ("artist:demo-b", "CONTESTANT_IN", "competition:demo-a"),
)


def prepare_demo(root, run, output, config, *, code_commit):
    names = {identifier: name for _, identifier, name in NODES}
    versions = {}
    parent = None
    for stage in ("G0", "G2"):
        run_id = f"{run.name}-demo-{stage.lower()}"
        builder = RebuildGraph(run_id)
        for kind, identifier, name in NODES:
            builder.node(kind, identifier, name, description="Dữ liệu minh họa tổng hợp")
        added = (("artist:demo-d", "SONGWRITER_OF", "song:demo-c"),) if stage == "G2" else ()
        for left, relation, right in (*EDGES, *added):
            builder.edge(
                left,
                relation,
                right,
                source_url="https://example.invalid/vietmusicgraph/demo",
                source_record="authored-synthetic-fixture",
                evidence=f"Minh họa: {names[left]} {relation} {names[right]}",
                attribution_method="synthetic_application_demo",
                validation_status="source_supported_candidate",
                storage_rights="permitted",
            )
        preview = {
            "run_id": run_id,
            "scope": "synthetic_demo",
            "baseline_run_id": parent,
            "nodes": list(builder.nodes.values()),
            "edges": list(builder.edges.values()),
        }
        path = run / "demo_snapshots" / stage
        recipe = {"fixture_version": 1, "analytics_config_sha256": sha256(config)}
        if (path / "manifest.json").is_file():
            frozen = verify_run(path)
            if frozen["id"] != run_id or frozen["configuration"] != recipe:
                raise FileExistsError("The demo snapshot belongs to a different recipe")
        else:
            export_run(
                path,
                preview,
                configuration=recipe,
                sources=["authored-synthetic-fixture"],
                code_commit=code_commit,
                rights="Synthetic author-created records, distributable as fixtures",
                lifecycle=stage,
            )
        analysis = output / "demo_network" / stage.lower()
        run_network_analysis(path, analysis, config)
        versions[stage] = {
            "snapshot": path.relative_to(root).as_posix(),
            "analytics": analysis.relative_to(root).as_posix(),
        }
        parent = run_id
    summary = {"status": "PASS", "data_scope": "synthetic_demo", "versions": versions}
    atomic_json(output / "demo_manifest.json", summary)
    return summary
