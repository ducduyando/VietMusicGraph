"""Build a private, evidence-gated Atlas integration candidate."""

from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath
from random import Random
from shutil import copyfileobj
import tarfile
from tempfile import TemporaryDirectory
import zipfile
import re
from urllib.parse import parse_qs, urlsplit

from vietmusicgraph.core.io import atomic_json, read_json, sha256
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.evaluation.graph_quality import review_rows
from vietmusicgraph.knowledge_graph.atlas_wikipedia import graph_id
from vietmusicgraph.knowledge_graph.evidence import edge_evidence
from vietmusicgraph.knowledge_graph.schema import SYMMETRIC_RELATIONS, relationship_key
from vietmusicgraph.knowledge_graph.snapshot import export_run, read_preview, verify_run

from vietmusicgraph.preprocessing.atlas_wiki import key as name_key
from vietmusicgraph.workflows.atlas_expand import names as recording_names

FILES = {
    "manifest.json",
    "preview.json",
    "nodes.csv",
    "edges.csv",
    "metrics.json",
    "discovery_audit.json",
    "evidence.jsonl",
    "schema.json",
    "README.md",
}
IDS = ("itunes_artist_id", "itunes_track_id", "itunes_collection_id", "wikidata_qid", "source_pageid")
ROLES = {"PERFORMED", "PRODUCED", "FEATURED_ON", "SONGWRITER_OF"}
COUNTS = {"nodes": 36693, "relationships": 60584}


def unpack(source, dest):
    """Read only named regular snapshot files, with no archive-controlled write paths."""
    zipped = zipfile.is_zipfile(source)
    with zipfile.ZipFile(source) if zipped else tarfile.open(source, "r:*") as archive:
        members = archive.infolist() if zipped else archive.getmembers()
        manifests = [
            PurePosixPath(item.filename if zipped else item.name)
            for item in members
            if PurePosixPath(item.filename if zipped else item.name).name == "manifest.json"
            and (not item.is_dir() if zipped else item.isfile())
        ]
        if len(manifests) != 1:
            raise ValueError("Archive must contain exactly one snapshot manifest")
        entries = {}
        for item in members:
            name = PurePosixPath(item.filename if zipped else item.name)
            if name.name not in FILES or not (not item.is_dir() if zipped else item.isfile()):
                continue
            if name.parent != manifests[0].parent:
                continue
            if name.is_absolute() or ".." in name.parts or name.name in entries:
                raise ValueError("Unsafe or ambiguous snapshot archive")
            entries[name.name] = (name.parent, item)
        for filename, (_, item) in entries.items():
            with archive.open(item) if zipped else archive.extractfile(item) as stream:
                with (dest / filename).open("xb") as out:
                    copyfileobj(stream, out)


def source_keys(node):
    for field in IDS:
        if node.get(field):
            value = str(node[field])
            if field == "source_pageid":
                url = node.get("wikipedia_url", "")
                host = urlsplit(url).hostname
                if host not in {"vi.wikipedia.org", "en.wikipedia.org"}:
                    continue
                value = f"{host}:{value}"
            yield field, value


def recording_credit_supported(edge, artist, song):
    """Bind the Atlas literal track credit to both source IDs and the claimed role."""
    if edge["relation"] not in {"PERFORMED", "FEATURED_ON"}:
        return False
    match = re.fullmatch(r"trackId=(\d+);artistId=(\d+)", edge["source_record"])
    if not match or artist["type"] != "Artist" or song["type"] != "Song":
        return False
    track_id, artist_id = match.groups()
    if str(song.get("itunes_track_id")) != track_id or str(artist.get("itunes_artist_id")) != artist_id:
        return False
    url = urlsplit(edge["source_url"])
    if (
        url.scheme != "https"
        or url.hostname not in {"itunes.apple.com", "music.apple.com"}
        or parse_qs(url.query).get("i") != [track_id]
    ):
        return False
    title = song.get("title") or song["name"]
    credit, separator, recorded_title = edge["evidence"].rpartition(" \u2014 ")
    if not separator or not credit or name_key(recorded_title) != name_key(title):
        return False
    aliases = artist.get("aliases") or []
    if isinstance(aliases, str):
        aliases = aliases.split("|")
    wiki_aliases = artist.get("wiki_aliases") or []
    if isinstance(wiki_aliases, str):
        wiki_aliases = wiki_aliases.split("|")
    names = (artist["name"], *aliases, *wiki_aliases)
    surfaces = {name_key(name) for name in names}
    # Wikipedia title disambiguators are not part of a credited stage name.
    # Artist-ID and track-ID checks above still bind any shorter surface.
    qualifier = r"\s+\((?:ca s\u0129|nh\u1ea1c s\u0129|rapper|singer|musician|songwriter|producer)\)$"
    surfaces.update(re.sub(qualifier, "", name) for name in tuple(surfaces))
    return any(
        name in surfaces and relation == edge["relation"]
        for name, relation in recording_names({"artistName": credit, "trackName": recorded_title})
    )


