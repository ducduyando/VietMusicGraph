"""Serve the published final network measurements only with their exact frozen graph."""

from collections import defaultdict
import csv
from functools import lru_cache
from hashlib import sha256
import io
import json

from vietmusicgraph.analytics.network_projection import network_records, project_artist_network
from vietmusicgraph.core.io import read_json
from vietmusicgraph.knowledge_graph.schema import relationship_id

PROJECTIONS = (
    "music_credit",
    "direct_artists",
    "combined_artists",
    "management",
    "artist_collective_membership",
    "exclusive_songwriting",
    "performance",
    "mentorship",
    "music_credit_pairs_only",
    "music_credit_fractional",
)
DIRECT = {
    "exclusive_songwriting": {"WROTE_EXCLUSIVELY_FOR"},
    "performance": {"PERFORMED_WITH", "CO_FOUNDED_GROUP_WITH"},
    "mentorship": {"COACHED_BY"},
    "management": {"MANAGED_BY", "SIGNED_TO_LABEL"},
    "artist_collective_membership": {"MEMBER_OF"},
}


class FinalArtifactError(ValueError):
    """A published measurement disagrees with its provenance."""


TABLES = {
    "topology",
    "centrality",
    "top20",
    "community_distribution",
    "community_stability",
    "community_trials",
    "coreness",
    "nucleus",
    "bridges",
    "small_world",
    "sensitivity",
    "rank_changes",
    "null_replicates",
}


def _value(value):
    if value == "":
        return None
    if value in {"True", "False"}:
        return value == "True"
    if value.startswith(("[", "{")):
        try:
            return json.loads(value)
        except ValueError:
            return value
    for parse in (int, float):
        try:
            return parse(value)
        except ValueError:
            continue
    return value


@lru_cache(maxsize=20)
def _table(folder, filename, expected, stamp):
    path = folder / filename
    # Git may check out the published LF CSV with Windows line endings.
    payload = path.read_bytes().replace(b"\r\n", b"\n")
    if sha256(payload).hexdigest() != expected:
        raise FinalArtifactError(f"Final SNA checksum mismatch: {filename}")
    return [
        {
            key: value if key in {"id", "artist_id", "name", "snapshot_id", "g0", "g2"} else _value(value)
            for key, value in row.items()
        }
        for row in csv.DictReader(io.StringIO(payload.decode("utf-8-sig")))
    ]


@lru_cache(maxsize=4)
def _manifest(folder, stamp):
    return read_json(folder / "run_manifest.json")


def identity(view, folder, snapshot):
    try:
        mf = _manifest(folder, (folder / "run_manifest.json").stat().st_mtime_ns)
    except FileNotFoundError:
        return None
    matches = [item for item in mf["identity"]["snapshots"].values() if item["id"] == view.manifest["id"]]
    if not matches:
        return None
    expected = matches[0]["sha256"]
    if (
        _snapshot_digest(snapshot / "preview.json", (snapshot / "manifest.json").stat().st_mtime_ns)
        != expected
    ):
        raise FinalArtifactError("Final SNA refers to different snapshot content")
    return mf


@lru_cache(maxsize=8)
def _snapshot_digest(path, stamp):
    return sha256(path.read_bytes()).hexdigest()


def table(view, folder, snapshot, policy, projection, name):
    mf = identity(view, folder, snapshot)
    if name == "sensitivity" and projection != "combined_artists":
        return []
    if mf is None:
        return None
    filename = name + ".csv"
    try:
        rows = _table(folder, filename, mf["outputs"][filename], (folder / filename).stat().st_mtime_ns)
    except (OSError, KeyError) as error:
        raise FinalArtifactError(f"Final SNA file unavailable: {filename}") from error
    return [
        row
        for row in rows
        if row.get("snapshot_id", view.manifest["id"]) == view.manifest["id"]
        and row.get("policy") == policy
        and row.get("projection", projection) == projection
    ]


def analytics(view, folder, snapshot, policy, projection):
    rows = table(view, folder, snapshot, policy, projection, "topology")
    if not rows:
        return None
    artists = table(view, folder, snapshot, policy, projection, "centrality")
    communities = table(view, folder, snapshot, policy, projection, "community_distribution")
    return {
        "snapshot_id": view.manifest["id"],
        "policy": policy,
        "projection": projection,
        "artifact": "final-knowledge-graph-sna/run_manifest.json",
        "statistics": rows[0],
        "artists": artists,
        "communities": communities,
    }


@lru_cache(maxsize=24)
def projected_edges(snapshot, stamp, policy, projection):
    return edges_from_preview(read_json(snapshot / "preview.json"), policy, projection)


def edges_from_preview(preview, policy, projection):
    from .views import POLICIES
    allowed_layers = set().union(*[DIRECT[k] for k in ("exclusive_songwriting", "performance", "mentorship")])
    by_id = {relationship_id(e): e for e in preview["edges"]}
    direct = defaultdict(list)
    if projection in DIRECT or projection in {"direct_artists", "combined_artists"}:
        from vietmusicgraph.evaluation.graph_quality import eligibility

        wanted = DIRECT.get(projection, allowed_layers)
        for edge in preview["edges"]:
            if edge["relation"] in wanted and eligibility(edge) in POLICIES[policy]:
                direct[tuple(sorted((edge["source"], edge["target"])))].append(relationship_id(edge))
    music = {}
    if projection.startswith("music_credit") or projection == "combined_artists":
        projected = network_records(project_artist_network(preview, policy))["edges"]
        product_members = defaultdict(set)
        for row in projected:
            for product in row["product_ids"]:
                product_members[product].update((row["source"], row["target"]))
        for row in projected:
            supports = [
                s
                for s in row["supports"]
                if projection != "music_credit_pairs_only" or len(product_members[s["product_id"]]) == 2
            ]
            if supports:
                music[tuple(sorted((row["source"], row["target"])))] = supports
    results = []
    for a, b in sorted(direct.keys() | music.keys()):
        supports = music.get((a, b), [])
        ids = set(direct.get((a, b), ())) | {k for s in supports for k in s["relationship_ids"]}
        types = sorted({by_id[k]["relation"] for k in ids})
        direct_types = {by_id[k]["relation"] for k in direct.get((a, b), ())}
        if projection == "combined_artists":
            direct_weight = len({layer for layer, rels in DIRECT.items() if direct_types & rels})
        else:
            direct_weight = int(bool(direct_types))
        music_weight = sum(
            1 / (len(product_members[s["product_id"]]) - 1) if projection == "music_credit_fractional" else 1
            for s in supports
        )
        key = sha256(json.dumps([preview["run_id"], policy, projection, a, b]).encode()).hexdigest()
        results.append(
            {
                "id": "projection:" + key,
                "source": a,
                "target": b,
                "relation": "SHARED_PRODUCTS"
                if projection.startswith("music_credit")
                else "PROJECTED_RELATION",
                "eligibility": "projection",
                "status": None,
                "evidence": [],
                "supporting_edge_ids": sorted(ids),
                "relations": types,
                "weight": direct_weight + music_weight,
                "product_ids": [s["product_id"] for s in supports],
                "supports": supports,
            }
        )
    return results
