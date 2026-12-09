"""Vietnamese query planning and bounded evidence-grounded graph answers."""

from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path
import re
from time import perf_counter

from vietmusicgraph.core.io import read_json
from vietmusicgraph.evaluation.graph_quality import eligibility
from vietmusicgraph.preprocessing.normalize import accentless_candidate_key

from .repository import LocalGraphRepository
from .text_index import TextIndex, fuse_rankings

PERFORM = {"PERFORMED", "FEATURED_ON"}
CREDITS = PERFORM | {"PRODUCED", "SONGWRITER_OF"}
COMPETITION = {"CONTESTANT_IN", "COACH_IN", "JUDGE_IN"}
PROFILE_RELATIONS = CREDITS | COMPETITION | {"AFFILIATED_WITH", "RELEASED", "HAS_GENRE"}
QUOTED = re.compile(r'["“«](.*?)["”»]')


@dataclass(frozen=True)
class PlannedQuestion:
    intent: str
    entity_queries: tuple[str, ...]
    selected_entities: tuple[str, ...]
    candidates: tuple[dict, ...]
    allowed_relationships: tuple[str, ...]
    max_hops: int
    aggregation: str | None
    expected_answer_type: str
    required_evidence: str
    filters: dict


def _intent(question):
    from .career_reasoning import SPECS, topic_intent

    if official := topic_intent(question):
        return official, "Artist", 4 if official == "cross_relation_path" else SPECS[official][2]
    key = accentless_candidate_key(question)
    if any(text in key for text in ("loi mang", "hat nhan", "k-core", "k core")):
        return "core", None, 0
    if "pagerank" in key and any(text in key for text in ("so sanh", "ai cao hon", "cao hon")):
        return "pagerank_comparison", "Artist", 0
    if "pagerank" in key or any(text in key for text in ("xep hang", "dung dau", "top ")):
        return "ranking", None, 0
    if any(text in key for text in ("cong dong", "nhom mang", "cum mang")):
        return "community", "Artist", 0
    if any(
        text in key
        for text in ("nha san xuat chung", "cung nha san xuat", "chung producer", "san xuat chung")
    ):
        return "shared_producers", "Artist", 4
    if any(
        text in key
        for text in (
            "lop thi chung",
            "cuoc thi nao chung",
            "cung tham gia",
            "chung cuoc thi",
            "thi chung",
            "cung gop mat o chuong trinh",
        )
    ):
        return "shared_competitions", "Artist", 2
    if any(
        text in key
        for text in (
            "duong di",
            "may buoc",
            "ket noi qua",
            "lien ket giua",
            "lo trinh",
            "ket noi album",
            "noi hai nghe si",
        )
    ):
        return "path", "Artist", 4
    if any(text in key for text in ("bao nhieu bai", "bao nhieu ca khuc", "dem bai")):
        return "count_songs", "Artist", 1
    if any(text in key for text in ("so sanh", "ai cao hon", "ai nhieu bai hon")):
        return "comparison", "Artist", 1
    if any(
        text in key
        for text in (
            "hop tac",
            "cung hat",
            "bai hat chung",
            "san pham chung",
            "ca khuc chung",
            "giong ca nao cung",
            "lam nhac chung",
        )
    ):
        return "shared_products", "Artist", 2
    if "album" in key and any(
        text in key
        for text in (
            "gom",
            "bai nao",
            "ca khuc nao",
            "thuoc album",
            "danh sach",
            "co nhung",
            "ca khuc cua album",
        )
    ):
        if "phat hanh" in key:
            return "artist_album_songs", "Artist", 2
        return "album", "Album", 1
    if any(
        text in key
        for text in (
            "ai hat",
            "ai trinh bay",
            "giong ca",
            "nguoi sang tac",
            "ai sang tac",
            "ai san xuat",
            "credit",
            "cua ai",
        )
    ):
        if "sang tac" in key:
            return "songwriter", "Song", 1
        if "san xuat" in key:
            return "producer", "Song", 1
        return "credits", "Song", 1
    if any(
        text in key for text in ("thi sinh", "huan luyen vien", "giam khao", "chuong trinh nao", "cuoc thi")
    ):
        return "competition", None, 1
    if any(
        text in key
        for text in (
            "gioi thieu",
            "ho so",
            "thong tin",
            "la ai",
            "da hat",
            "bieu dien",
            "bai nao",
            "ca khuc nao",
            "trinh bay nhung",
        )
    ):
        return "artist_profile", "Artist", 1
    return "unknown", None, 0


