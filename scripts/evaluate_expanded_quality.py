"""Verify the locked expanded-graph sample against independent source records."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from math import sqrt
from pathlib import Path
from random import Random
import re
from urllib.parse import parse_qs, urlsplit

from bs4 import BeautifulSoup
import requests

from vietmusicgraph.core.io import atomic_json, read_json
from vietmusicgraph.core.rights import UsagePolicy
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.evaluation.graph_quality import eligibility, source_name, stratified
from vietmusicgraph.ingestion.adapters.itunes import FIELDS, RateLimiter
from vietmusicgraph.knowledge_graph.identifiers import genre_name
from vietmusicgraph.knowledge_graph.schema import relationship_id
from vietmusicgraph.knowledge_graph.snapshot import read_preview, to_snapshot, verify_run
from vietmusicgraph.preprocessing.atlas_wiki import GENRES, key
from vietmusicgraph.workflows.atlas_expand import names
from vietmusicgraph.workflows.atlas_integration import merge

APPLE_IDS = {
    "Artist": ("itunes_artist_id", "artistId", "artistName"),
    "Song": ("itunes_track_id", "trackId", "trackName"),
    "Album": ("itunes_collection_id", "collectionId", "collectionName"),
}


def lock_samples(graph, receipt):
    seed = receipt["seed"]
    rng = Random(seed)
    edges = rng.sample(graph["edges"], receipt["random_edge_count"])
    nodes = rng.sample(graph["nodes"], receipt["random_entity_count"])
    extra = stratified(
        [edge for edge in graph["edges"] if edge["integration_origin"] == "atlas"],
        lambda edge: (edge["relation"], source_name(edge["source_url"])),
        receipt["stratified_new_edge_count"],
        seed,
    )
    for field, values in (
        ("edge_lock", map(relationship_id, edges)),
        ("entity_lock", (n["id"] for n in nodes)),
        ("stratified_lock", map(relationship_id, extra)),
    ):
        if sha256("\n".join(values).encode()).hexdigest() != receipt[field]:
            raise ValueError(f"Locked sample mismatch: {field}")
    return edges, nodes, extra


def surfaces(node):
    values = [node["name"]]
    for field in ("title", "aliases", "wiki_aliases"):
        value = node.get(field) or []
        values.extend(value.split("|") if isinstance(value, str) else value)
    return {
        key(re.sub(r"\s+\((?:ca sĩ|nhạc sĩ|rapper|singer|musician)\)$", "", s, flags=re.I))
        for s in values
        if s.strip()
    }


def apple_row(node, indexed):
    field, id_key, name_key = APPLE_IDS.get(node["type"], ("", "", ""))
    identifier = str(node.get(field) or "")
    for row in indexed.get((id_key, identifier), []):
        if key(row.get(name_key) or "") in surfaces(node):
            return row
    return None


def apple_index(records):
    indexed = {}
    for row in records:
        # Tracks repeat their album and artist IDs. Only index the record's own identity.
        field = {"track": "trackId", "collection": "collectionId", "artist": "artistId"}.get(
            row.get("wrapperType")
        )
        if field and row.get(field):
            indexed.setdefault((field, str(row[field])), []).append(row)
    return indexed


def get_catalog(root, nodes, edges, lookup):
    cached = []
    wiki = {}
    for path in (root / "results").glob("*quality*/source_cache.json"):
        for url, saved in read_json(path).items():
            body = saved.get("body")
            if not body:
                continue
            if url.startswith("apple-"):
                cached.extend(json.loads(body).get("results", []))
            elif urlsplit(url).hostname == "vi.wikipedia.org":
                wiki[url] = body
    indexed = apple_index(cached)
    wanted = sorted(
        {
            str(node.get(APPLE_IDS.get(node["type"], ("", "", ""))[0]))
            for node in nodes
            if node.get(APPLE_IDS.get(node["type"], ("", "", ""))[0])
        }
        - {i for _, i in indexed}
    )
    errors = wiki_errors = 0
    wiki_urls = sorted(
        {
            e["source_url"]
            for e in edges
            if source_name(e["source_url"]) == "vi.wikipedia.org"
            and parse_qs(urlsplit(e["source_url"]).query).get("oldid")
        }
        - wiki.keys()
    )
    if lookup:
        # Look up only IDs already locked for evaluation. No searches or catalog expansion.
        policy = UsagePolicy.load(Path("configs/source_rights.yaml"))
        policy.require("itunes", "catalog_memory")
        limiter = RateLimiter(root / "data/cache/itunes-rate.state")
        for start in range(0, len(wanted), 25):
            limiter.acquire()
            try:
                response = requests.get(
                    "https://itunes.apple.com/lookup",
                    params={"country": "vn", "id": ",".join(wanted[start : start + 25])},
                    timeout=12,
                )
                response.raise_for_status()
                cached.extend(
                    {k: v for k, v in row.items() if k in FIELDS} for row in response.json()["results"]
                )
            except (requests.RequestException, KeyError, ValueError):
                errors += 1
        policy.require("wikipedia", "catalog_memory")
        for url in wiki_urls:
            try:
                response = requests.get(
                    url, headers={"User-Agent": "VietMusicGraph/0.2 (locked research sample)"}, timeout=8
                )
                response.raise_for_status()
                wiki[url] = response.text
            except requests.RequestException:
                wiki_errors += 1
    return (
        apple_index(cached),
        wiki,
        {
            "missing_apple_ids_before_lookup": len(wanted),
            "failed_lookup_batches": errors,
            "live_lookup_enabled": lookup,
            "wikipedia_pages_available": len(wiki),
            "failed_wikipedia_revision_requests": wiki_errors,
        },
    )


def wikipedia_node(node, wiki):
    # Page titles can independently support typed subjects. A heading alone
    # does not identify a song, team, or stage mentioned elsewhere on the page.
    markers = {
        "Artist": ("ca sĩ", "nhạc sĩ", "rapper", "singer", "musician"),
        "Competition": ("chương trình", "cuộc thi"),
    }
    for url in node.get("source_urls") or []:
        if url not in wiki or node["type"] not in markers:
            continue
        page = BeautifulSoup(wiki[url], "html.parser")
        heading = page.select_one("#firstHeading")
        if not heading:
            continue
        title = heading.get_text(" ", strip=True)
        stem = re.sub(r"\s+\([^()]+\)$", "", title)
        lead = page.select_one(".mw-parser-output > p, .mw-content-ltr p")
        description = lead.get_text(" ", strip=True) if lead else ""
        if key(stem) in surfaces(node) and any(
            key(m) in key(title + " " + description) for m in markers[node["type"]]
        ):
            return url, title
    return None


def contains_name(text, candidates):
    return any(re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", key(text)) for name in candidates)


def verify_wikipedia_edge(edge, a, b, body):
    page = BeautifulSoup(body, "html.parser")
    heading = page.select_one("#firstHeading")
    title = heading.get_text(" ", strip=True) if heading else ""
    relation = edge["relation"]
    if relation in {"AFFILIATED_WITH", "HAS_GENRE"} and contains_name(title, surfaces(a)):
        labels = {
            "AFFILIATED_WITH": {"nhóm nhạc", "ban nhạc", "associated acts", "nhóm nhạc hợp tác"},
            "HAS_GENRE": {"thể loại", "dòng nhạc", "genre"},
        }
        for row in page.select("table.infobox tr"):
            label, value = row.find("th"), row.find("td")
            if not label or not value or key(label.get_text(" ", strip=True)) not in labels[relation]:
                continue
            content = value.get_text(" ", strip=True)
            terms = {key(GENRES.get(key(term), term)) for term in re.split(r"[,;•|]", content)}
            if (relation == "AFFILIATED_WITH" and contains_name(content, surfaces(b))) or terms & surfaces(b):
                return (
                    "Correct",
                    "Exact Wikipedia revision identifies subject and explicit typed infobox value",
                )
        if relation == "HAS_GENRE":
            for anchor in page.select("#mw-normal-catlinks a"):
                category = key(anchor.get_text(" ", strip=True))
                if any(
                    category.startswith(prefix + name) and category.endswith(" việt nam")
                    for name in surfaces(b)
                    for prefix in ("ca sĩ ", "nhạc sĩ ")
                ):
                    return (
                        "Correct",
                        "Exact Wikipedia revision identifies subject and explicit genre category",
                    )
    position = re.search(r":table:(\d+):row:(\d+)(?::col:(\d+))?", edge["source_record"])
    if not position:
        return None
    table_index, row_index = (int(position[i]) - 1 for i in (1, 2))
    tables = page.find_all("table")
    if table_index >= len(tables):
        return None
    table = tables[table_index]
    rows = table.find_all("tr")
    if row_index >= len(rows):
        return None
    row = rows[row_index]
    section = table.find_previous(["h2", "h3", "h4", "h5"])
    context = (section.get_text(" ", strip=True) if section else "") + " " + title
    if relation == "CONTESTANT_IN" and position[3]:
        cells = row.find_all(["td", "th"], recursive=False)
        col = int(position[3]) - 1
        if (
            col < len(cells)
            and contains_name(context, surfaces(b))
            and contains_name(cells[col].get_text(" ", strip=True), surfaces(a))
        ):
            return "Correct", "Named contestant occurs in the cited table cell of the matching season"
    if relation == "CONTAINS" and "wikipedia_structured_stage_table" == edge["attribution_method"]:
        scope = a["name"].rsplit(" — ", 1)
        if len(scope) == 2 and contains_name(title, {key(scope[1])}):
            number = re.search(r"stage\s+(\d+)", key(scope[0]))
            stage_context = section.get_text(" ", strip=True) if section else ""
            if number and re.search(r"\bstage\s+" + number[1] + r"\b", key(stage_context)):
                for cell in row.find_all("td", recursive=False):
                    if key(cell.get_text(" ", strip=True)).strip('“”"') in surfaces(b):
                        return (
                            "Correct",
                            "Cited stage table has the exact song cell in the identified programme",
                        )
    return None


def verify_edge(edge, a, b, indexed, wiki):
    relation = edge["relation"]
    left, right = apple_row(a, indexed), apple_row(b, indexed)
    if relation == "CONTAINS" and a["type"] == "Album" and b["type"] == "Song" and left and right:
        actual, claimed = str(right.get("collectionId") or ""), str(left["collectionId"])
        if actual and actual == claimed:
            return (
                "Correct",
                "Apple recording and collection IDs and titles match; recording lists collection ID",
            )
    if (
        relation in {"PERFORMED", "FEATURED_ON"}
        and a["type"] == "Artist"
        and b["type"] == "Song"
        and left
        and right
    ):
        artist = key(left["artistName"])
        literal = names(right)
        if (artist, relation) in literal:
            return (
                "Correct",
                "Artist and recording independently matched by ID and title; explicit credited role",
            )
    if relation == "RELEASED" and a["type"] == "Artist" and b["type"] == "Album" and left and right:
        if left["artistId"] == right.get("artistId") and key(left["artistName"]) == key(
            right.get("artistName", "")
        ):
            return "Correct", "Apple collection is explicitly credited to the matched primary artist ID"
    if relation == "HAS_GENRE" and left:
        if key(genre_name(left.get("primaryGenreName", ""))) in surfaces(b):
            return "Correct", "Catalog entity ID and title match; source explicitly supplies the genre"
    if edge["source_url"] in wiki:
        result = verify_wikipedia_edge(edge, a, b, wiki[edge["source_url"]])
        if result:
            return result
    return (
        "Uncertain",
        "Source record unavailable, or does not independently resolve both endpoints and claimed role",
    )


def interval(correct, n):
    if not n:
        return None, None, None
    p, z = correct / n, 1.95996398454
    d = 1 + z * z / n
    center = (p + z * z / (2 * n)) / d
    half = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return p, max(0, center - half), min(1, center + half)


def statistics(scope, rows):
    counts = Counter(row["decision"] for row in rows)
    point, low, high = interval(counts["Correct"], len(rows))
    return {
        "scope": scope,
        "n": len(rows),
        "correct": counts["Correct"],
        "incorrect": counts["Incorrect"],
        "uncertain": counts["Uncertain"],
        "confirmed_fraction": point,
        "wilson95_low": low,
        "wilson95_high": high,
    }


def run(args):
    for path in (args.baseline, args.atlas):
        verify_run(path)
    graph, discovery, _, _ = merge(
        read_preview(args.baseline / "preview.json"),
        read_preview(args.atlas / "preview.json"),
        "atlas-conditional",
        {},
    )
    to_snapshot(graph)
    identity = sha256(json.dumps(graph, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    if identity != read_json(args.experiment)["qa_identity"]["candidate_sha256"]:
        raise ValueError("Expanded quality target differs from the SNA/QA candidate")
    receipt = read_json(args.lock)
    edges, entities, extra = lock_samples(graph, receipt)
    nodes = {n["id"]: n for n in graph["nodes"]}
    targets = {n["id"] for n in entities} | {e[k] for e in edges + extra for k in ("source", "target")}
    catalog, wiki, sources = get_catalog(
        args.root, [nodes[i] for i in sorted(targets)], edges + extra, args.lookup
    )
    edge_rows = []
    for cohort, sample in (("random_edges", edges), ("stratified_additions", extra)):
        for e in sample:
            a, b = (nodes[e[k]] for k in ("source", "target"))
            decision, reason = verify_edge(e, a, b, catalog, wiki)
            edge_rows.append(
                {
                    "cohort": cohort,
                    "sample_index": len(edge_rows) + 1,
                    "predicate": e["relation"],
                    "policy": eligibility(e),
                    "origin": e["integration_origin"],
                    "decision": decision,
                    "reason": reason,
                    "source": source_name(e["source_url"]),
                }
            )
    entity_rows = []
    for node in entities:
        apple = apple_row(node, catalog)
        article = wikipedia_node(node, wiki)
        reason = (
            "Catalog record independently matches entity type, external ID and name"
            if apple
            else "Cached Wikipedia identifies the subject and type"
            if article
            else "Matching independently retrieved typed source record unavailable"
        )
        entity_rows.append(
            {
                "sample_index": len(entity_rows) + 1,
                "type": node["type"],
                "origin": node["integration_origin"],
                "decision": "Correct" if apple or article else "Uncertain",
                "reason": reason,
                "source": "itunes.apple.com"
                if apple
                else source_name(article[0] if article else next(iter(node.get("source_urls") or []), "")),
            }
        )
    random = [e for e in edge_rows if e["cohort"] == "random_edges"]
    output = args.output
    output.mkdir(parents=True, exist_ok=False)
    write_table(output / "edge_reviews.csv", edge_rows)
    write_table(output / "entity_reviews.csv", entity_rows)
    summary = [
        statistics("working_edges", random),
        statistics("strict_edges", [e for e in random if e["policy"] == "strict"]),
        statistics("working_only_edges", [e for e in random if e["policy"] == "working_only"]),
        statistics("entities", entity_rows),
    ]
    for axis in ("origin", "predicate", "source"):
        for value in sorted({e[axis] for e in random}):
            summary.append(
                statistics(f"random_edges/{axis}/{value}", [e for e in random if e[axis] == value])
            )
    summary.extend(
        statistics(
            f"stratified_additions/{rel}",
            [e for e in edge_rows if e["cohort"] == "stratified_additions" and e["predicate"] == rel],
        )
        for rel in sorted({e["relation"] for e in extra})
    )
    write_table(output / "quality_metrics.csv", summary)
    atomic_json(
        output / "expanded_manifest.json",
        {
            "candidate_sha256": identity,
            "parents": {
                k: sha256((p / "manifest.json").read_bytes()).hexdigest()
                for k, p in (("baseline", args.baseline), ("atlas", args.atlas))
            },
            "nodes_by_type": dict(Counter(n["type"] for n in graph["nodes"])),
            "edges_by_predicate": dict(Counter(e["relation"] for e in graph["edges"])),
            "edge_eligibility": dict(Counter(eligibility(e) for e in graph["edges"])),
            "discovery_assertions": len(discovery),
            "discovery_by_reason": dict(Counter(e["reason"] for e in discovery)),
            "sample": {
                key_: receipt[key_] for key_ in ("seed", "edge_lock", "entity_lock", "stratified_lock")
            },
            "source_verification": sources,
            "review_protocol": "Automated AI-assisted matching to independent source records; unresolved counted in denominator",
            "scope": "in-memory research candidate",
        },
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("root", "baseline", "atlas", "lock", "experiment", "output"):
        parser.add_argument("--" + arg, type=Path, required=True)
    parser.add_argument("--lookup", action="store_true")
    run(parser.parse_args())
