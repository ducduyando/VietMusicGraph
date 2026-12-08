"""Deterministic corpus selection, coverage measurements and benchmark candidates."""

from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from random import Random
import re

from vietmusicgraph.core.io import atomic_json, atomic_text, read_json, sha256
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.enrichment.corpus_builder import collection_summary, jsonl, topic_ids
from vietmusicgraph.ingestion.adapters.music_text import SOURCE_RIGHTS
from vietmusicgraph.preprocessing.normalize import match_key
from vietmusicgraph.preprocessing.text import WORD, chunks, digest, keyword_counts, shingles, similarity

NEAR_THRESHOLD = 0.82
SENTENCE = re.compile(r'[.!?][”"’]?(?=\s|$)|\n\n')
SECTIONS = re.compile(
    r"^(?:tiểu sử|sự nghiệp|đời tư|danh sách đĩa nhạc|đĩa nhạc|giải thưởng|"
    r"thành viên|chương trình|giám khảo|huấn luyện viên|thí sinh|tác phẩm|phát hành|kết quả)\b",
    re.I,
)


def split_documents(documents, seed):
    groups = {}
    for doc in documents:
        groups.setdefault(doc["source_page_id"], []).append(doc["document_id"])
    order = sorted(groups)
    Random(seed).shuffle(order)
    test_size = max(1, round(len(order) * 0.2)) if len(order) > 1 else 0
    test_pages = set(order[:test_size])
    return {
        identifier: "test" if page in test_pages else "development"
        for page, ids in groups.items()
        for identifier in ids
    }


def deduplicate(documents, seeds):
    retained, dropped, representatives = [], [], []
    sources = {}
    preference = sorted(documents, key=lambda row: (row["acquisition"] != "recovered", row["document_id"]))
    for source in preference:
        row = dict(source)
        if row["source_rights"] != SOURCE_RIGHTS:
            dropped.append({"document_id": row["document_id"], "reason": "rights_restricted"})
            continue
        if digest(row["text"]) != row["content_sha256"]:
            raise ValueError(f"Document content hash mismatch: {row['document_id']}")
        row["related_entity_ids"] = topic_ids(row["title"], seeds)
        lead = match_key(row["text"][:5500])
        if (
            not row["related_entity_ids"]
            and not row.get("related_by_gap_query")
            and not any(
                marker in lead for marker in ("việt nam", "rap việt", "anh trai", "em xinh", "nhạc việt")
            )
        ):
            dropped.append(
                {"document_id": row["document_id"], "reason": "insufficient_vietnamese_music_context"}
            )
            continue
        key = row["content_sha256"]
        source_record = {
            "document_id": row["document_id"],
            "revision_url": row["revision_url"],
            "attribution_url": row["attribution_url"],
            "source_rights": row["source_rights"],
        }
        fingerprint = shingles(row["text"])
        found = sources.get(key)
        reason = "exact_duplicate"
        if found is None:
            found = next(
                (
                    identifier
                    for identifier, other in representatives
                    if similarity(fingerprint, other) >= NEAR_THRESHOLD
                ),
                None,
            )
            reason = "near_duplicate"
        if found is not None:
            dropped.append(
                {
                    "document_id": row["document_id"],
                    "reason": reason,
                    "retained_document_id": found["document_id"],
                }
            )
            found["duplicate_source_references"].append(source_record)
            found["related_entity_ids"] = sorted(set(found["related_entity_ids"] + row["related_entity_ids"]))
            continue
        row["duplicate_source_references"] = []
        sources[key] = row
        representatives.append((row, fingerprint))
        retained.append(row)
    return retained, dropped


def _section_offsets(text):
    out = []
    for match in re.finditer(r"(?:^|\n\n)([^\n]{2,100})(?=\n\n|$)", text):
        if SECTIONS.match(match.group(1)):
            out.append((match.start(1), match.group(1)))
    return out


def _chunk_rows(documents, max_chars, overlap):
    paragraph_counts = 0
    joined = []
    for doc in documents:
        text = doc["text"]
        sections = _section_offsets(text)
        paragraph_counts += sum(len(WORD.findall(block)) >= 20 for block in text.split("\n\n"))
        for row in chunks(doc, max_chars, overlap):
            if text[row["start"] : row["end"]] != row["text"]:
                raise ValueError("Chunk offset mismatch")
            if len(WORD.findall(row["text"])) < 12:
                continue
            section = next((name for start, name in reversed(sections) if start <= row["start"]), None)
            joined.append(
                {
                    **row,
                    "section_title": section,
                    "language": "vi",
                    "content_sha256": digest(row["text"]),
                    "source_rights": doc["source_rights"],
                }
            )
    return joined, paragraph_counts