def _intent_relations(intent):
    from .career_reasoning import SPECS

    if intent in SPECS:
        return SPECS[intent][0]
    return {
        "artist_profile": PROFILE_RELATIONS,
        "shared_products": CREDITS,
        "shared_producers": PERFORM | {"PRODUCED"},
        "shared_competitions": COMPETITION,
        "album": {"CONTAINS"},
        "artist_album_songs": {"RELEASED", "CONTAINS"},
        "competition": COMPETITION,
        "credits": PERFORM,
        "songwriter": {"SONGWRITER_OF"},
        "producer": {"PRODUCED"},
        "path": CREDITS | {"RELEASED", "CONTAINS", "AFFILIATED_WITH"},
        "count_songs": PERFORM,
        "comparison": PERFORM,
    }.get(intent, set())


def _targets(intent):
    from .career_reasoning import SPECS

    if intent in SPECS:
        return SPECS[intent][2]
    if intent in {
        "shared_products",
        "shared_producers",
        "shared_competitions",
        "path",
        "comparison",
        "pagerank_comparison",
    }:
        return 2
    return 0 if intent in {"ranking", "core", "unknown"} else 1


class GraphQA:
    def __init__(self, repository, text_index=None, analytics=None, analytics_path=None, dense=None):
        self.repository = repository
        self.text_index = text_index
        self.analytics = analytics
        self.analytics_path = analytics_path
        self.dense = dense

    @classmethod
    def from_paths(cls, snapshot, corpus_dir=None, analytics_dir=None, *, eligibility="working", dense=None):
        repository = LocalGraphRepository.from_path(snapshot, eligibility=eligibility)
        index = TextIndex.from_path(corpus_dir) if corpus_dir else None
        stats_data, path = None, None
        if analytics_dir:
            analytics_dir = Path(analytics_dir)
            choices = (
                [analytics_dir]
                if analytics_dir.is_file()
                else [
                    analytics_dir / "artist_metrics.json",
                    *sorted(analytics_dir.glob("*/artist_metrics.json")),
                ]
            )
            for choice in choices:
                if choice.is_file():
                    candidate = read_json(choice)
                    if (
                        candidate["snapshot_id"] == repository.snapshot_id
                        and eligibility in candidate["policies"]
                    ):
                        stats_data = candidate["policies"][eligibility]
                        path = choice.as_posix()
                        break
        return cls(repository, index, stats_data, path, dense)

    def plan(
        self,
        question: str,
        *,
        max_hops: int = 4,
        entity_linking: bool = True,
        intent_spec=None,
        surfaces=None,
    ) -> PlannedQuestion:
        intent, entity_type, required = intent_spec or _intent(question)
        targets = _targets(intent)
        entities, ambiguous, queries = [], [], []
        quoted = surfaces if surfaces is not None else QUOTED.findall(question)
        if not targets:
            mentions = []
        elif quoted:
            mentions = [
                (
                    word,
                    tuple(
                        row["id"]
                        for row in self.repository.lookup(word, entity_type)
                        if row["match"] == "exact_or_alias"
                        and (
                            entity_linking
                            or accentless_candidate_key(row["name"]) == accentless_candidate_key(word)
                        )
                    ),
                )
                for word in quoted[:targets]
            ]
        else:
            mentions = self.repository.mentions(question, entity_type) if entity_linking else []
        for surface, ids in mentions:
            if len(entities) >= targets:
                break
            queries.append(surface)
            permitted = tuple(identifier for identifier in ids if identifier not in entities)
            if len(permitted) == 1:
                entities.append(permitted[0])
            elif permitted:
                ambiguous.extend(self.repository.nodes[identifier] for identifier in permitted[:8])
        if targets and len(entities) < targets and not ambiguous:
            for word in quoted[:targets]:
                candidates = self.repository.lookup(word, entity_type, limit=5)
                ambiguous.extend(
                    {**row, "selection": "requires_confirmation"}
                    for row in candidates
                    if row["id"] not in entities
                )
        requested = re.search(r"\btop\s+(\d{1,2})\b", question, flags=re.IGNORECASE)
        filters = {
            "eligibility": self.repository.eligibility,
            "requested_results": int(requested[1]) if requested else None,
            "required_hops": required,
            "required_entities": targets,
        }
        aggregations = {"count_songs", "ranking", "community", "comparison", "core", "pagerank_comparison"}
        aggregation = intent if intent in aggregations else None
        kind = "number" if intent == "count_songs" else "path" if intent == "path" else "entities"
        return PlannedQuestion(
            intent,
            tuple(queries),
            tuple(entities),
            tuple(ambiguous[:10]),
            tuple(sorted(_intent_relations(intent))),
            min(max(0, max_hops), required),
            aggregation,
            kind,
            "path_or_measured_analytics",
            filters,
        )

    def _songs(self, artist):
        return {
            edge["target"]: edge
            for edge in self.repository.neighbors(artist, PERFORM, limit=20_000)
            if edge["source"] == artist
        }

    def _shared(self, one, two, allowed, *, limit):
        def targets(artist):
            rows = {}
            for edge in self.repository.neighbors(artist, allowed, limit=20_000):
                if edge["source"] == artist:
                    rows.setdefault(edge["target"], edge["id"])
            return rows

        left, right = targets(one), targets(two)
        return [
            (node, (one, node, two), (left[node], right[node]))
            for node in sorted(left.keys() & right.keys())[:limit]
        ]

    def _shared_producers(self, first, second, *, limit):
        def conditions(artist):
            matches = defaultdict(list)
            for song, performer_edge in self._songs(artist).items():
                for edge in self.repository.neighbors(song, {"PRODUCED"}, limit=100):
                    if edge["target"] == song and edge["source"] not in {first, second}:
                        matches[edge["source"]].append((song, performer_edge["id"], edge["id"]))
            return matches

        left, right = conditions(first), conditions(second)
        results = []
        for producer in sorted(left.keys() & right.keys()):
            pair = next(((a, b) for a in left[producer] for b in right[producer] if a[0] != b[0]), None)
            if pair:
                (song_a, performed_a, produced_a), (song_b, performed_b, produced_b) = pair
                results.append(
                    (
                        producer,
                        (first, song_a, producer, song_b, second),
                        (performed_a, produced_a, produced_b, performed_b),
                    )
                )
                if len(results) >= limit:
                    break
        return results

    def _artist_album(self, artist, *, limit):
        rows = {}
        for release in self.repository.neighbors(artist, {"RELEASED"}, limit=300):
            album = release["target"]
            for edge in self.repository.neighbors(album, {"CONTAINS"}, limit=300):
                song = edge["target"]
                rows.setdefault(song, (song, (artist, album, song), (release["id"], edge["id"])))
        return [rows[key] for key in sorted(rows)[:limit]]

    def _analytics_answer(self, plan, limit):
        if not self.analytics:
            return None
        artists = self.analytics["artists"]
        if not artists:
            return None
        if plan.intent == "core":
            max_core = max(row["core"] for row in artists)
            members = sorted(
                (row for row in artists if row["core"] == max_core),
                key=lambda row: (-float(row["pagerank"]), row["id"]),
            )
            selected = members[: min(plan.filters["requested_results"] or limit, limit)]
            names = ", ".join(self.repository.nodes[row["id"]]["name"] for row in selected)
            answer = f"Lõi k-core lớn nhất có k = {max_core} và {len(members)} nghệ sĩ. Danh sách hiển thị gồm {names}."
            return (
                answer,
                [row["id"] for row in selected],
                {
                    "max_core": max_core,
                    "member_count": len(members),
                    "results": selected,
                },
            )
        if plan.intent == "ranking":
            rows = sorted(artists, key=lambda item: (-float(item["pagerank"]), item["id"]))
            selected = rows[: min(plan.filters["requested_results"] or 3, limit)]
            text = (
                "Xếp hạng PageRank trong mạng "
                + self.repository.eligibility
                + ": "
                + ", ".join(
                    f"{row.get('name', self.repository.nodes[row['id']]['name'])} ({float(row['pagerank']):.5f})"
                    for row in selected
                )
            )
            return text, [row["id"] for row in selected], {"results": selected}
        by_id = {artist["id"]: artist for artist in artists}
        if plan.intent == "pagerank_comparison":
            if any(identifier not in by_id for identifier in plan.selected_entities):
                return None
            rows = [by_id[identifier] for identifier in plan.selected_entities]
            ordered = sorted(rows, key=lambda row: -float(row["pagerank"]))
            scores = [float(row["pagerank"]) for row in ordered]
            names = [self.repository.nodes[row["id"]]["name"] for row in ordered]
            tied = scores[0] == scores[1]
            conclusion = "Hai nghệ sĩ có cùng PageRank" if tied else f"{names[0]} có PageRank cao hơn"
            answer = f"{conclusion}. {names[0]} đạt {scores[0]:.6g} và {names[1]} đạt {scores[1]:.6g}."
            return answer, [row["id"] for row in (ordered if tied else ordered[:1])], {"results": ordered}
        selected_id = plan.selected_entities[0]
        selected = by_id.get(selected_id)
        if not selected:
            return None
        community = selected["community"]
        members = [row for row in artists if row["community"] == community]
        representative = sorted(
            members, key=lambda row: (-float(row.get("community_pagerank", 0)), row["id"])
        )
        rep = representative[0] if representative else selected
        text = (
            f"{self.repository.nodes[selected_id]['name']} thuộc cộng đồng {community} trong mạng chiếu. "
            f"Cộng đồng có {len(members)} nghệ sĩ. Đại diện theo PageRank nội bộ là "
            f"{self.repository.nodes[rep['id']]['name']}."
        )
        return (
            text,
            [rep["id"]],
            {"community": community, "member_count": len(members), "representative": rep["id"]},
        )

    def _chunks(self, question, plan, method, limit):
        if not self.text_index or method not in {"lexical", "dense", "hybrid", "hybrid_sna"}:
            return []
        if method == "dense":
            return self.dense.query(question, limit=limit) if self.dense else []
        choices = [self.text_index.query(question, limit=limit)]
        if method in {"hybrid", "hybrid_sna"}:
            entity_query = " ".join(self.repository.nodes[item]["name"] for item in plan.selected_entities)
            if entity_query:
                choices.append(self.text_index.query(entity_query, limit=limit))
            if self.dense:
                choices.append(self.dense.query(question, limit=limit))
        return fuse_rankings(choices, limit=limit)

    @staticmethod
    def _sources(facts, chunks):
        sources = {}
        for fact in facts:
            for record in fact["evidence"]:
                item = {
                    "url": record["source_url"],
                    "source_url": record["source_url"],
                    "type": "graph_evidence",
                    "reference": record["source_record"],
                    "evidence_id": record["id"],
                    "rights": record["storage_rights"],
                    "validation_status": record["validation_status"],
                }
                sources[(item["url"], record["id"])] = item
        for chunk in chunks:
            url = chunk.get("revision_url") or chunk["source_url"]
            sources[(url, chunk["chunk_id"])] = {
                "url": url,
                "source_url": url,
                "type": "context_only",
                "chunk_id": chunk["chunk_id"],
                "rights": chunk["source_rights"],
                "title": chunk.get("title"),
                "attribution_url": chunk.get("attribution_url"),
            }
        return list(sources.values())

    def answer(
        self,
        question: str,
        *,
        method="hybrid",
        max_hops=4,
        limit=12,
        entity_linking=True,
        validate_evidence=True,
        schema_constraints=True,
        planned=None,
    ) -> dict:
        started = perf_counter()
        if method not in {
            "lexical",
            "dense",
            "one_hop",
            "multi_hop",
            "hybrid",
            "hybrid_sna",
            "deterministic",
        }:
            raise ValueError(f"Unsupported QA method: {method}")
        if len(question) > 2000:
            raise ValueError("Question exceeds the context budget")
        limit = max(1, min(int(limit), 25))
        if method == "one_hop":
            max_hops = min(max_hops, 1)
        plan = planned or self.plan(question, max_hops=max_hops, entity_linking=entity_linking)
        retrieved = self._chunks(question, plan, method, min(limit, 6))
        result = {
            "question": question,
            "answer": None,
            "abstained": True,
            "abstention_reason": None,
            "snapshot_id": self.repository.snapshot_id,
            "intent": plan.intent,
            "plan": asdict(plan),
            "facts": [],
            "paths": [],
            "sources": [],
            "answer_entities": [],
            "numeric_answer": None,
            "model": None,
            "evidence_status": "insufficient",
            "method": method,
            "context": {"text_chunks": [{**row, "text": row["text"][:450]} for row in retrieved]},
            "retrieval": {
                "entities": list(plan.selected_entities),
                "chunks": [row["chunk_id"] for row in retrieved],
            },
        }

        def conclude(reason=None):
            result["abstention_reason"] = reason
            result["latency_ms"] = (perf_counter() - started) * 1000
            return result

        if method in {"lexical", "dense"}:
            result["sources"] = self._sources([], retrieved)
            return conclude(
                "Đã tìm đoạn liên quan. Cần thêm bằng chứng để kết luận câu hỏi này."
                if retrieved
                else "Chưa tìm được đoạn văn bản phù hợp."
            )
        if plan.candidates:
            return conclude("Tên thực thể cần được xác nhận. Hãy chọn một ứng viên cụ thể.")
        if plan.intent == "unknown":
            return conclude("Câu hỏi chưa khớp với mẫu truy vấn có thể kiểm tra bằng chứng.")
        if len(plan.selected_entities) < plan.filters["required_entities"]:
            return conclude("Chưa tìm được thực thể phù hợp trong ảnh chụp.")
        if plan.max_hops < plan.filters["required_hops"]:
            return conclude("Ngân sách số bước chưa đủ để xác minh yêu cầu.")
        if plan.intent in {"ranking", "community", "core", "pagerank_comparison"}:
            outcome = (
                self._analytics_answer(plan, limit) if method in {"hybrid_sna", "deterministic"} else None
            )
            if not outcome:
                return conclude("Thiếu kết quả phân tích mạng khớp ảnh chụp và chính sách đang dùng.")
            text, nodes, metrics = outcome
            result.update(
                answer=text,
                answer_entities=nodes,
                network_metrics=metrics,
                abstained=False,
                evidence_status="derived_network_measurement",
                sources=[
                    {
                        "type": "analytics",
                        "artifact": self.analytics_path,
                        "reference": f"{self.repository.snapshot_id}:{self.repository.eligibility}",
                    }
                ],
            )
            return conclude()
        found, numeric = self._reason(plan, limit, schema_constraints)
        if not found:
            return conclude("Chưa tìm thấy đường đi hợp lệ theo quan hệ và chính sách đã chọn.")
        records = [self.repository.path_record(route, ids) for _, route, ids in found]
        unique = dict.fromkeys(identifier for _, _, ids in found for identifier in ids)
        facts = [self.repository.fact(identifier) for identifier in unique]
        if validate_evidence and any(
            eligibility(self.repository.edges[identifier]) == "excluded" for identifier in unique
        ):
            return conclude("Đường đi thiếu bằng chứng đạt yêu cầu.")
        entities = list(dict.fromkeys(item for item, _, _ in found))
        names = [self.repository.nodes[item]["name"] for item in entities]
        used_inferred = any(row["eligibility"] == "working_only" for row in facts)
        qualifier = (
            " Kết quả có cạnh ứng viên suy ra."
            if used_inferred
            else " Bằng chứng là dữ liệu ứng viên có nguồn hỗ trợ."
        )
        if plan.intent == "count_songs":
            text = f"Đồ thị ghi nhận {numeric} ca khúc khác nhau cho thực thể được chọn."
        elif plan.intent == "comparison":
            text = f"Đồ thị ghi nhận số ca khúc theo thứ tự hỏi là {numeric[0]} và {numeric[1]}."
        elif plan.intent in {"path", "cross_relation_path"}:
            text = (
                "Đường đi theo các sản phẩm hoặc quan hệ hợp lệ: "
                + " → ".join(self.repository.nodes[item]["name"] for item in records[0]["entity_ids"])
                + "."
            )
        else:
            text = "Kết quả trong ảnh chụp: " + ", ".join(names) + "."
        result.update(
            answer=text + qualifier,
            abstained=False,
            facts=facts,
            paths=records,
            sources=self._sources(facts, retrieved),
            answer_entities=entities,
            evidence_status="includes_inferred_candidates"
            if used_inferred
            else "source_supported_candidates",
            numeric_answer=numeric,
        )
        return conclude()

    def _reason(self, plan, limit, schema_constraints):
        from .career_reasoning import SPECS, topic_paths

        if plan.intent in SPECS:
            return topic_paths(self.repository, plan, limit), None
        one, *remaining = plan.selected_entities
        hop = plan.max_hops
        allowed = set(plan.allowed_relationships)
        intent = plan.intent
        if intent in {"shared_products", "shared_competitions"}:
            if not schema_constraints:
                allowed = PROFILE_RELATIONS | {"CONTAINS"}
            return self._shared(one, remaining[0], allowed, limit=limit), None
        if intent == "shared_producers":
            return self._shared_producers(one, remaining[0], limit=limit), None
        if intent == "artist_album_songs":
            return self._artist_album(one, limit=limit), None
        if intent == "path":
            path = self.repository.shortest_path(one, remaining[0], allowed, max_hops=hop)
            return [(path[0][1], *path)] if path else [], None
        if intent in {"count_songs", "comparison"}:
            selected = plan.selected_entities
            counts = [self._songs(artist) for artist in selected]
            found = [
                (song, (artist, song), (row["id"],))
                for artist, songs in zip(selected, counts, strict=True)
                for song, row in sorted(songs.items())[: max(1, limit // len(selected))]
            ]
            return found, len(counts[0]) if intent == "count_songs" else list(map(len, counts))
        found = {}
        for edge in self.repository.neighbors(one, allowed, limit=20_000):
            if intent == "album" and edge["source"] != one:
                continue
            if intent in {"credits", "songwriter", "producer"} and edge["target"] != one:
                continue
            other = self.repository.opposite(edge, one)
            found.setdefault(other, (other, (one, other), (edge["id"],)))
            if len(found) >= limit:
                break
        return list(found.values()), None
