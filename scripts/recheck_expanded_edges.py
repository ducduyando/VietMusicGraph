"""Reopen only the unresolved entries from the frozen random edge sample."""

import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
import requests

from evaluate_expanded_quality import (
    apple_row,
    contains_name,
    get_catalog,
    key,
    lock_samples,
    names,
    statistics,
    surfaces,
    verify_edge,
)
from vietmusicgraph.core.io import read_json
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.knowledge_graph.schema import relationship_key
from vietmusicgraph.knowledge_graph.snapshot import read_preview, verify_run
from vietmusicgraph.preprocessing.atlas_wiki import CATEGORIES, GENRES, base, fields, genres
from vietmusicgraph.workflows.atlas_integration import merge, recording_credit_supported


def rows(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def source_page(api, revision):
    try:
        response = requests.get(
            api,
            params={
                "action": "query",
                "prop": "revisions",
                "revids": revision,
                "rvprop": "ids|content",
                "rvslots": "main",
                "format": "json",
                "formatversion": 2,
            },
            timeout=10,
            headers={"User-Agent": "VietMusicGraph/0.2 locked-edge-verification"},
        )
        response.raise_for_status()
        page = response.json()["query"]["pages"][0]
        version = page["revisions"][0]
        if str(version["revid"]) == revision:
            return page["title"], version["slots"]["main"]["content"]
    except (requests.RequestException, KeyError, IndexError, ValueError):
        pass
    return "", ""


def direct_wikipedia(edge, artist, product, body):
    soup = BeautifulSoup(body, "html.parser")
    target = re.search(r":table:(\d+):row:(\d+)(?::col:(\d+))?", edge["source_record"])
    if not target:
        return None
    try:
        table = soup.find_all("table")[int(target[1]) - 1]
        trs = table.find_all("tr")
        row = trs[int(target[2]) - 1]
        section = table.find_previous(["h2", "h3", "h4"]).get_text(" ", strip=True)
    except (IndexError, AttributeError):
        return None
    texts = [c.get_text(" ", strip=True) for c in row.find_all(["td", "th"], recursive=False)]
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    relation = edge["relation"]
    if relation == "CONTESTANT_IN" and target[3]:
        season = product["name"].rsplit(" ", 1)
        col = int(target[3]) - 1
        if (
            len(season) == 2
            and key(section) == "mùa " + season[1]
            and "rap việt" in key(title)
            and 0 <= col < len(texts)
            and contains_name(texts[col], surfaces(artist))
            and key(texts[0]) == "vòng chinh phục"
        ):
            return "Wikipedia revision: contestant listed in the cited season audition roster cell"
    if relation == "AFFILIATED_WITH" and target[3] and "rap việt" in key(title):
        scope = re.fullmatch(r"Team (.+) — Rap Việt mùa (\d+)", product["name"])
        headers = [c.get_text(" ", strip=True) for c in trs[0].find_all("th", recursive=False)]
        col = int(target[3]) - 1
        if (
            scope
            and key(section) == "mùa " + scope[2]
            and col < len(headers)
            and key(headers[col]) == "đội " + key(scope[1])
            and key(scope[1]) in surfaces(artist)
        ):
            return "Wikipedia revision: team column names this artist as coach in the referenced season"
    if relation == "CONTAINS":
        stage = re.fullmatch(r"live stage (\d+) .+ — (.+)", artist["name"], re.I)
        plain_title = " ".join(re.findall(r"\w+", key(title)))
        if stage and key(stage[2]) in plain_title and key(section).startswith("live stage " + stage[1] + " "):
            for cell in texts:
                song = re.match(r'^["“](.+?)["”](?:\s+\(|$)', cell)
                if song and key(song[1]) in surfaces(product):
                    return (
                        "Wikipedia revision: exact quoted title in the corresponding programme and stage row"
                    )
    if relation == "PERFORMED" and "live stage" in key(section):
        for cell in texts:
            match = re.fullmatch(r'["“](.+?)["”]\s+\((.+)\)', cell)
            if (
                match
                and key(match[1]) in surfaces(product)
                and any(key(credit) in surfaces(artist) for credit in match[2].split(","))
            ):
                return "Wikipedia revision: artist is listed in the exact song performance row"
    return None


def article_genre(artist, genre):
    url = artist.get("wikipedia_url", "")
    if urlsplit(url).hostname != "vi.wikipedia.org":
        return None
    try:
        response = requests.get(
            url, timeout=10, headers={"User-Agent": "VietMusicGraph/0.2 locked-edge-verification"}
        )
        response.raise_for_status()
    except requests.RequestException:
        return None
    if urlsplit(response.url).hostname != "vi.wikipedia.org":
        return None
    page = BeautifulSoup(response.content, "html.parser")
    title = page.select_one("#firstHeading")
    if not title or base(title.get_text(" ", strip=True)) not in surfaces(artist):
        return None
    for pair in page.select(".infobox tr"):
        label, value = pair.find("th"), pair.find("td")
        if label and value and key(label.get_text(" ", strip=True)) in {"thể loại", "dòng nhạc", "genre"}:
            for token in re.split(r"[,;•|\n]", value.get_text("\n", strip=True)):
                term = key(token)
                if term and key(GENRES.get(term, token)) in surfaces(genre):
                    return "Current Wikipedia article independently identifies the artist and lists the genre in its infobox"
    for entry in page.select("#mw-normal-catlinks li"):
        category = entry.get_text(" ", strip=True)
        if category in CATEGORIES and key(CATEGORIES[category]) in surfaces(genre):
            return "Current Wikipedia article identifies the artist and has an explicit genre category"
    return None


def recheck(args):
    for path in (args.baseline, args.atlas):
        verify_run(path)
    atlas = read_preview(args.atlas / "preview.json")
    graph, _, crosswalk, _ = merge(
        read_preview(args.baseline / "preview.json"), atlas, "atlas-conditional", {}
    )
    data = args.data
    digest = sha256(json.dumps(graph, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    if digest != read_json(data / "expanded_manifest.json")["candidate_sha256"]:
        raise ValueError("Research graph differs from the locked expanded candidate")
    random, _, _ = lock_samples(graph, read_json(data / "sample_lock_receipt.json"))
    reviewed = rows(data / "edge_reviews.csv")
    queue = [r for r in reviewed if r["cohort"] == "random_edges" and r["decision"] == "Uncertain"]
    if len(queue) != 31:
        raise ValueError("Expected the 31 original unresolved decisions")
    atlas_nodes = {n["id"]: n for n in atlas["nodes"]}
    nodes = {n["id"]: n for n in graph["nodes"]}
    originals = {}
    for edge in atlas["edges"]:
        if edge["attribution_method"] != "itunes_explicit_credit":
            continue
        a, b = atlas_nodes[edge["source"]], atlas_nodes[edge["target"]]
        mapped = {**edge, "source": crosswalk[a["id"]], "target": crosswalk[b["id"]]}
        originals[(relationship_key(mapped), edge["source_record"])] = (edge, a, b)
    matched = {}
    for row in queue:
        e = random[int(row["sample_index"]) - 1]
        c = originals.get((relationship_key(e), e["source_record"]))
        if c and recording_credit_supported(*c):
            matched[row["sample_index"]] = c[1:]
    sample_edges = [random[int(r["sample_index"]) - 1] for r in queue]
    inputs = [nodes[e[k]] for e in sample_edges for k in ("source", "target")]
    inputs.extend(n for pair in matched.values() for n in pair)
    catalog, wiki, _ = get_catalog(args.root, inputs, sample_edges, True)
    updates = []
    for row, edge in zip(queue, sample_edges, strict=True):
        a, b = (nodes[edge[k]] for k in ("source", "target"))
        reason = None
        if row["sample_index"] in matched:
            original_artist, original_track = matched[row["sample_index"]]
            credit, track = apple_row(original_artist, catalog), apple_row(original_track, catalog)
            if credit and track and (key(credit["artistName"]), edge["relation"]) in names(track):
                reason = (
                    "Exact source artist and track IDs via Atlas crosswalk; source lists the recording role"
                )
            elif (
                track
                and str(track.get("artistId")) == str(original_artist["itunes_artist_id"])
                and (
                    (key(track["artistName"]), edge["relation"]) in names(track)
                    and key(track["artistName"]) in surfaces(original_artist)
                )
            ):
                reason = "Exact track ID and title; recording supplies matching primary artist ID and name"
        if edge["source_url"] in wiki and not reason:
            reason = direct_wikipedia(edge, a, b, wiki[edge["source_url"]])
        if edge["relation"] == "HAS_GENRE" and "wikipedia.org" in edge["source_url"] and not reason:
            revision = re.search(r"oldid=(\d+)", edge["source_record"])
            if revision:
                title, text = source_page("https://vi.wikipedia.org/w/api.php", revision[1])
                credited = genres(fields(text), text)
                if title and base(title) in surfaces(a) and surfaces(b) & {key(k) for k in credited}:
                    reason = "Original Wikipedia revision identifies the artist and states the genre"
            if not reason:
                reason = article_genre(a, b)
        if not reason:
            decision, evidence = verify_edge(edge, a, b, catalog, wiki)
            if decision == "Correct":
                reason = evidence
        if reason:
            row.update(decision="Correct", reason=reason)
        updates.append(dict(row))
    args.output.mkdir(parents=True, exist_ok=False)
    write_table(args.output / "expanded_edge_recheck.csv", updates)
    write_table(args.output / "edge_reviews.csv", reviewed)
    group = [r for r in reviewed if r["cohort"] == "random_edges"]
    summary = [
        statistics("working_edges", group),
        statistics("strict_edges", [r for r in group if r["policy"] == "strict"]),
        statistics("working_only_edges", [r for r in group if r["policy"] == "working_only"]),
    ]
    old = rows(data / "quality_metrics.csv")
    summary += [r for r in old if r["scope"] == "entities"]
    for axis in ("origin", "predicate", "source"):
        for value in sorted({r[axis] for r in group}):
            summary.append(statistics(f"random_edges/{axis}/{value}", [r for r in group if r[axis] == value]))
    summary.extend(r for r in old if r["scope"].startswith("stratified_additions/"))
    write_table(args.output / "quality_metrics.csv", summary)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for arg in ("root", "baseline", "atlas", "data", "output"):
        cli.add_argument("--" + arg, type=Path, required=True)
    recheck(cli.parse_args())