def _annotation_records(documents, split, seed):
    from vietmusicgraph.evaluation.graph_quality import stratified

    rows = []
    for doc in documents:
        text = doc["text"]
        start = 0
        for match in [*SENTENCE.finditer(text), None]:
            end = match.end() if match else len(text)
            sample = text[start:end].strip()
            begin = text.find(sample, start, end) if sample else start
            if 10 <= len(WORD.findall(sample)) <= 100:
                signals = keyword_counts(sample)
                rows.append(
                    {
                        "sample_id": digest(f"{doc['document_id']}:{begin}:{begin + len(sample)}")[:24],
                        "document_id": doc["document_id"],
                        "split": split[doc["document_id"]],
                        "char_start": begin,
                        "char_end": begin + len(sample),
                        "text": sample,
                        "source_url": doc["revision_url"],
                        "source_rights": doc["source_rights"],
                        "related_entity_ids": doc["related_entity_ids"],
                        "selection_signal": next((key for key, n in signals.items() if n), "no_keyword"),
                        "length_band": "short" if len(sample) < 150 else "long",
                    }
                )
            start = end
    by_split = Counter(split.values())
    test_target = (
        max(1, round(300 * by_split["test"] / len(documents))) if documents and by_split["test"] else 0
    )
    selected = []
    for partition, quota in (("development", 300 - test_target), ("test", test_target)):
        selected += stratified(
            [row for row in rows if row["split"] == partition],
            lambda row: (row["selection_signal"], row["length_band"], tuple(row["related_entity_ids"][:1])),
            quota,
            seed,
        )
    return selected


def _coverage(documents, seeds, graph):
    topics = Counter(identifier for doc in documents for identifier in doc["related_entity_ids"])
    mentions = Counter(identifier for doc in documents for identifier in doc.get("related_by_gap_query", []))
    graph_artists = {node["id"] for node in graph["nodes"] if node["type"] == "Artist"} if graph else set()
    mapped = {seed.get("graph_entity_id") for seed in seeds if topics[seed["entity_id"]]}
    coverage = [
        {
            "entity_id": row["entity_id"],
            "canonical_name": row["canonical_name"],
            "entity_type": row["entity_type"],
            "topic_documents": topics[row["entity_id"]],
            "targeted_mentions": mentions[row["entity_id"]],
        }
        for row in seeds
    ]
    artist_rows = [row for row in coverage if row["entity_type"] == "Artist"]
    return coverage, {
        "artist_seed_registry": len(artist_rows),
        "artist_topic_coverage": sum(bool(row["topic_documents"]) for row in artist_rows),
        "artist_topic_or_targeted_mentions": sum(
            bool(row["topic_documents"] or row["targeted_mentions"]) for row in artist_rows
        ),
        "g0_artists": len(graph_artists) if graph else None,
        "g0_artist_topic_coverage": len(graph_artists & mapped) if graph else None,
    }