def merge(base, atlas, run, mappings):
    nodes = {row["id"]: {**row, "run_id": run} for row in base["nodes"]}
    evidence_index = defaultdict(set)
    opaque = {graph_id(i): i for i in nodes}
    for ident, node in nodes.items():
        for key in source_keys(node):
            evidence_index[key].add(ident)

    baseline_ids = set(nodes)
    crosswalk, unresolved = {}, []
    for node in atlas["nodes"]:
        ident = node["id"]
        keys = list(source_keys(node))
        matches = {candidate for key in keys for candidate in evidence_index[key]}
        if ident in opaque:
            matches.add(opaque[ident])
        review = mappings.get(ident)
        if review:
            if not all(review.get(k) for k in ("target", "reviewer", "reviewed_at", "evidence")):
                raise ValueError("Identity override missing review provenance")
            if review["target"] not in baseline_ids:
                raise ValueError("Identity override target missing")
            matches.add(review["target"])
        if len(matches) > 1:
            raise ValueError(f"Conflicting identity keys for {ident}")
        target = next(iter(matches), ident)
        if target in nodes:
            old = nodes[target]
            if old["type"] != node["type"] or any(
                old.get(field) and (field, str(old[field])) != (field, value)
                for field, value in keys
                if field != "source_pageid"
            ):
                raise ValueError(f"Incompatible identity for {ident}")
            for field in ("aliases", "source_urls"):
                left, right = old.get(field, []), node.get(field, [])
                left = left.split("|") if isinstance(left, str) else left
                right = right.split("|") if isinstance(right, str) else right
                if values := list(dict.fromkeys([*left, *right])):
                    old[field] = values
            for key in keys:
                evidence_index[key].add(target)
        else:
            nodes[target] = {**node, "run_id": run}
            for key in keys:
                evidence_index[key].add(target)
        crosswalk[ident] = target
        if target not in baseline_ids:
            unresolved.append(ident)

    atlas_ids = set(crosswalk.values())
    for ident, node in nodes.items():
        node["integration_origin"] = (
            "both"
            if ident in baseline_ids and ident in atlas_ids
            else "baseline"
            if ident in baseline_ids
            else "atlas"
        )
    edges = {relationship_key(row): {**row, "run_id": run} for row in base["edges"]}
    old_keys = set(edges)
    discovery, observed = [], set()
    atlas_nodes = {row["id"]: row for row in atlas["nodes"]}
    for original in atlas["edges"]:
        row = {**original, "run_id": run}
        row.pop("edge_id", None)
        row["source"], row["target"] = (crosswalk[row[k]] for k in ("source", "target"))
        if row["relation"] in SYMMETRIC_RELATIONS:
            row["source"], row["target"] = sorted((row["source"], row["target"]))
        key = relationship_key(row)
        method = row["attribution_method"]
        if row["source"] == row["target"]:
            reason = "identity_collapse"
        elif method == "itunes_explicit_credit":
            supported = recording_credit_supported(
                original, atlas_nodes[original["source"]], atlas_nodes[original["target"]]
            )
            reason = (
                None
                if supported
                and row["validation_status"]
                in {"source_supported_candidate", "inferred_candidate", "human_verified"}
                else "recording_credit_not_corroborated"
            )
        elif row["relation"] in ROLES and (method == "artist_default_role" or "catalog" in method):
            reason = "catalog_credit_without_verified_role"
        elif row["relation"] == "CATALOG_ASSOCIATION" or row["validation_status"] not in {
            "source_supported_candidate",
            "human_verified",
        }:
            reason = "discovery_or_unreviewed_inference"
        else:
            reason = None
        if reason:
            discovery.append({"reason": reason, "relationship": row})
            continue
        observed.add(key)
        if key in edges:
            prior = edges[key]
            records = {r["id"]: r for r in [*edge_evidence(prior), *edge_evidence(row)]}
            prior["evidence_records"] = list(records.values())
        else:
            edges[key] = row
    for key, row in edges.items():
        row["integration_origin"] = (
            "both" if key in old_keys and key in observed else "baseline" if key in old_keys else "atlas"
        )
    return (
        {
            "run_id": run,
            "baseline_run_id": base["run_id"],
            "nodes": list(nodes.values()),
            "edges": list(edges.values()),
        },
        discovery,
        crosswalk,
        unresolved,
    )


