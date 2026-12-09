"""Collect supplementary career revisions and identity-anchored CC0 records."""

from argparse import ArgumentParser
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from time import sleep
from urllib.parse import unquote, urlsplit
from uuid import UUID

from vietmusicgraph.core.io import atomic_json, file_lock, read_json
from vietmusicgraph.enrichment.corpus_builder import jsonl
from vietmusicgraph.ingestion.adapters.wikipedia import WikipediaClient
from vietmusicgraph.ingestion.adapters.wikidata import WikipediaWikidataAdapter
from vietmusicgraph.ingestion.http import APIError, HTTPClient
from vietmusicgraph.preprocessing.normalize import match_key
from vietmusicgraph.preprocessing.text import article_text, digest, is_vietnamese
from vietmusicgraph.workflows.research_inputs import read_jsonl

AGENT = "VietMusicGraph/0.2 (https://github.com/ducduyando/VietMusicGraph)"


def wiki_title(url):
    parts = urlsplit(url or "")
    return (
        unquote(parts.path[6:]).replace("_", " ")
        if parts.hostname == "vi.wikipedia.org" and parts.path.startswith("/wiki/")
        else ""
    )


def values(entity, property_id):
    for claim in entity.get("claims", {}).get(property_id, ()):
        if claim.get("rank") == "deprecated":
            continue
        result = claim.get("mainsnak", {}).get("datavalue", {}).get("value")
        if result is not None:
            yield result


def collect(source, output, budget):
    old = read_jsonl(source / "data/canonical/corpus/documents.jsonl")
    original = {match_key(row["title"]) for row in old}
    nodes = [
        n for n in read_json(source / "data/snapshots/G0/preview.json")["nodes"] if n["type"] == "Artist"
    ]
    unique_names = Counter(match_key(n["name"]) for n in nodes)
    ordered = sorted(nodes, key=lambda n: (not bool(wiki_title(n.get("wikipedia_url"))), n["id"]))
    client = HTTPClient(request_budget=budget, retries=2, timeout=12, before_request=lambda: sleep(1.05))
    media = WikipediaClient(cache_dir=output / "mediawiki", http=client, user_agent=AGENT, ttl=10**9)
    wd = WikipediaWikidataAdapter(
        cache_dir=output / "mediawiki", http=client, user_agent=AGENT, max_requests=budget
    )
    statuses = Counter()
    with file_lock(output / ".sources.lock"):
        for node in ordered:
            title = wiki_title(node.get("wikipedia_url")) or node["name"]
            if match_key(title) in original or unique_names[match_key(node["name"])] != 1:
                continue
            checkpoint = output / "artist_checkpoints" / (digest(node["id"]) + ".json")
            if checkpoint.is_file():
                continue
            try:
                candidates = [
                    row
                    for row in media.identity_candidate(title)
                    if not row["missing"] and not row["disambiguation"]
                ]
                info = candidates[0] if len(candidates) == 1 else None
                qid = info.get("wikidata_qid") if info else None
                wiki = bool(wiki_title(node.get("wikipedia_url")))
                if not info:
                    atomic_json(checkpoint, {"status": "no_page"})
                    continue
                cc0, mbids = {}, []
                if qid and (wiki or match_key(info["title"]) == match_key(node["name"])):
                    entity = wd.entity(qid)
                    apple = node.get("itunes_artist_id") or (
                        node["id"].split(":")[-1] if node["id"].startswith("itunes:artist:") else ""
                    )
                    anchored = wiki or bool(apple and str(apple) in set(map(str, values(entity, "P2850"))))
                    if anchored:
                        cc0 = {
                            "qid": qid,
                            "revision": entity["lastrevid"],
                            "license": "CC0",
                            "genre": list(values(entity, "P136")),
                            "groups": list(values(entity, "P463")),
                        }
                        for value in values(entity, "P434"):
                            try:
                                mbids.append(str(UUID(value)))
                            except (ValueError, TypeError, AttributeError):
                                continue
                    wiki = anchored
                if not wiki:
                    atomic_json(checkpoint, {"status": "identity_unconfirmed", "title": info["title"]})
                    continue
                page = media.page(info["title"])
                if match_key(page.title) in original:
                    atomic_json(checkpoint, {"status": "existing_revision_topic", "wikidata": cc0})
                    continue
                text = article_text(page.html)
                if not is_vietnamese(text):
                    atomic_json(checkpoint, {"status": "filtered_non_vietnamese_or_short", "wikidata": cc0})
                    continue
                musicbrainz = []
                for mbid in sorted(set(mbids)):
                    try:
                        mb = client.json(
                            "GET",
                            f"https://musicbrainz.org/ws/2/artist/{mbid}",
                            params={"fmt": "json"},
                            headers={"User-Agent": AGENT},
                        )
                        if mb.get("id") == mbid:
                            musicbrainz.append(
                                {
                                    "id": mbid,
                                    "name": mb.get("name"),
                                    "type": mb.get("type"),
                                    "license": "CC0_core",
                                }
                            )
                    except APIError as exc:
                        statuses["musicbrainz_" + exc.category] += 1
                atomic_json(
                    checkpoint,
                    {
                        "status": "retained",
                        "wikidata": cc0,
                        "musicbrainz": musicbrainz,
                        "document": {
                            "document_id": f"viwiki:{page.pageid}:{page.revid}",
                            "source_page_id": page.pageid,
                            "source_revision": str(page.revid),
                            "title": page.title,
                            "text": text,
                            "revision_url": page.source_url,
                            "source_url": info["url"],
                            "related_entity_ids": [node["id"]],
                            "bound_artist_id": node["id"],
                            "source_rights": "CC-BY-SA_attribution_required",
                            "content_sha256": digest(text),
                            "retrieved_at": datetime.now(UTC).isoformat(),
                        },
                    },
                )
            except APIError as error:
                statuses[error.category] += 1
                if error.category in {
                    "pilot_request_budget_exhausted",
                    "rate_limited",
                    "retry_after_exceeds_budget",
                    "permission_error",
                }:
                    break
        receipts = [read_json(path) for path in sorted((output / "artist_checkpoints").glob("*.json"))]
        retained = {}
        for row in receipts:
            if row["status"] == "retained":
                doc = row["document"]
                retained.setdefault(doc["document_id"], doc)
        jsonl(output / "documents.jsonl", retained.values())
        result = {
            "requests": client.stats,
            "artist_status": dict(Counter(row["status"] for row in receipts)),
            "retained_documents": len(retained),
            "wikidata_records": sum(bool(row.get("wikidata")) for row in receipts),
            "musicbrainz_core_records": sum(len(row.get("musicbrainz", [])) for row in receipts),
            "request_errors": dict(statuses),
        }
        atomic_json(output / "summary.json", result)
    return result