def _bin(values, step):
    return dict(sorted(Counter((value // step) * step for value in values).items()))


def verify_corpus(directory):
    manifest = read_json(directory / "manifest.json")
    for name, expected in manifest["checksums"].items():
        if Path(name).name != name or sha256(directory / name) != expected:
            raise ValueError(f"Corpus checksum mismatch: {name}")
    return manifest


def export_corpus(root, run_dir, seeds, graph, *, seed, size, overlap, config_path, code_commit):
    destination = root / "data/canonical/corpus"
    annotations = root / "data/annotations"
    benchmarks = root / "data/benchmarks"
    source_documents = [read_json(path) for path in sorted((run_dir / "collected").glob("*.json"))]
    source_index = {row["document_id"]: row["content_sha256"] for row in source_documents}
    if (destination / "manifest.json").is_file():
        manifest = verify_corpus(destination)
        if manifest["run_id"] != run_dir.name or manifest["inputs"] != source_index:
            raise FileExistsError("Existing corpus is immutable; select a new output namespace")
        return read_json(destination / "corpus_statistics.json")
    documents, dropped = deduplicate(source_documents, seeds)
    if not documents:
        return {"status": "blocked", "reason": "No text passed source rights, language and relevance checks"}
    destination.mkdir(parents=True, exist_ok=True)
    coverage, coverage_stats = _coverage(documents, seeds, graph)
    chunk_rows, paragraph_count = _chunk_rows(documents, size, overlap)
    split = split_documents(documents, seed)
    selected = _annotation_records(documents, split, seed)
    if any(row["split"] != split[row["document_id"]] for row in selected):
        raise ValueError("Annotation split mismatch")
    audit = collection_summary(read_json(run_dir / "corpus_checkpoint.json"))
    counts = Counter(row["reason"] for row in dropped)
    keywords = Counter()
    for row in documents:
        keywords.update(row["relationship_keywords"])
    stat = {
        "status": "exported",
        "discovered_urls": audit["discovered_urls"],
        "http_requests": audit["requests"],
        "collection_statuses": audit["statuses"],
        "documents_collected": len(source_documents),
        "documents_retained": len(documents),
        "preprocessing_exclusions": dict(counts),
        "documents_by_source": dict(Counter(doc["source_name"] for doc in documents)),
        "documents_by_source_type": dict(Counter(doc["source_type"] for doc in documents)),
        "documents_by_language": dict(Counter(doc["language"] for doc in documents)),
        "documents_by_rights": dict(Counter(doc["source_rights"] for doc in documents)),
        "documents_by_acquisition": dict(Counter(doc["acquisition"] for doc in documents)),
        "total_word_tokens": sum(doc["word_count"] for doc in documents),
        "characters": sum(len(doc["text"]) for doc in documents),
        "sentence_boundary_estimate": sum(len(SENTENCE.findall(doc["text"])) for doc in documents),
        "chunks": len(chunk_rows),
        "paragraph_comparison_count": paragraph_count,
        "document_word_bins_250": _bin((doc["word_count"] for doc in documents), 250),
        "chunk_char_bins_100": _bin((len(row["text"]) for row in chunk_rows), 100),
        "keyword_counts": dict(keywords),
        "annotation_candidates": len(selected),
        "split_document_counts": dict(Counter(split.values())),
        "split_candidate_counts": dict(Counter(row["split"] for row in selected)),
        **coverage_stats,
    }
    jsonl(destination / "documents.jsonl", documents)
    jsonl(destination / "chunks.jsonl", chunk_rows)
    write_table(
        destination / "documents_metadata.csv",
        [{key: value for key, value in doc.items() if key != "text"} for doc in documents],
    )
    write_table(destination / "entity_coverage.csv", coverage)
    write_table(
        destination / "document_index.csv",
        [{"document_id": key, "split": value} for key, value in sorted(split.items())],
    )
    write_table(
        destination / "source_registry.csv",
        [
            {
                "source": "Vietnamese Wikipedia",
                "rights": SOURCE_RIGHTS,
                "attribution": "revision URL plus page history",
                "processing": "HTML cleanup and NFC",
            }
        ],
    )
    write_table(
        destination / "deduplication.csv", dropped, fields=("document_id", "reason", "retained_document_id")
    )
    atomic_json(destination / "corpus_statistics.json", stat)
    atomic_text(
        destination / "README.md",
        "# Vietnamese music corpus\n\nUTF-8 normalized text excerpts and offsets. "
        "Retain revision/history links and comply with Wikimedia attribution and share-alike terms. Candidate IDs and labels require review.\n",
    )
    jsonl(
        annotations / "ner_annotation_candidates.jsonl",
        ({**row, "entities": [], "reviewer": "", "notes": ""} for row in selected),
    )
    jsonl(
        annotations / "re_annotation_candidates.jsonl",
        ({**row, "entities": [], "relations": [], "reviewer": "", "notes": ""} for row in selected),
    )
    for name in ("development", "test"):
        atomic_json(
            benchmarks / f"{name}_document_ids.json",
            sorted(key for key, part in split.items() if part == name),
        )
    atomic_json(
        benchmarks / "split_manifest.json",
        {
            "seed": seed,
            "unit": "MediaWiki page ID, with duplicate revisions removed",
            "documents": dict(Counter(split.values())),
            "near_duplicate_jaccard_threshold": NEAR_THRESHOLD,
            "checksums": {
                p.name: sha256(p)
                for p in [benchmarks / "development_document_ids.json", benchmarks / "test_document_ids.json"]
            },
        },
    )
    guidelines = root / "docs/ANNOTATION_GUIDELINES.md"
    if guidelines.is_file():
        atomic_text(annotations / "annotation_guidelines.md", guidelines.read_text(encoding="utf-8"))
    atomic_json(
        annotations / "annotation_manifest.json",
        {
            "seed": seed,
            "samples_per_task": len(selected),
            "benchmark_labels": "empty_pending_manual_annotation",
            "checksums": {
                name: sha256(annotations / name)
                for name in ("ner_annotation_candidates.jsonl", "re_annotation_candidates.jsonl")
            },
        },
    )
    files = (
        "documents.jsonl",
        "chunks.jsonl",
        "documents_metadata.csv",
        "entity_coverage.csv",
        "document_index.csv",
        "source_registry.csv",
        "deduplication.csv",
        "corpus_statistics.json",
        "README.md",
    )
    atomic_json(
        destination / "manifest.json",
        {
            "run_id": run_dir.name,
            "schema_version": "vmg-corpus-1",
            "created_at": datetime.now(UTC).isoformat(),
            "seed": seed,
            "code_commit_before_run": code_commit,
            "parent_snapshot": graph.get("run_id") if graph else None,
            "inputs": source_index,
            "configuration_sha256": sha256(config_path),
            "source_rights": SOURCE_RIGHTS,
            "checksums": {name: sha256(destination / name) for name in files},
        },
    )
    return stat