def build(base_path, source, output, authorization, parent, identities, *, seed, revision, subset=False):
    if output.exists():
        raise FileExistsError(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent, prefix=".atlas-stage-") as temporary:
        scratch = Path(temporary)
        received = source
        if source.is_file():
            received = scratch / "received"
            received.mkdir()
            unpack(source, received)
        baseline, atlas = verify_run(base_path), verify_run(received)
        if atlas["id"] != "vmg-v2-002":
            raise ValueError("Expected vmg-v2-002")
        stats = atlas["record_counts"]
        if subset:
            if atlas["lifecycle"] != "wikipedia_export":
                raise ValueError("Subset mode requires the Wikipedia export")
        else:
            if atlas["lifecycle"] != "private_preview" or any(stats[k] != v for k, v in COUNTS.items()):
                raise ValueError("Full Atlas preview required")
            if parent is None or identities is None or "discovery_audit.json" not in atlas["checksums"]:
                raise ValueError("Full Atlas requires parent, identity review and discovery audit")
            upstream = verify_run(parent)
            if (
                upstream["id"] != atlas["parent_snapshot"]
                or sha256(parent / "manifest.json") != atlas["configuration"]["parent_hash"]
            ):
                raise ValueError("Atlas parent does not match its manifest")
            expected = {"Artist": 1123, "Song": 29565, "Album": 5849}
            if any(stats["nodes_by_type"].get(k) != v for k, v in expected.items()):
                raise ValueError("Atlas entity counts differ from the reported snapshot")

        rights = read_json(authorization)
        if (
            rights.get("atlas_preview_sha256") != atlas["checksums"]["preview.json"]
            or rights.get("baseline_preview_sha256") != baseline["checksums"]["preview.json"]
            or rights.get("purpose") != "private_research_snapshot"
            or not all(rights.get(k) for k in ("reference", "reviewed_by", "field_scope"))
        ):
            raise ValueError("Private research authorization must cover both snapshots and derived files")
        if not subset and rights.get("identities_sha256") != sha256(identities):
            raise ValueError("Identity review does not match authorization")
        graph, discovery, crosswalk, unmatched = merge(
            read_preview(base_path / "preview.json"),
            read_preview(received / "preview.json"),
            output.name,
            read_json(identities) if identities else {},
        )
        stage = scratch / "candidate"
        stage.mkdir()
        audit = {
            "parents": [baseline, atlas],
            "crosswalk": crosswalk,
            "atlas_ids_without_baseline_match": unmatched,
            "subset_trial": subset,
            "discovery_count": len(discovery),
            "semantic_origin_counts": dict(Counter(row["integration_origin"] for row in graph["edges"])),
        }
        atomic_json(stage / "discovery_audit.json", audit)
        atomic_json(stage / "discovery.json", discovery)
        manifest = export_run(
            stage,
            graph,
            configuration={"seed": seed, "authorization_sha256": sha256(authorization)},
            sources=[baseline["id"], atlas["id"]],
            code_commit=revision,
            rights="Private research handling only. Source rights retained.",
            extra_files=("discovery.json",),
            lifecycle="atlas_integration_candidate",
        )
        verify_run(stage)
        rng = Random(seed)
        selected = {
            k: rng.sample(graph[k], min(n, len(graph[k]))) for k, n in (("nodes", 100), ("edges", 200))
        }
        # Keep statistics from the simple random sample distinct from stratified review rows.
        for name, sample in (("random", selected), ("stratified", graph)):
            entity_rows, edge_rows = review_rows(
                sample, seed, names={n["id"]: n["name"] for n in graph["nodes"]}
            )
            for kind, rows in (("entities", entity_rows), ("edges", edge_rows)):
                if rows:
                    write_table(stage / f"{name}_{kind}.csv", rows)
        atomic_json(
            stage / "sample_lock.json",
            {
                "preview_sha256": manifest["checksums"]["preview.json"],
                "seed": seed,
                "checksums": {p.name: sha256(p) for p in sorted(stage.glob("*_*.csv"))},
            },
        )
        stage.rename(output)
        return manifest["record_counts"]
