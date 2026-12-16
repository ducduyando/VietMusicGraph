"""Compile compact span annotations into the reference CSV format used by the scorers.

Annotation file format, one block per sample:

    ## <sample_id>
    E <surface> | <type> [| <occurrence indices, 1-based, comma separated>]
    = <alias surface> | <cluster surface>
    L <surface> | <catalogue id or UNRESOLVED>
    R <relation> | <source surface> | <target surface>

Every exact, case-sensitive, word-bounded occurrence of an entity surface is a mention unless
indices restrict it. Longer surfaces are placed first and shorter overlapping ones are skipped.
Aliases join one identity cluster. Relation endpoints are the first mention of each cluster.
"""

import argparse
import csv
import json
from pathlib import Path
import re

import yaml

from vietmusicgraph.core.io import atomic_json, read_json, sha256
from vietmusicgraph.enrichment.music_extraction import Dictionary

FOCUS = ("WROTE_EXCLUSIVELY_FOR", "PERFORMED_WITH", "MANAGED_BY", "COACHED_BY")
FIELDS = [
    "sample_id",
    "document_id",
    "source_url",
    "split",
    "selection",
    "text",
    "entities_json",
    "links_json",
    "relations_json",
    "clusters_json",
    "is_negative",
    "reviewer",
    "reviewed_at",
    "review_status",
]


def parse(path):
    blocks, current = {}, None
    for number, raw in enumerate(path.read_text(encoding="utf8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#") and not line.startswith("## "):
            continue
        if line.startswith("## "):
            current = line[3:].split()[0]
            if current in blocks:
                raise ValueError(f"line {number}: duplicate block {current}")
            blocks[current] = {"E": [], "=": [], "L": [], "R": []}
            continue
        tag, _, rest = line.partition(" ")
        if current is None or tag not in "E=LR" or len(tag) != 1:
            raise ValueError(f"line {number}: cannot parse {raw!r}")
        blocks[current][tag].append([part.strip() for part in rest.split("|")])
    return blocks


def occurrences(text, surface):
    pattern = r"(?<!\w)" + re.escape(surface) + r"(?!\w)"
    return [(m.start(), m.end()) for m in re.finditer(pattern, text)]


def compile_sample(sample, block, dictionary, schema):
    text = sample["text"]
    sid = sample["sample_id"]
    entries = []
    for parts in block["E"]:
        surface, kind = parts[0], parts[1]
        if kind not in schema["entities"]:
            raise ValueError(f"{sid}: unknown type {kind}")
        found = occurrences(text, surface)
        if not found:
            raise ValueError(f"{sid}: surface not found {surface!r}")
        if len(parts) > 2 and parts[2]:
            wanted = [int(x) for x in parts[2].split(",")]
            if max(wanted) > len(found):
                raise ValueError(f"{sid}: occurrence index beyond matches for {surface!r}")
            found = [found[i - 1] for i in wanted]
        entries.extend((start, end, kind, surface) for start, end in found)
    taken, mentions = [], []
    for start, end, kind, surface in sorted(entries, key=lambda e: (-(e[1] - e[0]), e[0])):
        if any(start < b and a < end for a, b in taken):
            continue
        taken.append((start, end))
        mentions.append((start, end, kind, surface))
    mentions.sort()
    cluster = {}
    for alias, head in block["="]:
        cluster[alias] = head

    def root(surface):
        seen = set()
        while surface in cluster and surface not in seen:
            seen.add(surface)
            surface = cluster[surface]
        return surface

    spans, by_cluster = [], {}
    for i, (start, end, kind, surface) in enumerate(mentions, 1):
        ident = f"e{i}"
        spans.append({"id": ident, "start": start, "end": end, "text": surface, "type": kind})
        by_cluster.setdefault((root(surface), kind), []).append(ident)
    overrides = {surface: target for surface, target in block["L"]}
    links = []
    clusters = []
    for (head, kind), members in by_cluster.items():
        surfaces = {s["text"] for s in spans if s["id"] in members}
        override = {overrides[s] for s in surfaces if s in overrides}
        if len(override) > 1:
            raise ValueError(f"{sid}: conflicting link overrides for {head}")
        if override:
            target = override.pop()
        else:
            resolved = {dictionary.resolve(s, kind, fuzzy=False)[0] for s in surfaces} - {None}
            target = resolved.pop() if len(resolved) == 1 else "UNRESOLVED"
        links.extend({"entity": m, "target": target} for m in members)
        clusters.append({"cluster": head, "type": kind, "members": members, "target": target})
    relations = []
    span_by_id = {s["id"]: s for s in spans}
    for kind, left, right in block["R"]:
        if kind not in FOCUS:
            raise ValueError(f"{sid}: relation outside focus {kind}")
        source_kinds, target_kind = schema["relations"][kind]
        ends = []
        for surface, allowed in ((left, source_kinds), (right, [target_kind])):
            options = [
                members[0]
                for (head, k), members in by_cluster.items()
                if head == root(surface) and k in allowed
            ]
            if len(options) != 1:
                raise ValueError(f"{sid}: endpoint {surface!r} for {kind} is missing or ambiguous")
            ends.append(options[0])
        if span_by_id[ends[0]]["start"] == span_by_id[ends[1]]["start"]:
            raise ValueError(f"{sid}: self relation")
        relations.append({"type": kind, "source": ends[0], "target": ends[1]})
    return {
        "sample_id": sid,
        "document_id": sample["document_id"],
        "source_url": sample["source_url"],
        "split": sample["split"],
        "selection": sample["selection"],
        "text": text,
        "entities_json": json.dumps(spans, ensure_ascii=False),
        "links_json": json.dumps(links, ensure_ascii=False),
        "relations_json": json.dumps(relations, ensure_ascii=False),
        "clusters_json": json.dumps(clusters, ensure_ascii=False),
        "is_negative": "false" if relations else "true",
        "reviewer": "AI-assisted reference (Claude), pending author confirmation",
        "reviewed_at": "2026-12-16",
        "review_status": "COMPLETE",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--windows", type=Path, required=True)
    parser.add_argument("--annotations", type=Path, required=True)
    parser.add_argument("--catalogue", type=Path, required=True)
    parser.add_argument("--split", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    schema = yaml.safe_load(Path("configs/graph_schema.yaml").read_text(encoding="utf8"))
    dictionary = Dictionary(read_json(args.catalogue))
    samples = [json.loads(x) for x in args.windows.read_text(encoding="utf8").splitlines()]
    blocks = parse(args.annotations)
    missing = [s["sample_id"] for s in samples if s["sample_id"] not in blocks]
    extra = sorted(set(blocks) - {s["sample_id"] for s in samples})
    if missing or extra:
        raise ValueError(f"missing {missing} extra {extra}")
    rows = [
        compile_sample({**s, "split": args.split}, blocks[s["sample_id"]], dictionary, schema)
        for s in samples
    ]
    with args.output.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    lock = {
        "reference_sha256": sha256(args.output),
        "annotations_sha256": sha256(args.annotations),
        "windows_sha256": sha256(args.windows),
        "catalogue_sha256": sha256(args.catalogue),
        "samples": len(rows),
        "relations": sum(len(json.loads(r["relations_json"])) for r in rows),
        "mentions": sum(len(json.loads(r["entities_json"])) for r in rows),
        "annotation": "AI-assisted reference written before any system output on this split; author confirmation pending",
    }
    atomic_json(args.output.with_suffix(".lock.json"), lock)
    print(json.dumps(lock, ensure_ascii=False))


if __name__ == "__main__":
    main()
