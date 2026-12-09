"""Vietnamese legal-label extraction and conservative entity linking."""

from collections import Counter, defaultdict
from difflib import get_close_matches
from hashlib import sha256
import re

from vietmusicgraph.knowledge_graph.schema import NODE_TYPES, SCHEMA
from vietmusicgraph.preprocessing.normalize import accentless_candidate_key, match_key

TOKEN = re.compile(r"\w+|[^\w\s]", re.UNICODE)
SENTENCE = re.compile(r"[^.!?\n]+(?:[.!?]+|$)")
NAME = re.compile(r"\w")
NEGATION = re.compile(r"\b(không|chưa|phủ nhận|tin đồn|dự kiến|có thể|sẽ|nghi vấn)\b", re.I)
SEMANTIC = tuple(relation for relation in SCHEMA if relation != "CATALOG_ASSOCIATION")
COMMON = {"anh", "em", "tôi", "ta", "việt", "ngày", "yêu", "về", "đi", "rap", "nhạc", "ca sĩ", "mùa", "min"}

# Cue direction is measured from the subject toward the object.
RULES = {
    "PERFORMED": (r"trình bày|thể hiện|biểu diễn|hát ca khúc|trình diễn", r"(?:do|bởi)"),
    "PRODUCED": (r"sản xuất âm nhạc|sản xuất(?:\s+ca khúc)?|phối khí|hòa âm", r"(?:do|bởi)"),
    "FEATURED_ON": (r"góp giọng|góp mặt trong ca khúc|feat\.?", r"(?:feat\.?|góp giọng bởi)"),
    "SONGWRITER_OF": (r"sáng tác|viết ca khúc|đồng sáng tác|chắp bút", r"(?:do|bởi)"),
    "RELEASED": (r"phát hành|ra mắt", r"(?:do|bởi)"),
    "CONTAINS": (r"bao gồm|gồm|có ca khúc|chứa|đưa vào", r"(?:nằm trong|thuộc)"),
    "AFFILIATED_WITH": (r"thành viên (?:của |nhóm )?|gia nhập|trực thuộc", r"(?:gồm|có thành viên)"),
    "CONTESTANT_IN": (r"thí sinh|dự thi|tham gia", r"(?:thí sinh có|gồm thí sinh)"),
    "COACH_IN": (r"huấn luyện viên|huấn luyện tại", r"(?:huấn luyện viên là|mời huấn luyện viên)"),
    "JUDGE_IN": (r"giám khảo|chấm thi", r"(?:giám khảo là|mời giám khảo)"),
    "HAS_GENRE": (r"thuộc thể loại|mang thể loại|theo phong cách", r"(?:có tiêu biểu là)"),
}
SILVER_CUES = {
    "PERFORMED": r"trình bày|thể hiện|biểu diễn",
    "PRODUCED": r"sản xuất âm nhạc|nhà sản xuất",
    "SONGWRITER_OF": r"sáng tác|nhạc sĩ",
    "RELEASED": r"phát hành",
    "CONTAINS": r"bao gồm|nằm trong|có trong",
    "AFFILIATED_WITH": r"thành viên|gia nhập",
    "CONTESTANT_IN": r"thí sinh|dự thi",
    "COACH_IN": r"huấn luyện viên",
    "JUDGE_IN": r"giám khảo",
    "HAS_GENRE": r"thể loại",
}


def key(value):
    return match_key(value).replace("–", "-").replace("—", "-")


def identifier(*parts):
    return sha256("|".join(str(part) for part in parts).encode()).hexdigest()[:24]


