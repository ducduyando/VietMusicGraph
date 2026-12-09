"""Build isolated Infobox and career-text graph snapshots from frozen inputs."""

from collections import Counter, defaultdict
from itertools import combinations
import re
from urllib.parse import unquote

from vietmusicgraph.core.io import atomic_json, file_lock, read_json, sha256
from vietmusicgraph.enrichment.corpus_builder import jsonl
from vietmusicgraph.enrichment.music_extraction import Dictionary, identifier
from vietmusicgraph.evaluation.corpus_quality import verify_corpus
from vietmusicgraph.ingestion.adapters.wikipedia import parse_page
from vietmusicgraph.ingestion.adapters.wikipedia_infobox import article_links, artist_infobox
from vietmusicgraph.ingestion.http import APIError
from vietmusicgraph.knowledge_graph.builder import RebuildGraph
from vietmusicgraph.knowledge_graph.career_evidence import (
    NAMED_WRITER,
    artist_relations,
    clauses,
    management_mentions,
)
from vietmusicgraph.knowledge_graph.evidence import edge_evidence
from vietmusicgraph.knowledge_graph.schema import relationship_id, relationship_key
from vietmusicgraph.knowledge_graph.snapshot import export_run, read_preview, verify_run
from vietmusicgraph.preprocessing.career_sections import career_sections
from vietmusicgraph.preprocessing.normalize import match_key
from vietmusicgraph.preprocessing.text import chunks
from vietmusicgraph.workflows.research_inputs import read_jsonl

TOPIC = (
    "WROTE_EXCLUSIVELY_FOR",
    "PERFORMED_WITH",
    "CO_FOUNDED_GROUP_WITH",
    "MEMBER_OF",
    "MANAGED_BY",
    "SIGNED_TO_LABEL",
    "COACHED_BY",
)
TRIGGERS = (
    "viết riêng",
    "dành riêng",
    "độc quyền",
    "song ca",
    "biểu diễn cùng",
    "thành lập nhóm",
    "quản lý",
    "hợp đồng",
    "rời công ty",
    "đầu quân",
    "học trò",
    "huấn luyện",
)


def source_pages(paths, wanted):
    found = {}
    for directory in paths:
        for path in sorted(directory.rglob("*.json")):
            try:
                row = read_json(path)
                payload = row.get("response", {}).get("parse", {})
                key = (str(payload.get("pageid")), str(payload.get("revid")))
                if key in wanted and key not in found:
                    found[key] = parse_page(row["response"]), sha256(path)
            except (ValueError, OSError, AttributeError, APIError):
                continue
    return found


def artist_for_page(doc, nodes):
    candidates = [nodes[k] for k in doc["related_entity_ids"] if k in nodes and nodes[k]["type"] == "Artist"]
    target = unquote(doc["source_url"]).split("/wiki/")[-1].replace("_", " ")
    normalized = match_key(target)
    locked = [
        n["id"]
        for n in candidates
        if match_key(unquote(n.get("wikipedia_url", "") or "").split("/wiki/")[-1].replace("_", " "))
        == normalized
    ]
    if len(locked) == 1:
        return locked[0]
    named = [n["id"] for n in candidates if match_key(n["name"]) == match_key(doc["title"])]
    return named[0] if len(named) == 1 else None


def organization(builder, doc, name, wiki_title, role, linked_names):
    choices = linked_names.get(match_key(name), ())
    identity = wiki_title or (next(iter(choices)) if len(choices) == 1 else None)
    scope = ("viwiki", identity) if identity else (doc["source_page_id"], match_key(name))
    key = "organization:" + identifier(*scope)
    row = builder.node(
        "Organization",
        key,
        name,
        organization_roles=[],
        aliases=[],
        identity_basis="linked_wikipedia_title" if identity else "source_page_identity",
    )
    row["organization_roles"] = sorted(set(row["organization_roles"]) | {role})
    row["aliases"] = sorted(set(row["aliases"]) | {name} - {row["name"]})
    return key


def artist_spans(text, dictionary, linked_people, doc):
    spans = [m for m in dictionary.spans(text) if m.get("entity_id") and m["type"] == "Artist"]
    explicit = {}
    for match in NAMED_WRITER.finditer(text):
        surface = match["name"]
        if surface in linked_people:
            continue
        known, alternatives, _ = dictionary.resolve(surface, "Artist", fuzzy=False)
        if known or not alternatives:
            explicit[surface] = (
                known or "artist-candidate:" + identifier(doc["source_page_id"], match_key(surface)),
                surface,
            )
    for surface, (target, name) in {**explicit, **linked_people}.items():
        for match in re.finditer(r"(?<!\w)" + re.escape(surface) + r"(?!\w)", text, re.I):
            start, end = match.span()
            # A verified link for a longer name takes precedence over a nested alias.
            if any(
                m["start"] <= start and end <= m["end"] and m["end"] - m["start"] >= end - start
                for m in spans
            ):
                continue
            spans = [m for m in spans if not (m["start"] < end and start < m["end"])]
            spans.append({"start": start, "end": end, "entity_id": target, "name": name})
    return sorted(spans, key=lambda m: m["start"]), explicit


