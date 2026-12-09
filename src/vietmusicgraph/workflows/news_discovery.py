"""Discover bibliography in Python without requesting newspaper article bodies."""

from collections import Counter
from datetime import UTC, datetime
from urllib.parse import urlsplit
from xml.etree import ElementTree

import requests
import yaml

from vietmusicgraph.core.io import atomic_json, file_lock, read_json
from vietmusicgraph.ingestion.adapters.career_citations import canonical_url, related_citations
from vietmusicgraph.enrichment.corpus_builder import jsonl
from vietmusicgraph.preprocessing.normalize import match_key
from vietmusicgraph.preprocessing.text import (
    article_text,
    chunks,
    digest,
    is_vietnamese,
    normalize_text,
    shingles,
    similarity,
)
from vietmusicgraph.workflows.career_relations import source_pages
from vietmusicgraph.workflows.research_inputs import read_jsonl

FEED = "https://vtv.vn/rss/home.rss"
PHRASES = {
    "exclusive_songwriting": ("viết riêng", "dành riêng", "sáng tác độc quyền"),
    "performance": ("song ca", "biểu diễn cùng", "cùng biểu diễn", "thành lập nhóm", "thành viên nhóm"),
    "management": ("quản lý", "hợp đồng", "đầu quân", "rời công ty", "hãng đĩa"),
    "mentorship": ("học trò", "huấn luyện viên", "về đội", "được dẫn dắt"),
}


def feed_metadata(checkpoint):
    if checkpoint.is_file():
        return read_json(checkpoint), "cached"
    try:
        with requests.get(
            FEED,
            timeout=(5, 15),
            allow_redirects=False,
            stream=True,
            headers={"User-Agent": "VietMusicGraph/0.2 research RSS reader"},
        ) as response:
            if response.status_code != 200:
                return [], f"http_{response.status_code}"
            data = bytearray()
            for chunk in response.iter_content(16384):
                data.extend(chunk)
                if len(data) > 2_000_000:
                    return [], "feed_size_limit"
        if b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
            return [], "unsupported_xml_declaration"
        rows = [
            (item.findtext("link", ""), item.findtext("title", ""), item.findtext("pubDate"))
            for item in ElementTree.fromstring(data).findall(".//item")
        ]
    except (requests.RequestException, ElementTree.ParseError) as error:
        return [], type(error).__name__
    atomic_json(checkpoint, rows)
    return rows, "ok"


def licensed_windows(path, registry):
    """Prepare only text explicitly supplied with permission for local analysis."""
    seen, signatures = set(), []
    for document in read_jsonl(path):
        url = canonical_url(document["url"])
        if url not in registry or not document.get("authorization_reference"):
            continue
        text = (
            article_text(document["html"])
            if document.get("html")
            else normalize_text(document.get("text", ""))
        )
        if not is_vietnamese(text):
            continue
        checksum = digest(text)
        signature = shingles(text)
        if checksum in seen or any(similarity(signature, prior) >= 0.85 for prior in signatures):
            continue
        seen.add(checksum)
        signatures.append(signature)
        metadata = registry[url]
        for window in chunks(
            {
                "document_id": "news:" + checksum,
                "text": text,
                "revision_url": url,
                "related_entity_ids": metadata["artists"],
            },
            780,
            100,
        ):
            groups = [
                name
                for name, terms in PHRASES.items()
                if any(term in match_key(window["text"]) for term in terms)
            ]
            if groups:
                yield {
                    **window,
                    "categories": groups,
                    "content_sha256": checksum,
                    "publisher": metadata["publisher"],
                    "publication_date": metadata["publication_date"],
                    "authorization_reference": document["authorization_reference"],
                    "source_rights": "authorized_local_processing",
                    "extraction_status": "ready_for_ner_re",
                }


def collect(root, source, output, *, online=False, licensed_input=None):
    docs = read_jsonl(source / "data/canonical/corpus/documents.jsonl")
    wanted = {(str(d["source_page_id"]), d["source_revision"]) for d in docs}
    publishers = yaml.safe_load((root / "configs/career_source_access.yaml").read_text(encoding="utf-8"))[
        "publishers"
    ]
    graph = read_json(source / "data/snapshots/G0/preview.json")
    names = {n["id"]: n["name"] for n in graph["nodes"] if n["type"] == "Artist"}
    with file_lock(output / ".news-discovery.lock"):
        entries = {}
        now = datetime.now(UTC).isoformat()

        def add(url, title, context, artists, origin, date=None):
            url = canonical_url(url)
            key = match_key(title + " " + context)
            labels = [name for name, terms in PHRASES.items() if any(term in key for term in terms)]
            if not url or not labels or not artists:
                return
            host = urlsplit(url).hostname
            if host not in publishers or publishers[host]["kind"] == "structured":
                return
            row = entries.setdefault(
                url,
                {
                    "url": url,
                    "publisher": host,
                    "title": title,
                    "publication_date": date,
                    "retrieved_at": now,
                    "source_access": publishers[host]["access"],
                    "extraction_status": "discovered_metadata",
                    "artists": [],
                    "categories": [],
                    "origins": [],
                },
            )
            for field, values in (("artists", artists), ("categories", labels), ("origins", [origin])):
                row[field] = sorted(set(row[field]) | set(values))

        pages = source_pages(
            [
                source / path
                for path in (
                    "data/raw/phase01-mediawiki",
                    "data/recovered/data/raw/wikipedia",
                    "data/recovered/data/discovery/wiki_v6",
                    "data/recovered/data/discovery/wiki_v14",
                )
            ],
            wanted,
        )
        for doc in docs:
            found = pages.get((str(doc["source_page_id"]), doc["source_revision"]))
            if found:
                for ref in related_citations(found[0].html):
                    add(
                        ref["url"],
                        ref["citation_title"],
                        ref["local_context"],
                        set(doc["related_entity_ids"]) & names.keys(),
                        doc["document_id"],
                    )

        feed_status = "disabled"
        if online:
            items, feed_status = feed_metadata(output / "official_feed_metadata.json")
            for url, title, date in items:
                title_key = " " + match_key(title) + " "
                artists = [
                    key
                    for key, name in names.items()
                    if len(name.split()) > 1 and f" {match_key(name)} " in title_key
                ]
                add(url, title, "", artists, "publisher_rss", date)

        atomic_json(output / "url_registry.json", sorted(entries.values(), key=lambda row: row["url"]))
        passages = list(licensed_windows(licensed_input, entries)) if licensed_input else []
        if licensed_input:
            jsonl(output / "topic_extraction_windows.jsonl", passages)
        summary = {
            "matched_wikipedia_revisions": len(pages),
            "unique_urls": len(entries),
            "sources": dict(Counter(row["publisher"] for row in entries.values())),
            "categories": dict(Counter(label for row in entries.values() for label in row["categories"])),
            "official_rss": feed_status,
            "rss_matched_urls": sum("publisher_rss" in row["origins"] for row in entries.values()),
            "article_bodies_downloaded": 0,
            "ner_re_ready_articles": len({row["document_id"] for row in passages}),
            "ner_re_ready_windows": len(passages),
        }
        atomic_json(output / "summary.json", summary)
    return summary