class Dictionary:
    def __init__(self, graph):
        self.nodes = {n["id"]: n for n in graph["nodes"]}
        self.names = defaultdict(set)
        self.unaccented = defaultdict(set)
        self.forms = {}
        for node in self.nodes.values():
            aliases = node.get("aliases") or ()
            if isinstance(aliases, str):
                aliases = aliases.split("|")
            for form in (node["name"], *aliases):
                normalized = key(form)
                if normalized and len(normalized) >= 3:
                    self.names[normalized].add(node["id"])
                    self.unaccented[accentless_candidate_key(form)].add(node["id"])
                    self.forms[normalized] = tuple(TOKEN.findall(normalized))
        self.prefixes = defaultdict(lambda: defaultdict(list))
        for normalized, words in self.forms.items():
            if words and (normalized not in COMMON or self.is_artist_case_sensitive(normalized)):
                self.prefixes[words[0]][len(words)].append((words, normalized))
        self.external = defaultdict(set)
        self.neighbors = defaultdict(set)
        for node in self.nodes.values():
            for field in (
                "itunes_artist_id",
                "itunes_track_id",
                "itunes_collection_id",
                "wikidata_qid",
                "isrc",
            ):
                if node.get(field):
                    self.external[(field, str(node[field]))].add(node["id"])
        for row in graph["edges"]:
            if row["validation_status"] == "source_supported_candidate":
                self.neighbors[row["source"]].add(row["target"])
                self.neighbors[row["target"]].add(row["source"])

    def is_artist_case_sensitive(self, name):
        return any(self.nodes[identifier]["type"] == "Artist" for identifier in self.names[name])

    def resolve(self, surface, kind=None, context=(), external=None, fuzzy=True):
        k = key(surface)
        matches = self.names.get(k, set())
        candidates = sorted(
            identifier for identifier in matches if not kind or self.nodes[identifier]["type"] == kind
        )
        if external:
            anchored = self.external.get(external, set())
            exact = (
                [identifier for identifier in candidates if identifier in anchored]
                if candidates
                else sorted(anchored)
            )
            exact = [identifier for identifier in exact if not kind or self.nodes[identifier]["type"] == kind]
            if len(exact) == 1:
                return exact[0], exact, "external_identifier"
        if len(candidates) == 1:
            n = self.nodes[candidates[0]]
            return n["id"], candidates, "canonical_name" if key(n["name"]) == k else "exact_alias"
        if len(candidates) > 1 and context:
            scores = [
                (len(self.neighbors[identifier] & set(context)), identifier) for identifier in candidates
            ]
            scores.sort(reverse=True)
            if scores[0][0] >= 2 and scores[0][0] > scores[1][0]:
                return scores[0][1], candidates, "two_context_neighbors"
        if candidates:
            return None, candidates, "ambiguous"
        normalized_options = sorted(
            identifier
            for identifier in self.unaccented.get(accentless_candidate_key(surface), ())
            if not kind or self.nodes[identifier]["type"] == kind
        )
        if normalized_options:
            return None, normalized_options, "diacritic_variant_review"
        if fuzzy and len(k) >= 5:
            options = get_close_matches(k, self.names, n=3, cutoff=0.91)
            proposed = sorted(
                {
                    identifier
                    for option in options
                    for identifier in self.names[option]
                    if not kind or self.nodes[identifier]["type"] == kind
                }
            )
            if proposed:
                return None, proposed, "fuzzy_review"
        return None, [], "new_candidate"

    def spans(self, text, *, reference=False):
        tokens = list(TOKEN.finditer(text))
        normal = [key(token[0]) for token in tokens]
        i = 0
        spans = []
        while i < len(tokens):
            matched = None
            for n, forms in sorted(self.prefixes.get(normal[i], {}).items(), reverse=True):
                sample = tuple(normal[i : i + n])
                for words, name in forms:
                    if sample != words:
                        continue
                    start, end = tokens[i].start(), tokens[i + n - 1].end()
                    surface = text[start:end]
                    if name in COMMON and not (surface.isupper() and self.is_artist_case_sensitive(name)):
                        continue
                    if reference and len(name) < 5 and not surface.isupper():
                        continue
                    matched = (surface, start, end, name, n)
                    break
                if matched:
                    break
            if not matched:
                i += 1
                continue
            surface, start, end, name, n = matched
            kinds = {self.nodes[item]["type"] for item in self.names[name]}
            if len(kinds) == 1:
                kind = next(iter(kinds))
                canonical, candidates, how = self.resolve(surface, kind)
                if not reference or (canonical and key(self.nodes[canonical]["name"]) == name):
                    spans.append(
                        {
                            "surface": surface,
                            "start": start,
                            "end": end,
                            "type": kind,
                            "entity_id": canonical,
                            "candidate_ids": candidates,
                            "linking_method": how,
                            "status": "linked" if canonical else "ambiguous",
                        }
                    )
            elif not reference:
                spans.append(
                    {
                        "surface": surface,
                        "start": start,
                        "end": end,
                        "type": None,
                        "entity_id": None,
                        "candidate_ids": sorted(self.names[name]),
                        "linking_method": "cross_type_ambiguity",
                        "status": "ambiguous",
                    }
                )
            i += n
        context = {span["entity_id"] for span in spans if span["entity_id"]}
        for span in spans:
            if not reference and not span["entity_id"] and span["type"]:
                linked, _, method = self.resolve(span["surface"], span["type"], context, fuzzy=False)
                if linked:
                    span.update(entity_id=linked, linking_method=method, status="linked")
        return spans

    def model_spans(self, text, rows, context=(), *, source_quotes=()):
        results, errors = [], Counter()
        seen = set()
        for row in rows:
            surface, kind = row["surface"].strip(), row["type"]
            if not surface or kind not in NODE_TYPES:
                errors["bad_label_or_empty"] += 1
                continue
            occurrences = list(re.finditer(r"(?<!\w)" + re.escape(surface) + r"(?!\w)", text, flags=re.I))
            if len(occurrences) > 1 and source_quotes:
                anchored = set()
                for proposal in source_quotes:
                    quote = proposal.get("evidence")
                    if not quote or key(surface) not in {
                        key(proposal.get(role, "")) for role in ("subject", "object")
                    }:
                        continue
                    start = text.find(quote)
                    if start < 0 or text.find(quote, start + 1) >= 0:
                        continue
                    anchored.update(
                        match
                        for match in occurrences
                        if start <= match.start() and match.end() <= start + len(quote)
                    )
                if len(anchored) == 1:
                    occurrences = list(anchored)
            if len(occurrences) != 1:
                errors["absent_or_multiple_span"] += 1
                continue
            match = occurrences[0]
            marker = (match.start(), match.end(), kind)
            if marker in seen:
                continue
            seen.add(marker)
            canonical, candidates, how = self.resolve(match[0], kind, context)
            status = "linked" if canonical else "ambiguous" if candidates else "new_candidate"
            results.append(
                {
                    "surface": match[0],
                    "start": match.start(),
                    "end": match.end(),
                    "type": kind,
                    "entity_id": canonical,
                    "candidate_ids": candidates,
                    "linking_method": how,
                    "status": status,
                }
            )
        return results, dict(errors)