def possible_artists(page, known_titles):
    return {
        surface: (known_titles.get(match_key(title), "viwiki:artist:" + identifier(title)), surface)
        for surface, title in article_links(page.html).items()
        if 2 <= len(surface.split()) <= 5
        and all(word[0].isupper() for word in surface.split())
        and match_key(title).split(" (")[0] == match_key(surface)
    }


def record(builder, row, doc, *, method, reference, evidence, properties):
    source, predicate, target = row
    return builder.edge(
        source,
        predicate,
        target,
        source_url=doc["revision_url"],
        source_record=reference,
        source_revision=doc["source_revision"],
        evidence=evidence,
        attribution_method=method,
        validation_status="source_supported_candidate",
        storage_rights="CC-BY-SA_attribution_required",
        evidence_origin=method,
        **properties,
    )


def recording_relations(builder):
    credits = defaultdict(list)
    for row in builder.edges.values():
        if (
            row["relation"] in {"PERFORMED", "FEATURED_ON"}
            and row["target"].startswith("itunes:song:")
            and row["validation_status"] in {"source_supported_candidate", "human_verified"}
        ):
            credits[row["target"]].append(row)
    for recording, supports in credits.items():
        by_artist = {row["source"]: row for row in supports}
        for one, two in combinations(sorted(by_artist), 2):
            first, second = by_artist[one], by_artist[two]
            original = edge_evidence(first)[0]
            yield one, two, recording, first, second, original


def _windows(doc, sections):
    for section in sections:
        fragment = {**doc, "text": doc["text"][section["start"] : section["end"]]}
        for window in chunks(fragment, 780, 100):
            offset = section["start"] + window["start"]
            yield {
                **window,
                "start": offset,
                "end": offset + len(window["text"]),
                "section_id": section["section_id"],
                "section_hierarchy": section["hierarchy"],
                "section_kind": section["kind"],
                "source_revision": doc["source_revision"],
                "priority": sum(trigger in match_key(window["text"]) for trigger in TRIGGERS),
                "chunk_id": identifier(
                    doc["document_id"], section["section_id"], offset, len(window["text"])
                ),
            }


