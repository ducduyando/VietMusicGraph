"""Entity-driven Wikimedia collection with durable queue and document receipts."""

from collections import Counter
from datetime import UTC, datetime
import json
from pathlib import Path
import re
import time

from vietmusicgraph.core.io import atomic_json, atomic_text, read_csv, read_json, sha256
from vietmusicgraph.core.rights import UsagePolicy
from vietmusicgraph.ingestion.adapters.music_text import (
    SOURCE_RIGHTS,
    USER_AGENT,
    WikimediaTextSource,
    article_url,
    page_title,
)
from vietmusicgraph.ingestion.adapters.wikipedia import WikipediaClient, parse_page
from vietmusicgraph.ingestion.http import APIError, HTTPClient
from vietmusicgraph.preprocessing.normalize import match_key
from vietmusicgraph.preprocessing.text import MUSIC, WORD, article_text, digest, is_vietnamese, keyword_counts

PATTERNS = (
    "hợp tác với",
    "sản xuất âm nhạc",
    "sáng tác",
    "phát hành album",
    "thành viên nhóm",
    "tham gia Rap Việt",
    "huấn luyện viên",
)


def jsonl(path: Path, rows) -> None:
    atomic_text(path, "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows))


def seed_registry(root: Path, graph: dict | None = None) -> list[dict]:
    seeds = []
    degrees = (
        Counter(endpoint for e in graph["edges"] for endpoint in (e["source"], e["target"])) if graph else {}
    )
    by_catalog = (
        {
            str(n["itunes_artist_id"]): n
            for n in graph["nodes"]
            if n["type"] == "Artist" and n.get("itunes_artist_id")
        }
        if graph
        else {}
    )
    for row in read_csv(root / "configs/artist_seeds.csv"):
        node = by_catalog.get(row["itunes_artist_id"])
        seeds.append(
            {
                "entity_id": row["seed_id"],
                "canonical_name": row["name"],
                "aliases": [name for name in row["aliases"].split("|") if name],
                "entity_type": "Artist",
                "priority": int(row["priority"]),
                "external_identifiers": {
                    key: row[key] for key in ("itunes_artist_id", "wikidata_qid") if row[key]
                },
                "titles": [row["name"]],
                "role": row["secondary_roles"],
                "graph_entity_id": node["id"] if node else None,
                "existing_graph_relationship_count": degrees.get(node["id"], 0) if node else None,
                "missing_relationship_categories": None,
                "search_queries": [f'"{row["name"]}" {phrase}' for phrase in PATTERNS],
                "source_discovery_status": "registry_candidate",
            }
        )
    for index, row in enumerate(read_csv(root / "configs/competition_seeds_v14.csv")):
        if row["wikipedia_language"] != "vi":
            continue
        title = row["page_title"]
        seeds.append(
            {
                "entity_id": f"competition-seed:{index + 1}",
                "canonical_name": f"{row['series_name']} mùa {row['season']}",
                "aliases": [],
                "entity_type": "Competition",
                "priority": 30 + index,
                "external_identifiers": {},
                "titles": [title],
                "role": "",
                "existing_graph_relationship_count": None,
                "missing_relationship_categories": None,
                "search_queries": [f'"{title}" thí sinh'],
                "source_discovery_status": "registry_link",
            }
        )
    if graph:
        registered = {_topic_key(title) for row in seeds for title in row["titles"]}
        for node in graph["nodes"]:
            url = node.get("wikipedia_url", "")
            if not url.startswith("https://vi.wikipedia.org/wiki/"):
                continue
            title = page_title(url)
            if _topic_key(title) in registered:
                continue
            registered.add(_topic_key(title))
            seeds.append(
                {
                    "entity_id": node["id"],
                    "canonical_name": node["name"],
                    "aliases": [],
                    "entity_type": node["type"],
                    "priority": 50 - min(8, degrees[node["id"]]),
                    "titles": [title],
                    "external_identifiers": {},
                    "graph_entity_id": node["id"],
                    "role": "",
                    "existing_graph_relationship_count": degrees[node["id"]],
                    "missing_relationship_categories": None,
                    "search_queries": [],
                    "source_discovery_status": "graph_source_link",
                }
            )
    return sorted(seeds, key=lambda row: (row["priority"], row["entity_id"]))


def _topic_key(name):
    return match_key(name).replace("–", "-").replace("—", "-")


def topic_ids(title, seeds):
    title = _topic_key(title)
    bare = re.sub(r"\s*\((?:nhạc sĩ|ca sĩ|rapper|nhóm nhạc|nhà sản xuất)[^)]*\)$", "", title)
    matches = [
        seed
        for seed in seeds
        if {title, bare}
        & {_topic_key(name) for name in [seed["canonical_name"], *seed["aliases"], *seed["titles"]]}
    ]
    artists = {_topic_key(seed["canonical_name"]) for seed in matches if seed["entity_type"] == "Artist"}
    return [seed["entity_id"] for seed in matches if seed["entity_type"] != "Artist" or len(artists) == 1]


def recovered_pages(recovery_root):
    records = {}
    for directory in (
        recovery_root / "data/discovery/wiki_v6",
        recovery_root / "data/discovery/wiki_v14",
        recovery_root / "data/raw/wikipedia",
    ):
        for path in sorted(directory.rglob("*.json")):
            try:
                row = read_json(path)
                if not row.get("response", {}).get("parse") or "/vi.wikipedia.org/" not in row.get(
                    "api_url", ""
                ):
                    continue
                page = parse_page(row["response"])
                for name in (page.title, row.get("params", {}).get("page", page.title)):
                    key = article_url(page_title(name))
                    if key not in records or page.revid > records[key][0].revid:
                        records[key] = (page, row.get("retrieved_at"), path)
            except (ValueError, APIError, TypeError):
                continue
    return records


def _document(root, run_dir, page, recovered, matched, gap_ids):
    text = article_text(page.html)
    if not text:
        return None, "empty_content"
    if not is_vietnamese(text):
        return None, "language_or_short"
    key = match_key(text)
    if not any(term in key[:12000] for term in MUSIC) or "định hướng)" in page.title:
        return None, "irrelevant"
    if (
        not matched
        and not gap_ids
        and "việt nam" not in key[:4000]
        and not any(term in key[:4000] for term in ("rap việt", "anh trai", "em xinh", "nhạc việt"))
    ):
        return None, "insufficient_vietnamese_music_context"
    stored_time = recovered[1] if recovered else datetime.now(UTC).isoformat()
    if isinstance(stored_time, (float, int)):
        stored_time = datetime.fromtimestamp(stored_time, UTC).isoformat()
    return {
        "document_id": f"viwiki:{page.pageid}:{page.revid}",
        "source_name": "Wikipedia tiếng Việt",
        "source_type": "wikipedia",
        "source_url": article_url(page.title),
        "revision_url": page.source_url,
        "attribution_url": article_url(page.title) + "?action=history",
        "source_revision": str(page.revid),
        "source_page_id": page.pageid,
        "title": page.title,
        "language": "vi",
        "published_at": None,
        "retrieved_at": stored_time,
        "text": text,
        "related_entity_ids": matched,
        "acquisition": "recovered" if recovered else "wikipedia_api_or_local_cache",
        "recovered_source_path": recovered[2].relative_to(root).as_posix() if recovered else None,
        "recovered_source_sha256": sha256(recovered[2]) if recovered else None,
        "source_rights": SOURCE_RIGHTS,
        "content_sha256": digest(text),
        "collection_run_id": run_dir.name,
        "related_by_gap_query": gap_ids,
        "relationship_keywords": keyword_counts(text),
        "word_count": len(WORD.findall(text)),
    }, "collected"


def collect(
    root, run_dir, seeds, *, target, budget, pace, rights_path, step_limit=None, recovered=None, gap=False
):
    """One request at a time against viwiki. Checkpoint each request and each document."""
    UsagePolicy.load(rights_path).require("wikipedia", "kg_storage")
    checkpoint = run_dir / "corpus_checkpoint.json"
    state = read_json(checkpoint) if checkpoint.exists() else {"entries": {}, "search": [], "requests": 0}
    entries = state["entries"]
    transient = {
        "timeout",
        "connection_error",
        "proxy_error",
        "server_error",
        "rate_limited",
        "retry_after_exceeds_budget",
        "wiki_maxlag",
        "wiki_ratelimited",
    }
    for entry in entries.values():
        if (
            entry["status"] in transient
            and entry.get("resume_attempts", 0) < 1
            and entry.get("retry_not_before", 0) <= time.time()
        ):
            entry.update(status="pending", resume_attempts=1)
    recovered = recovered or {}
    completed = run_dir / "collected"
    completed.mkdir(parents=True, exist_ok=True)
    last = 0.0

    def pace_request():
        nonlocal last
        wait = pace - (time.monotonic() - last)
        if wait > 0:
            time.sleep(wait)
        last = time.monotonic()
        state["requests"] += 1
        atomic_json(checkpoint, state)

    http = HTTPClient(
        timeout=(5, 18),
        retries=2,
        max_wait=12,
        request_budget=max(0, budget - state["requests"]),
        before_request=pace_request,
    )
    source = WikimediaTextSource(
        WikipediaClient(
            http=http, cache_dir=root / "data/raw/phase01-mediawiki", ttl=float("inf"), user_agent=USER_AGENT
        )
    )

    def add(title, priority, discovered_from=None):
        key = article_url(page_title(title))
        return entries.setdefault(
            key,
            {
                "title": page_title(title),
                "priority": priority,
                "status": "pending",
                "discovered_from": discovered_from,
            },
        )

    for url in recovered:
        add(url, 2000)
    for seed in seeds:
        for title in seed["titles"]:
            add(title, 1000 - seed["priority"])
    covered = {
        identifier
        for path in completed.glob("*.json")
        for identifier in topic_ids(read_json(path)["title"], seeds)
    }
    searched = {row["query"] for row in state["search"]}
    if gap:
        for seed in (row for row in seeds if row["entity_type"] == "Artist" and row["priority"] <= 32):
            if seed["entity_id"] in covered or state["requests"] >= budget:
                continue
            query = f'"{seed["canonical_name"]}" (rapper OR "ca sĩ" OR "Rap Việt")'
            if query in searched:
                continue
            try:
                titles = source.search(query, limit=3)
                state["search"].append({"query": query, "results": len(titles), "purpose": "coverage_gap"})
                for title in titles:
                    entry = add(title, 2800, "seed_coverage_search")
                    entry["priority"] = max(entry["priority"], 2800)
                    entry["gap_entity_ids"] = sorted(
                        set(entry.get("gap_entity_ids", []) + [seed["entity_id"]])
                    )
            except APIError as exc:
                state["search"].append({"query": query, "error": exc.category, "purpose": "coverage_gap"})
                if exc.retry_after_seconds:
                    atomic_json(checkpoint, state)
                    break
            searched.add(query)
            atomic_json(checkpoint, state)

    attempts = 0
    for _ in range(max(1, len(entries) + budget + 10)):
        counts = Counter(row["status"] for row in entries.values())
        if counts["collected"] >= target or (step_limit is not None and attempts >= step_limit):
            break
        choices = [
            (url, row)
            for url, row in entries.items()
            if row["status"] == "pending" and (not gap or row.get("gap_entity_ids"))
        ]
        if not choices:
            break
        url, entry = min(choices, key=lambda item: (-item[1]["priority"], item[0]))
        attempts += 1
        recovered_entry = recovered.get(url)
        try:
            page = recovered_entry[0] if recovered_entry else source.fetch(entry["title"])
        except APIError as exc:
            if exc.category == "pilot_request_budget_exhausted":
                break
            entry.update(
                status="access_restricted" if exc.status in (401, 403) else exc.category,
                http_status=exc.status,
                retry_after=exc.retry_after_seconds,
                retry_not_before=time.time() + (exc.retry_after_seconds or 0),
            )
            atomic_json(checkpoint, state)
            if exc.retry_after_seconds:
                break
            continue
        entry.update(pageid=page.pageid, revid=page.revid, resolved_title=page.title)
        matched = topic_ids(page.title, seeds)
        gap_ids = entry.get("gap_entity_ids", [])
        doc, status = _document(root, run_dir, page, recovered_entry, matched, gap_ids)
        if doc and gap_ids:
            normalized = _topic_key(doc["text"])
            matching_gaps = [
                row["entity_id"]
                for row in seeds
                if row["entity_id"] in gap_ids
                and re.search(
                    r"(?<!\w)" + re.escape(_topic_key(row["canonical_name"])) + r"(?!\w)", normalized
                )
            ]
            if not matching_gaps:
                doc, status = None, "gap_target_absent"
            else:
                doc["related_by_gap_query"] = matching_gaps
        entry["status"] = status
        if doc:
            filename = doc["document_id"].replace(":", "-") + ".json"
            duplicate = any(
                other is not entry
                and other["status"] == "collected"
                and other.get("document_file") == filename
                for other in entries.values()
            )
            if duplicate:
                entry["status"] = "duplicate_revision_url"
            else:
                if not (completed / filename).exists():
                    atomic_json(completed / filename, doc)
                for score, title in source.links(page)[:12]:
                    add(title, 10 + score, page.source_url)
            entry["document_file"] = filename
        atomic_json(checkpoint, state)
    atomic_json(checkpoint, state)
    rows = [{"url": url, **row} for url, row in entries.items()]
    jsonl(run_dir / "collection_queue.jsonl", rows)
    jsonl(
        run_dir / "failed_documents.jsonl",
        (row for row in rows if row["status"] not in {"pending", "collected"}),
    )
    jsonl(run_dir / "completed_documents.jsonl", (row for row in rows if row["status"] == "collected"))
    return collection_summary(state)


def collection_summary(state):
    return {
        "discovered_urls": len(state["entries"]),
        "requests": state["requests"],
        "statuses": dict(Counter(row["status"] for row in state["entries"].values())),
        "searches": state["search"],
    }