def rule_relations(text, spans):
    out = {}
    for match in SENTENCE.finditer(text):
        evidence = match[0].strip()
        if len(evidence) > 380 or NEGATION.search(evidence):
            continue
        inside = [row for row in spans if row["entity_id"] and match.start() <= row["start"] < match.end()]
        for index, first in enumerate(inside[:-1]):
            second = inside[index + 1]
            between = text[first["end"] : second["start"]].strip()
            after = text[second["end"] : match.end()]
            if len(between) > 58 or not between or re.search(r"[;:]", between):
                continue
            for direction, (subject, obj) in enumerate(((first, second), (second, first))):
                if subject["entity_id"] == obj["entity_id"]:
                    continue
                for relation, cues in RULES.items():
                    valid_sources, valid_target = SCHEMA[relation]
                    if subject["type"] not in valid_sources or obj["type"] != valid_target:
                        continue
                    cue = re.search(cues[direction], between, re.I)
                    reverse_voice = direction == 1 and relation in {
                        "PERFORMED",
                        "PRODUCED",
                        "SONGWRITER_OF",
                        "RELEASED",
                    }
                    if not cue or (reverse_voice and not re.search(cues[0], after[:45], re.I)):
                        continue
                    direct = (subject["entity_id"], relation, obj["entity_id"])
                    start = match.start() + len(match[0]) - len(match[0].lstrip())
                    out[(direct, start)] = {
                        "subject_id": direct[0],
                        "predicate": relation,
                        "object_id": direct[2],
                        "subject": subject["surface"],
                        "object": obj["surface"],
                        "evidence": evidence,
                        "start": start,
                        "end": start + len(evidence),
                        "method": "explicit_vietnamese_pattern",
                    }
    return list(out.values())