def run_topic(source_root, output, *, code_commit=None, supplement=None, facts=None):
    corpus = source_root / "data/canonical/corpus"
    base = source_root / "data/snapshots/G0"
    verify_corpus(corpus)
    parent = verify_run(base)
    baseline = read_preview(base / "preview.json")
    with file_lock(output / ".career-relations.lock"):
        if (output / "summary.json").is_file():
            raise FileExistsError("Topic run is immutable; choose a new output directory")
        g2 = RebuildGraph(output.name + "-g2")
        g2.nodes = {n["id"]: {**n, "run_id": g2.run_id} for n in baseline["nodes"]}
        g2.edges = {relationship_key(e): {**e, "run_id": g2.run_id} for e in baseline["edges"]}
        docs = read_jsonl(corpus / "documents.jsonl")
        page_dirs = [
            source_root / "data/raw/phase01-mediawiki",
            source_root / "data/recovered/data/raw/wikipedia",
            source_root / "data/recovered/data/discovery/wiki_v6",
            source_root / "data/recovered/data/discovery/wiki_v14",
        ]
        original_documents = len(docs)
        if supplement:
            known = {row["document_id"] for row in docs}
            docs.extend(
                row for row in read_jsonl(supplement / "documents.jsonl") if row["document_id"] not in known
            )
            page_dirs.append(supplement / "mediawiki")
        pages = source_pages(page_dirs, {(str(d["source_page_id"]), d["source_revision"]) for d in docs})
        dictionary = Dictionary(baseline)
        known_titles = {
            match_key(unquote(row["wikipedia_url"]).split("/wiki/")[-1].replace("_", " ")): row["id"]
            for row in baseline["nodes"]
            if row["type"] == "Artist" and row.get("wikipedia_url")
        }
        fields, sections, prioritized, rejects, source_receipts = [], [], [], Counter(), {}
        links = defaultdict(set)
        artist_pages, artist_boxes, career_pages = set(), set(), set()
        for doc in docs:
            page_key = str(doc["source_page_id"]), doc["source_revision"]
            cached = pages.get(page_key)
            artist = artist_for_page(doc, g2.nodes)
            if cached and doc.get("bound_artist_id") in g2.nodes:
                artist = doc["bound_artist_id"]
            if artist:
                artist_pages.add(doc["document_id"])
            raw_fields = []
            if cached:
                page, digest = cached
                source_receipts[doc["document_id"]] = digest
                if artist:
                    raw_fields = list(artist_infobox(page.html))
                    if raw_fields:
                        artist_boxes.add(doc["document_id"])
                try:
                    spans = career_sections(page.html, doc["text"])
                    if any(row["kind"] == "career" for row in spans):
                        career_pages.add(doc["document_id"])
                except ValueError:
                    rejects["cached_text_mismatch"] += 1
                    spans = []
            else:
                rejects["missing_frozen_html"] += 1
                spans = []
            for field in raw_fields:
                fields.append(
                    {
                        **field,
                        "artist_id": artist,
                        "document_id": doc["document_id"],
                        "page_id": doc["source_page_id"],
                        "revision": doc["source_revision"],
                        "source_url": doc["revision_url"],
                        "source_rights": doc["source_rights"],
                        "method": "infobox",
                        "status": "source_supported_candidate",
                    }
                )
                if field["wiki_title"] and field["field"] in {"management", "label"}:
                    links[match_key(field["value"])].add(field["wiki_title"])
            if not spans:
                spans = [
                    {"start": 0, "end": len(doc["text"]), "hierarchy": [], "kind": "article_unsectioned"}
                ]
            for section in spans:
                section.update(
                    document_id=doc["document_id"],
                    section_id=identifier(doc["document_id"], section["start"]),
                    source_revision=doc["source_revision"],
                )
                sections.append(section)
            prioritized.extend(_windows(doc, spans))

        lookup = {doc["document_id"]: doc for doc in docs}
        for field in fields:
            doc, artist = lookup[field["document_id"]], field["artist_id"]
            kind, name, link = field["field"], field["value"], field["wiki_title"]
            properties = {"field_label": field["field_label"]}
            if kind == "genre":
                target = next(
                    (
                        node["id"]
                        for node in g2.nodes.values()
                        if node["type"] == "Genre" and match_key(node["name"]) == match_key(name)
                    ),
                    "genre:" + identifier(match_key(name)),
                )
                g2.node("Genre", target, name)
                predicate = "HAS_GENRE"
            elif kind in {"label", "management"}:
                target = organization(
                    g2, doc, name, link, "record_label" if kind == "label" else "artist_management", links
                )
                predicate = "SIGNED_TO_LABEL" if kind == "label" else "MANAGED_BY"
                properties.update(
                    contract_status="historical" if field["end_year"] else "unknown",
                    event_type="listed_affiliation",
                    start_date=field["start_year"],
                    end_date=field["end_year"],
                    date_precision="year" if field["start_year"] else None,
                )
                properties["relationship_scope"] = identifier(
                    artist, target, predicate, "infobox", field["start_year"], field["end_year"]
                )
            elif kind == "group":
                ids = [
                    node["id"]
                    for node in g2.nodes.values()
                    if node["type"] == "Collective"
                    and match_key(node["name"]) == match_key(name)
                    and node.get("collective_kind") != "competition_team"
                ]
                if len(ids) == 1:
                    target = ids[0]
                elif link:
                    target = "music-group:" + identifier(link)
                    g2.node("Collective", target, name, collective_kind="music_group", wikipedia_title=link)
                else:
                    target = "group-candidate:" + identifier(doc["source_page_id"], match_key(name))
                    g2.node(
                        "Collective",
                        target,
                        name,
                        collective_kind="music_group",
                        identity_basis="infobox_source_page_identity",
                    )
                predicate = "MEMBER_OF"
            else:
                continue
            record(
                g2,
                (artist, predicate, target),
                doc,
                method="infobox",
                reference=f"{doc['document_id']}:infobox:{field['field_label']}",
                evidence=field["raw_value"],
                properties=properties,
            )

        sections_by_doc = defaultdict(list)
        for section in sections:
            sections_by_doc[section["document_id"]].append(section)
        for doc in docs:
            cached = pages.get((str(doc["source_page_id"]), doc["source_revision"]))
            people = possible_artists(cached[0], known_titles) if cached else {}
            pending_names = {identity: (title, name) for title, (identity, name) in people.items()}
            for start, end, quote in clauses(doc["text"]):
                if not any(t in match_key(quote) for t in TRIGGERS):
                    continue
                artists, explicit = artist_spans(quote, dictionary, people, doc)
                candidates = {
                    **pending_names,
                    **{key: (None, name) for key, name in explicit.values() if key not in g2.nodes},
                }
                context = next(
                    (s for s in sections_by_doc[doc["document_id"]] if s["start"] <= start < s["end"]), None
                )
                origin = "career_text" if context and context["kind"] == "career" else "article_text"
                ref = f"{doc['document_id']}:{start}:{end}"
                found = False
                for a, relation, b, attrs in artist_relations(quote, artists):
                    found = True
                    for candidate in (a, b):
                        if candidate not in g2.nodes:
                            title, name = candidates[candidate]
                            from urllib.parse import quote as urlquote

                            url = (
                                "https://vi.wikipedia.org/wiki/" + urlquote(title.replace(" ", "_"))
                                if title
                                else None
                            )
                            g2.node(
                                "Artist",
                                candidate,
                                name,
                                wikipedia_url=url,
                                source_urls=[doc["revision_url"]],
                                identity_basis="linked_title_and_explicit_artist_role"
                                if title
                                else "unlinked_source_page_named_songwriter",
                            )
                    record(
                        g2,
                        (a, relation, b),
                        doc,
                        method=origin,
                        reference=ref,
                        evidence=quote,
                        properties={
                            **attrs,
                            "section_id": context["section_id"] if context else None,
                        },
                    )
                for artist, name, attrs in management_mentions(quote, artists):
                    if artist not in g2.nodes:
                        continue
                    found = True
                    org = organization(g2, doc, name, None, "artist_management", links)
                    record(
                        g2,
                        (artist, "MANAGED_BY", org),
                        doc,
                        method=origin,
                        reference=ref,
                        evidence=quote,
                        properties={
                            **attrs,
                            "section_id": context["section_id"] if context else None,
                            "relationship_scope": identifier(
                                doc["document_id"], start, end, attrs["event_type"]
                            ),
                        },
                    )
                if not found:
                    rejects["trigger_without_supported_binding"] += 1
        for a, b, song, first, second, original in list(recording_relations(g2)):
            g2.edge(
                a,
                "PERFORMED_WITH",
                b,
                source_url=original["source_url"],
                source_record=original["source_record"],
                evidence=original["evidence"],
                attribution_method="derived_same_recording_performance_credits",
                validation_status="inferred_candidate",
                storage_rights=original["storage_rights"],
                source_revision=original.get("source_revision"),
                song_id=song,
                relationship_scope=song,
                evidence_origin="derived",
                supporting_edge_ids=[relationship_id(first), relationship_id(second)],
                supporting_evidence_ids=[e["id"] for row in (first, second) for e in edge_evidence(row)],
            )
        if facts:
            from vietmusicgraph.workflows.career_fact_notes import integrate_notes

            fact_stats = integrate_notes(g2, facts, lookup)
        else:
            fact_stats = {}
        structured = {}
        if supplement:
            statement_path = supplement / "wikidata_genres.jsonl"
            if statement_path.is_file():
                genres = {match_key(n["name"]): n["id"] for n in g2.nodes.values() if n["type"] == "Genre"}
                before = len(g2.edges)
                assertions = read_jsonl(statement_path)
                for row in assertions:
                    if row["artist_id"] not in g2.nodes or row["rights"] != "CC0":
                        continue
                    key = genres.setdefault(match_key(row["genre"]), "wikidata:genre:" + row["genre_id"])
                    g2.node("Genre", key, row["genre"])
                    g2.edge(
                        row["artist_id"],
                        "HAS_GENRE",
                        key,
                        source_url=f"https://www.wikidata.org/wiki/{row['qid']}",
                        source_record=f"{row['qid']}:P136:{row['genre_id']}",
                        source_revision=str(row["source_revision"]),
                        evidence=f"Wikidata P136 records genre {row['genre']}.",
                        attribution_method="wikidata_p136_cc0",
                        validation_status="source_supported_candidate",
                        storage_rights="permitted",
                        evidence_origin="wikidata",
                        source_license="CC0",
                    )
                structured["wikidata_genre_assertions"] = len(assertions)
                structured["wikidata_new_genre_edges"] = len(g2.edges) - before
            mb_path = supplement / "musicbrainz_identities.jsonl"
            if mb_path.is_file():
                by_artist = defaultdict(set)
                for row in read_jsonl(mb_path):
                    if row["artist_id"] in g2.nodes and row["rights"] == "CC0_core":
                        by_artist[row["artist_id"]].add(row["mbid"])
                for artist, memberships in by_artist.items():
                    if len(memberships) == 1:
                        g2.nodes[artist]["musicbrainz_mbid"] = next(iter(memberships))
                        g2.nodes[artist]["musicbrainz_identity_scope"] = (
                            "Wikidata P434 and exact MusicBrainz ID"
                        )
                structured["musicbrainz_linked_artists"] = sum(len(v) == 1 for v in by_artist.values())
        versioned = {
            "baseline_run_id": baseline["run_id"],
            "run_id": g2.run_id,
            "nodes": list(g2.nodes.values()),
            "edges": list(g2.edges.values()),
        }
        source_info = {
            "baseline_sha256": sha256(base / "manifest.json"),
            "corpus_sha256": sha256(corpus / "manifest.json"),
            "seed": 20261210,
        }
        if supplement:
            source_info["supplement_sha256"] = sha256(supplement / "documents.jsonl")
            for filename in ("wikidata_genres.jsonl", "musicbrainz_identities.jsonl"):
                if (supplement / filename).is_file():
                    source_info[filename] = sha256(supplement / filename)
        if facts:
            source_info["fact_notes_sha256"] = sha256(facts)
        for stage in ("G1", "G2"):
            tag = output.name + "-" + stage.lower()
            snapshot = {
                **versioned,
                "run_id": tag,
                "baseline_run_id": baseline["run_id"] if stage == "G1" else output.name + "-g1",
            }
            for key in ("nodes", "edges"):
                snapshot[key] = [{**row, "run_id": tag} for row in versioned[key]]
            destination = output / "snapshots" / stage
            if not (destination / "manifest.json").is_file():
                export_run(
                    destination,
                    snapshot,
                    configuration=source_info,
                    sources=[parent["id"]],
                    code_commit=code_commit,
                    rights="Local snapshot with source-specific evidence rights",
                    lifecycle=stage,
                )
            else:
                retained = verify_run(destination)
                if retained["configuration"] != source_info or retained["id"] != tag:
                    raise ValueError(
                        "Existing snapshot has different provenance. Use a new output directory."
                    )
        jsonl(output / "artist_infobox_records.jsonl", fields)
        jsonl(output / "career_section_index.jsonl", sections)
        jsonl(
            output / "topic_extraction_windows.jsonl",
            sorted(
                prioritized,
                key=lambda w: (-w["priority"], w["section_kind"] != "career", w["document_id"], w["start"]),
            ),
        )
        atomic_json(output / "source_html_checksums.json", source_receipts)
        graph = verify_run(output / "snapshots/G2")
        edges = list(g2.edges.values())
        counts = Counter(e["relation"] for e in edges)
        summary = {
            "snapshot": graph["id"],
            "baseline": source_info,
            "articles": len(docs),
            "additional_articles": len(docs) - original_documents,
            "factual_note_contributions": fact_stats,
            "structured_contributions": structured,
            "artist_pages_resolved": len(artist_pages),
            "matched_cached_html": len(pages),
            "artist_infobox_pages_with_fields": len(artist_boxes),
            "infobox_fields": dict(Counter(f["field"] for f in fields)),
            "career_pages": len(career_pages),
            "career_sections": sum(s["kind"] == "career" for s in sections),
            "career_characters": sum(s["end"] - s["start"] for s in sections if s["kind"] == "career"),
            "article_characters": sum(len(d["text"]) for d in docs),
            "topic_windows": len(prioritized),
            "candidate_rejections": dict(rejects),
            "graph": {k: graph["record_counts"][k] for k in ("nodes", "relationships", "nodes_by_type")},
            "topic_edges": {r: counts[r] for r in TOPIC},
            "genres": counts["HAS_GENRE"],
            "evidence_origins": dict(
                Counter(e.get("evidence_origin", "inherited") for e in edges if e["relation"] in TOPIC)
            ),
            "contract_events": dict(Counter(e["event_type"] for e in edges if e.get("event_type"))),
            "temporal_topic_edges": sum(
                bool(e.get("start_date") or e.get("end_date") or e.get("event_year")) for e in edges
            ),
            "organization_roles": dict(
                Counter(role for n in g2.nodes.values() for role in n.get("organization_roles", ()))
            ),
            "scoped_mentorship": sum(
                e["relation"] == "COACHED_BY" and bool(e.get("competition_id") or e.get("stage_scope"))
                for e in edges
            ),
            "topic_slm_windows": 0,
        }
        atomic_json(output / "summary.json", summary)
        return summary
