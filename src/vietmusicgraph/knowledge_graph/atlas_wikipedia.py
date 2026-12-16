"""Wikipedia-only Neo4j projection of the local music preview."""

import hashlib
import re
from collections import defaultdict
from urllib.parse import urlsplit


def graph_id(identifier):
    if not identifier.startswith("itunes:"):
        return identifier
    return "atlas:ref:" + hashlib.sha256(identifier.encode()).hexdigest()[:32]


def projection(preview):
    sources = defaultdict(set)
    edges = []
    for row in preview["edges"]:
        if row["storage_rights"] != "CC-BY-SA_attribution_required" or urlsplit(
            row["source_url"]
        ).hostname not in {"vi.wikipedia.org", "en.wikipedia.org"}:
            continue
        for end in ["source", "target"]:
            sources[row[end]].add(row["source_url"])
        edge = {
            **row,
            "source": graph_id(row["source"]),
            "target": graph_id(row["target"]),
            "atlas_edge_id": row["edge_id"],
        }
        edge.pop("edge_id")
        if "evidence" in edge:
            edge["evidence"] = re.sub(r"itunes:artist:\d+", lambda m: graph_id(m[0]), edge["evidence"])
        edges.append(edge)
    nodes = []
    for n in preview["nodes"]:
        if n["id"] not in sources:
            continue
        row = {
            k: n[k]
            for k in [
                "type",
                "name",
                "run_id",
                "wikipedia_url",
                "source_pageid",
                "source_revid",
                "profile_facts",
                "wiki_revision",
            ]
            if n.get(k)
        }
        if n.get("wiki_aliases"):
            row["aliases"] = n["wiki_aliases"]
        nodes.append(dict(row, id=graph_id(n["id"]), source_urls=sorted(sources[n["id"]])))
    return dict(run_id=preview["run_id"], scope=preview["scope"], nodes=nodes, edges=edges)