def silver_relations(text, spans, supported):
    found = {}
    for match in SENTENCE.finditer(text):
        if NEGATION.search(match[0]):
            continue
        group = [m for m in spans if m["entity_id"] and match.start() <= m["start"] < match.end()]
        for left in group:
            for right in group:
                for relation in supported.get((left["entity_id"], right["entity_id"]), ()):
                    cue = SILVER_CUES.get(relation)
                    if cue and re.search(cue, match[0], re.I):
                        identity = (left["entity_id"], relation, right["entity_id"])
                        found[identity] = {
                            "subject_id": identity[0],
                            "predicate": relation,
                            "object_id": identity[2],
                            "evidence": match[0].strip(),
                            "method": "existing_source_supported_tuple_and_text_cue",
                        }
    return list(found.values())


def candidate_entity_id(document_id, kind, surface):
    return f"text:{kind.lower()}:{identifier(document_id, kind, key(surface))}"


def assess_model_relations(text, rows, mentions, rules):
    from vietmusicgraph.knowledge_graph.semantic_evidence import enclosing_clause, semantic_issue

    accepted, rejected = [], []
    mapping = defaultdict(dict)
    for mention in mentions:
        endpoint = mention.get("entity_id") or mention.get("candidate_entity_id")
        if endpoint:
            mapping[key(mention["surface"])][endpoint] = mention
    rule_ids = {(r["subject_id"], r["predicate"], r["object_id"]) for r in rules}
    for row in rows:
        subject, obj = mapping[key(row["subject"])], mapping[key(row["object"])]
        relation, quote = row["predicate"], row["evidence"].strip()
        start = text.find(quote)
        category = None
        if relation not in SEMANTIC:
            category = "label"
        elif not quote or start < 0 or text.find(quote, start + 1) != -1:
            category = "evidence_quote"
        else:
            sources, target = SCHEMA[relation]
            compatible_left = [(i, m) for i, m in subject.items() if m["type"] in sources]
            compatible_right = [(i, m) for i, m in obj.items() if m["type"] == target]
            if not subject or not obj or len(compatible_left) > 1 or len(compatible_right) > 1:
                category = "unlinked_or_ambiguous"
            elif not compatible_left or not compatible_right:
                category = "direction_or_type"
            else:
                subject_id, left = compatible_left[0]
                object_id, right = compatible_right[0]
                if subject_id == object_id:
                    category = "direction_or_type"
                else:
                    clause = enclosing_clause(text, start, start + len(quote))
                    category = semantic_issue(
                        quote, left["surface"], relation, right["surface"], clause=clause
                    )
        if category:
            rejection = {**row, "reason": category}
            if category in {"unsupported_relation_semantics", "negated_or_uncertain_evidence"}:
                rejection["proposal"] = {
                    "subject_id": subject_id,
                    "predicate": relation,
                    "object_id": object_id,
                    "subject": left["surface"],
                    "object": right["surface"],
                    "evidence": quote,
                    "start": start,
                    "end": start + len(quote),
                    "method": "model_unverified_source_span",
                    "candidate_origin": "uncertain",
                    "semantic_reason": category,
                }
            rejected.append(rejection)
        else:
            shared = (subject_id, relation, object_id) in rule_ids
            accepted.append(
                {
                    "subject_id": subject_id,
                    "predicate": relation,
                    "object_id": object_id,
                    "subject": left["surface"],
                    "object": right["surface"],
                    "evidence": quote,
                    "start": start,
                    "end": start + len(quote),
                    "method": "model_and_explicit_pattern" if shared else "model_verified_source_span",
                    "candidate_origin": "corroborated" if shared else "slm_discovered",
                }
            )
    return accepted, rejected