def collect_structure(source, output):
    """Resolve CC0 records from already bound Vietnamese Wikipedia page identities."""
    graph = read_json(source / "data/snapshots/G0/preview.json")
    artists = {
        wiki_title(n.get("wikipedia_url")): n["id"]
        for n in graph["nodes"]
        if n["type"] == "Artist" and wiki_title(n.get("wikipedia_url"))
    }
    titles = sorted(artists)
    clock = HTTPClient(request_budget=180, retries=2, timeout=12, before_request=lambda: sleep(1.05))
    wiki = WikipediaClient(cache_dir=output / "metadata-api", user_agent=AGENT, http=clock)
    wd = WikipediaWikidataAdapter(cache_dir=output / "metadata-api", user_agent=AGENT, http=clock)
    mappings = {}
    for start in range(0, len(titles), 30):
        requested = titles[start : start + 30]
        response = wiki.query({"action": "query", "titles": "|".join(requested), "prop": "pageprops"})
        for page in response.get("query", {}).get("pages", []):
            qid = page.get("pageprops", {}).get("wikibase_item")
            if qid and page["title"] in artists:
                mappings[qid] = artists[page["title"]]
    entities = {}
    keys = sorted(mappings)
    for start in range(0, len(keys), 40):
        entities.update(wd.entities(keys[start : start + 40]))
    genre_targets = sorted(
        {
            g["id"]
            for entity in entities.values()
            for g in values(entity, "P136")
            if isinstance(g, dict) and g.get("id")
        }
    )
    labels = {}
    for start in range(0, len(genre_targets), 40):
        for qid, entity in wd.entities(genre_targets[start : start + 40]).items():
            languages = entity.get("labels", {})
            label = languages.get("vi") or languages.get("en")
            if label:
                labels[qid] = label["value"]
    genres, musicbrainz = [], []
    for qid, entity in entities.items():
        for genre in values(entity, "P136"):
            if isinstance(genre, dict) and genre.get("id") in labels:
                genres.append(
                    {
                        "artist_id": mappings[qid],
                        "qid": qid,
                        "source_revision": entity["lastrevid"],
                        "genre_id": genre["id"],
                        "genre": labels[genre["id"]],
                        "rights": "CC0",
                    }
                )
        for mid in values(entity, "P434"):
            try:
                mbid = str(UUID(mid))
            except (ValueError, TypeError, AttributeError):
                continue
            path = output / "musicbrainz" / (mbid + ".json")
            if path.is_file():
                musicbrainz.append(read_json(path))
                continue
            try:
                item = clock.json(
                    "GET",
                    f"https://musicbrainz.org/ws/2/artist/{mbid}",
                    params={"fmt": "json"},
                    headers={"User-Agent": AGENT},
                )
            except APIError:
                continue
            if item.get("id") != mbid:
                continue
            record = {
                "artist_id": mappings[qid],
                "qid": qid,
                "mbid": mbid,
                "name": item.get("name"),
                "disambiguation": item.get("disambiguation"),
                "rights": "CC0_core",
            }
            atomic_json(path, record)
            musicbrainz.append(record)
    jsonl(output / "wikidata_genres.jsonl", genres)
    jsonl(output / "musicbrainz_identities.jsonl", musicbrainz)
    result = {
        "wikipedia_identity_links": len(mappings),
        "wikidata_entities": len(entities),
        "wikidata_genre_assertions": len(genres),
        "musicbrainz_core_identities": len(musicbrainz),
        "http": clock.stats,
    }
    atomic_json(output / "structured_summary.json", result)
    return result


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--request-budget", type=int, default=350)
    parser.add_argument("--structured-only", action="store_true")
    args = parser.parse_args()
    print(
        collect_structure(args.source_root, args.output)
        if args.structured_only
        else collect(args.source_root, args.output, args.request_budget)
    )
