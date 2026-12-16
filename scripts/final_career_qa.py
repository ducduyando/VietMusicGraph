"""Final fixed-set GraphRAG evaluation over the frozen career snapshot pair."""

import argparse
from collections import Counter, defaultdict
import hashlib
from pathlib import Path
from statistics import fmean
from time import perf_counter

import matplotlib.pyplot as plt
import networkx as nx
import requests
import yaml

from vietmusicgraph.core.io import atomic_json, read_json, sha256
from vietmusicgraph.core.tables import write_table
from vietmusicgraph.enrichment.corpus_builder import jsonl
from vietmusicgraph.evaluation.extraction_benchmark import inference_settings
from vietmusicgraph.evaluation.fair_graphrag import TEXT_MODEL_SCHEMA, common_test_questions
from vietmusicgraph.evaluation.qa_benchmark import _generated_answer, _setup
from vietmusicgraph.evaluation.qa_metrics import (
    DIRECTIONS,
    aggregate,
    evaluate_prediction,
    paired_bootstrap,
    quantiles,
)
from vietmusicgraph.graphrag.career_reasoning import SPECS
from vietmusicgraph.graphrag.model_reasoning import (
    grounded_generation,
    model_plan,
    production_answer,
    verbalize_verified_answer,
)
from vietmusicgraph.graphrag.semantic_intents import retrieve_intents
from vietmusicgraph.graphrag.service import PROFILE_RELATIONS
from vietmusicgraph.knowledge_graph.evidence import edge_evidence
from vietmusicgraph.knowledge_graph.snapshot import verify_run
from vietmusicgraph.preprocessing.normalize import match_key
from vietmusicgraph.workflows.research_inputs import read_jsonl

METHODS = ("M0", "M1", "M2", "M3", "M4", "M5", "M6", "deterministic_graph_qa")
ABLATIONS = (
    "without_multi_hop",
    "without_sna",
    "without_vector_retrieval",
    "without_schema_constraints",
    "without_evidence_validation",
    "without_slm_planning",
    "without_slm_verbalization",
)
FIELDS = (
    "exact_match",
    "precision",
    "recall",
    "f1",
    "intent_correct",
    "entity_resolution_correct",
    "numeric_correct",
    "path_validity",
    "path_relevance",
    "citation_validity",
    "unsupported_answer",
    "abstention_correct",
    "latency_ms",
    "fallback",
    "malformed",
    "abstained",
    "model_called",
    "planning_fallback",
)


def record(
    question,
    intent,
    group,
    targets=(),
    answers=(),
    *,
    hops=0,
    number=None,
    urls=(),
    edges=(),
    scope="graph_derived",
    answerable=None,
    family=None,
    ordered=False,
):
    return {
        "question_id": hashlib.sha256(question.encode("utf8")).hexdigest()[:16],
        "question": question,
        "intent": intent,
        "question_type": family or intent,
        "category": group,
        "target_entities": list(targets),
        "reference_entities": list(answers),
        "reference_number": number,
        "required_hops": hops,
        "reference_source_urls": list(urls),
        "reference_edge_ids": list(edges),
        "reference_scope": scope,
        "split": "test",
        "ordered": ordered,
        "answerable": bool(answers or number is not None) if answerable is None else answerable,
    }


def reference_set(common_path, topic_path, g0, g2, seed):
    rows = []
    for q in common_test_questions(read_jsonl(common_path), seed, 20):
        if any(x not in g0.repository.nodes or x not in g2.repository.nodes for x in q["target_entities"]):
            continue
        if q["intent"] in {"ranking", "community", "core", "pagerank_comparison"}:
            continue
        rows.append(
            {
                **q,
                "category": "common_qa",
                "reference_scope": "graph_derived",
                "ordered": q["intent"] == "ranking",
            }
        )
    for artist in sorted(g2.repository.nodes.values(), key=lambda n: n["id"]):
        if artist["type"] != "Artist":
            continue
        candidates = g2.repository.lookup(artist["name"], limit=10)
        if sum(x["match"] == "exact_or_alias" for x in candidates) != 1:
            continue
        a = artist["id"]
        before = g0.repository.neighbors(a, PROFILE_RELATIONS, limit=100)
        after = g2.repository.neighbors(a, PROFILE_RELATIONS, limit=100)
        one = {g0.repository.opposite(e, a) for e in before}
        two = {g2.repository.opposite(e, a) for e in after}
        if one == two and 2 <= len(two) <= 8:
            rows.append(
                record(
                    f'Mở hồ sơ nghệ sĩ "{artist["name"]}" và liệt kê các thực thể có liên kết trực tiếp.',
                    "artist_profile",
                    "common_qa",
                    [a],
                    sorted(two),
                    hops=1,
                    edges=[e["id"] for e in after],
                    urls=sorted({v["source_url"] for e in after for v in edge_evidence(e)}),
                    family="artist_profile_lookup",
                )
            )
            break

    limits = Counter()
    traversal = nx.Graph()
    for edge in g2.repository.edges.values():
        if edge["relation"] in SPECS["cross_relation_path"][0]:
            traversal.add_edge(edge["source"], edge["target"])
    for row in read_jsonl(topic_path):
        intent = row["intent"]
        if intent != "cross_relation_path" and limits[intent] >= 1:
            continue
        targets, answers = row["reference_subjects"], row["reference_answer"]
        if not all(n in g2.repository.nodes for n in (*targets, *answers)):
            continue
        preds = SPECS[intent][0]
        candidates = [
            (k, e)
            for k, e in g2.repository.edges.items()
            if e["relation"] in preds
            and {e["source"], e["target"]} & set(targets)
            and {e["source"], e["target"]} & set(answers)
        ]
        hops = (
            nx.shortest_path_length(traversal, *targets)
            if intent == "cross_relation_path"
            else 2
            if intent.startswith("shared_")
            else 1
        )
        if intent == "cross_relation_path" and limits[intent, hops] >= 2:
            continue
        limits[intent, hops] += 1
        rows.append(
            record(
                row["question"],
                intent,
                "enrichment_specific_qa",
                targets,
                answers,
                hops=hops if answers else 0,
                edges=[k for k, _ in candidates],
                urls=sorted({b["source_url"] for _, e in candidates for b in edge_evidence(e)}),
            )
        )
        limits[intent] += 1

    artists = g2.analytics["artists"]
    ranked = sorted(artists, key=lambda a: (-float(a["pagerank"]), a["id"]))
    first, second = ranked[:2]

    def name(f):
        return '"' + f["name"] + '"'

    rows.append(
        record(
            "Ba nghệ sĩ đứng đầu theo PageRank là ai?",
            "ranking",
            "sna_specific_qa",
            answers=[r["id"] for r in ranked[:3]],
            ordered=True,
        )
    )
    rows.append(
        record(
            f"So sánh PageRank giữa {name(first)} và {name(second)}, ai cao hơn?",
            "pagerank_comparison",
            "sna_specific_qa",
            [first["id"], second["id"]],
            [first["id"]] if first["pagerank"] > second["pagerank"] else [first["id"], second["id"]],
        )
    )
    core = max(r["core"] for r in artists)
    nucleus = [r["id"] for r in ranked if r["core"] == core]
    rows.append(
        record(
            "Liệt kê tối đa 12 nghệ sĩ trong k-core lớn nhất.",
            "core",
            "sna_specific_qa",
            answers=nucleus[:12],
        )
    )
    members = [r for r in artists if r["community"] == first["community"]]
    rep = sorted(members, key=lambda r: (-float(r["community_pagerank"]), r["id"]))[0]
    rows.append(
        record(
            f"Ai đại diện cho cộng đồng của {name(first)}?",
            "community",
            "sna_specific_qa",
            [first["id"]],
            [rep["id"]],
        )
    )
    bridge = max((r for r in artists if r["bridge_communities"]), key=lambda r: (r["betweenness"], r["id"]))
    rows.append(
        record(
            "Theo betweenness, nghệ sĩ cầu nối giữa các cộng đồng có điểm cao nhất là ai?",
            "bridge_nodes",
            "sna_specific_qa",
            answers=[bridge["id"]],
        )
    )
    for who, partner, title, url in (
        ("tlinh", "Suboi", "Tèn tèn Girls", "75852293"),
        ("Rhyder", "Dương Domic", "Hào quang", "75852333"),
        ("Công Dương", "Nicky", "Catch Me If You Can", "75869102"),
    ):

        def lookup(x):
            return [r["id"] for r in g2.repository.lookup(x, limit=10) if r["match"] == "exact_or_alias"]

        a, b = lookup(who), lookup(partner)
        source = "https://vi.wikipedia.org/w/index.php?oldid=" + url
        if len(a) == len(b) == 1:
            evidence = [
                k
                for k, e in g2.repository.edges.items()
                if e["relation"] == "PERFORMED_WITH"
                and (b[0] == e["source"] or b[0] == e["target"])
                and {e["source"], e["target"]} == {a[0], b[0]}
                and any(x["source_url"] == source for x in edge_evidence(e))
            ]
            if not evidence:
                raise ValueError(f"Missing frozen audited evidence for {who}/{partner}")
            expected = {b[0]}
            if who == "Công Dương":
                expected.update(lookup("Quang Hùng MasterD"))
                expected |= {
                    e["target"] if e["source"] == a[0] else e["source"]
                    for e in g2.repository.edges.values()
                    if e["relation"] == "PERFORMED_WITH"
                    and a[0] in {e["source"], e["target"]}
                    and e.get("rendition_title") == title
                }
                evidence = [
                    k
                    for k, e in g2.repository.edges.items()
                    if {e["source"], e["target"]} & expected
                    and a[0] in {e["source"], e["target"]}
                    and e.get("rendition_title") == title
                ]
            rows.append(
                record(
                    f'Theo tiết mục "{title}", "{who}" biểu diễn cùng những ai được nêu tên?',
                    "performance_partners",
                    "enrichment_specific_qa",
                    a,
                    sorted(expected),
                    hops=1,
                    urls=[source],
                    edges=evidence,
                    scope="source_supported_ai",
                )
            )
    for row in list(rows):
        if (
            row["category"] == "enrichment_specific_qa"
            and row["intent"] in {"performance_partners", "mentors"}
            and row["reference_scope"] == "graph_derived"
        ):
            text = row["question"].rstrip("?")
            paraphrase = f"Mình muốn biết {text[:1].lower()}{text[1:]}, bạn cho biết được không?"
            rows.append(
                {
                    **row,
                    "question": paraphrase,
                    "question_id": hashlib.sha256(paraphrase.encode()).hexdigest()[:16],
                    "question_type": "paraphrase",
                    "paraphrase_of": row["question_id"],
                }
            )
    if len({q["question_id"] for q in rows}) != len(rows):
        raise ValueError("Duplicate benchmark question")
    return rows


def without_answer(base, mode):
    return {
        **base,
        "execution_mode": mode,
        "answer": None,
        "answer_entities": [],
        "abstained": True,
        "numeric_answer": None,
        "facts": [],
        "paths": [],
        "sources": [],
    }


def production(service, model, question, variant):
    started = perf_counter()
    max_hops = 1 if variant == "without_multi_hop" else 4
    isolated = type(service)(
        service.repository,
        service.text_index,
        None if variant == "without_sna" else service.analytics,
        service.analytics_path,
        None if variant == "without_vector_retrieval" else service.dense,
    )
    plan = isolated.plan(question, max_hops=max_hops)
    planning = {"mode": "deterministic"}
    if (
        variant != "without_slm_planning"
        and not plan.candidates
        and (plan.intent == "unknown" or len(plan.selected_entities) < plan.filters["required_entities"])
    ):
        candidates = retrieve_intents(isolated.dense, question)
        plan, planning = model_plan(
            isolated, model, question, max_hops=max_hops, intent_candidates=candidates
        )
    base = isolated.answer(
        question,
        method="deterministic",
        max_hops=max_hops,
        limit=12,
        planned=plan,
        schema_constraints=variant != "without_schema_constraints",
        validate_evidence=variant != "without_evidence_validation",
    )
    if variant == "without_slm_verbalization":
        result = {**base, "execution_mode": "deterministic_no_verbalization"}
    else:
        result = verbalize_verified_answer(model, question, base)
    return {**result, "planning": planning, "latency_ms": (perf_counter() - started) * 1000}


def predict(service, model, row, method, output, prompt):
    q = row["question"]
    if method == "deterministic_graph_qa":
        return {**service.answer(q, method="deterministic", limit=12), "execution_mode": "deterministic"}
    if method == "M6":
        return production_answer(service, model, q, limit=12)
    if method in ABLATIONS:
        return production(service, model, q, method)
    if method in {"M0", "M1"}:
        base = (
            service.answer(q, method="dense", limit=12)
            if method == "M1"
            else {
                **service.answer(q, method="lexical", limit=12),
                "context": {"text_chunks": []},
                "retrieval": {},
                "sources": [],
                "intent": None,
                "plan": None,
                "latency_ms": 0,
            }
        )
        try:
            result = _generated_answer(
                base,
                row,
                service,
                lambda instruction: model.generate(instruction, TEXT_MODEL_SCHEMA)["text"],
                prompt,
                method="M0" if method == "M0" else "M2",
                cache=output / "text_generation" if output is not None else None,
                identity={**model.metadata, "options": model.options},
            )
            return {**result, "execution_mode": "pure_slm" if method == "M0" else "vector_rag"}
        except (requests.RequestException, ValueError) as exc:
            return {**without_answer(base, "generation_error"), "generation_status": type(exc).__name__}
    mode = {"M2": "one_hop", "M3": "multi_hop", "M4": "hybrid", "M5": "hybrid_sna"}[method]
    base = service.answer(q, method=mode, limit=12)
    if base.get("network_metrics") and method == "M5":
        got = verbalize_verified_answer(model, q, base)
        if got["execution_mode"] == "deterministic_fallback":
            got = without_answer(got, "insufficient_evidence")
    else:
        got = grounded_generation(service, model, q, base, fallback=False)
    if got["abstained"]:
        got = {**got, "facts": [], "paths": [], "sources": []}
    return {**got, "latency_ms": base["latency_ms"] + got.get("generation_ms", 0)}


def source_support(row, result, service):
    """Conservatively check that cited evidence belongs to the asserted path, not just its URL."""
    graph = service.repository
    paths = result["paths"]
    answers = set(result["answer_entities"])
    targets = set(row["target_entities"])
    allowed = set(SPECS[row["intent"]][0]) if row["intent"] in SPECS else DIRECTIONS.get(row["intent"])
    covered = set()
    valid_ids = set()
    for path in paths:
        nodes, ids = path["entity_ids"], path["relationship_ids"]
        if not ids or len(nodes) != len(ids) + 1 or any(k not in graph.edges for k in ids):
            continue
        if any(
            {graph.edges[k]["source"], graph.edges[k]["target"]} != {a, b}
            or (allowed is not None and graph.edges[k]["relation"] not in allowed)
            for a, b, k in zip(nodes, nodes[1:], ids, strict=False)
        ):
            continue
        if targets and not targets.intersection(nodes):
            continue
        if row["intent"] == "cross_relation_path" and len({graph.edges[k]["relation"] for k in ids}) < 2:
            continue
        if row["reference_scope"] == "source_supported_ai" and not set(ids).intersection(
            row["reference_edge_ids"]
        ):
            continue
        valid_ids.update(ids)
        covered.update(answers.intersection(nodes))
    proofs = {(e["id"], e["source_url"]): k for k in valid_ids for e in edge_evidence(graph.edges[k])}
    checks = []
    cites = set()
    quote_coverage = set()
    for src in result["sources"]:
        kind = src["type"]
        if kind == "context_only":
            continue
        if kind == "analytics":
            checks.append(
                bool(
                    result.get("network_metrics")
                    and service.analytics_path == src.get("artifact")
                    and row["category"] == "sna_specific_qa"
                )
            )
        elif kind == "text_evidence":
            quote = match_key(src.get("quote", ""))
            url = src.get("url")
            # Only independently source-adjudicated relation rows have a known semantic quote criterion.
            tokens = {n for n in answers if match_key(graph.nodes[n]["name"]) in quote}
            subjects = any(match_key(graph.nodes[n]["name"]) in quote for n in targets if n in graph.nodes)
            ok = bool(
                row["reference_scope"] == "source_supported_ai"
                and url in row["reference_source_urls"]
                and src.get("citation_valid")
                and tokens
                and subjects
                and any(t in quote for t in ("trình diễn", "biểu diễn", "song ca", "thể hiện"))
            )
            checks.append(ok)
            if ok:
                quote_coverage.update(tokens)
        else:
            proof = proofs.get((src.get("evidence_id"), src.get("url")))
            if result.get("cited_fact_ids") is not None and proof not in result["cited_fact_ids"]:
                proof = None
            if (
                result.get("cited_evidence_ids") is not None
                and src.get("evidence_id") not in result["cited_evidence_ids"]
            ):
                continue
            checks.append(proof is not None)
            if proof:
                cites.add(proof)
    if result["abstained"]:
        return None, None
    supported = bool(checks and any(checks))
    if result.get("network_metrics") and row["category"] == "sna_specific_qa":
        supported = supported and answers <= set(row["reference_entities"])
    elif paths:
        supported = supported and valid_ids <= cites and (not answers or answers <= covered)
    else:
        supported = supported and bool(answers) and answers <= quote_coverage
    return (fmean(checks) if checks else None), not supported


def score(service, row, result, method):
    graph_method = method not in {"M0", "M1"}
    value = evaluate_prediction(
        row, result, service.repository, graph_method=graph_method, corpus_source_chunks={}
    )
    c, u = source_support(row, result, service)
    selected = (result.get("plan") or {}).get("selected_entities", [])
    comparison = row["intent"] in {"path", "cross_relation_path"}
    if comparison and row["answerable"]:
        applicable = set(SPECS["cross_relation_path"][0]) if row["intent"] == "cross_relation_path" else None

        def matching(p):
            ids = p["relationship_ids"]
            nodes = p["entity_ids"]
            return (
                len(ids) == row["required_hops"]
                and len(nodes) == len(ids) + 1
                and {nodes[0], nodes[-1]} == set(row["target_entities"])
                and all(
                    k in service.repository.edges
                    and {service.repository.edges[k]["source"], service.repository.edges[k]["target"]}
                    == {a, b}
                    for a, b, k in zip(nodes, nodes[1:], ids, strict=False)
                )
                and (
                    not applicable
                    or (len(set(p.get("relations", []))) >= 2 and set(p.get("relations", [])) <= applicable)
                )
            )

        exact = bool(not result["abstained"] and any(matching(p) for p in result["paths"]))
        value.update({k: float(exact) for k in ("exact_match", "precision", "recall", "f1")})
    if row.get("ordered"):
        value["exact_match"] = float(
            list(row["reference_entities"]) == result["answer_entities"] and not result["abstained"]
        )
    status = result.get("generation_status", "")
    planning_mode = result.get("planning", {}).get("mode", "not_applicable")
    return {
        **value,
        "category": row["category"],
        "reference_scope": row["reference_scope"],
        "method": method,
        "intent_correct": result.get("intent") == row["intent"] if result.get("intent") is not None else None,
        "entity_resolution_correct": set(selected) == set(row["target_entities"])
        if row["target_entities"] and result.get("plan")
        else None,
        "citation_validity": c,
        "unsupported_answer": u,
        "execution_mode": result.get("execution_mode", "unknown"),
        "fallback": result.get("execution_mode") == "deterministic_fallback",
        "malformed": status in {"schema_invalid", "JSONDecodeError", "TypeError", "KeyError"}
        or result.get("generation_failure") in {"invalid_output", "invalid_schema"},
        "model_called": result.get("generation_ms") is not None
        or result.get("planning", {}).get("mode", "").startswith("slm"),
        "generation_status": status,
        "generation_failure": result.get("generation_failure", ""),
        "planning_mode": planning_mode,
        "planning_fallback": planning_mode == "deterministic_fallback",
    }


def summarize(rows, by):
    groups = defaultdict(list)
    for row in rows:
        groups[tuple(row[k] for k in by)].append(row)
    return [
        {
            **dict(zip(by, k, strict=True)),
            **aggregate(group, FIELDS),
            **quantiles(r["latency_ms"] for r in group),
        }
        for k, group in sorted(groups.items())
    ]


def run(args):
    options = yaml.safe_load(args.config.read_text(encoding="utf8"))
    out = args.output
    prompt = Path("prompts/answer_generation/graph_qa.md").read_text(encoding="utf8")
    snapshots = {"G0": args.g0, "G2": args.g2}
    services = {}
    for stage in ("G2", "G0"):
        snapshot = snapshots[stage]
        verify_run(snapshot)
        services[stage], embedding = _setup(
            args.source_root,
            snapshot,
            args.sna / (stage + "_artist_metrics.json"),
            options,
            None if stage == "G2" else services["G2"].dense,
        )
        if stage == "G2":
            dense = embedding
    if not services["G2"].dense:
        raise RuntimeError(f"Vector retrieval unavailable: {dense}")
    model_config = yaml.safe_load(Path("configs/corpus_model.yaml").read_text(encoding="utf8"))
    model_config.update(context_tokens=4096, timeout_seconds=90)
    model = inference_settings(Path.cwd(), model_config["primary_model"], out / "model_cache", model_config)
    if model.metadata["revision"] != model_config["primary_revision"]:
        raise ValueError("Unexpected language-model revision")
    reference = out / "benchmark_questions.jsonl"
    if not reference.is_file():
        jsonl(
            reference, reference_set(args.common, args.topic, services["G0"], services["G2"], options["seed"])
        )
    questions = read_jsonl(reference)
    identity = {
        "question_sha256": sha256(reference),
        "prompt_file_sha256": sha256(Path("prompts/answer_generation/graph_qa.md")),
        "seed": options["seed"],
        "config_sha256": sha256(args.config),
        "snapshots": {
            k: {"id": services[k].repository.snapshot_id, "sha256": sha256(p / "preview.json")}
            for k, p in snapshots.items()
        },
        "analytics_sha256": {k: sha256(args.sna / (k + "_artist_metrics.json")) for k in snapshots},
        "model": model.metadata,
        "generation": model.options,
        "dense": dense,
        "methods": list(METHODS),
        "ablations": list(ABLATIONS),
        "code_sha256": sha256(Path(__file__)),
    }
    manifest = out / "run_manifest.json"
    if manifest.is_file() and read_json(manifest) != identity:
        raise ValueError("Use new output for changed benchmark identity")
    atomic_json(manifest, identity)
    scored = []
    for row in questions:
        for stage, methods in (("G2", (*METHODS, *ABLATIONS)), ("G0", ("M6", "deterministic_graph_qa"))):
            service = services[stage]
            for method in methods:
                path = out / "checkpoints" / stage / method / (row["question_id"] + ".json")
                if path.is_file():
                    result = read_json(path)
                else:
                    result = predict(service, model, row, method, out, prompt)
                    atomic_json(path, result)
                scored.append({**score(service, row, result, method), "stage": stage})
        print(row["question_id"], row["question_type"], flush=True)
    primary = [r for r in scored if r["stage"] == "G2" and r["method"] in METHODS]
    ablations = [r for r in scored if r["stage"] == "G2" and r["method"] in ("M6", *ABLATIONS)]
    shared = [r for r in scored if r["method"] in {"M6", "deterministic_graph_qa"}]
    tables = {
        "method_comparison": summarize(primary, ("method",)),
        "metrics_by_type": summarize(primary, ("method", "reference_scope", "question_type")),
        "metrics_by_hop": summarize(primary, ("method", "required_hops")),
        "ablation_results": summarize(ablations, ("method",)),
        "g0_g2_comparison": summarize(shared, ("method", "stage", "category", "reference_scope")),
        "execution_modes": summarize(
            scored, ("method", "stage", "execution_mode", "generation_status", "planning_mode")
        ),
        "item_metrics": scored,
        "error_analysis": [r for r in scored if not r["exact_match"] or r["unsupported_answer"]],
    }
    paired = []
    for method in (*METHODS, *ABLATIONS):
        if method != "M6":
            paired.append(
                paired_bootstrap(
                    primary + ablations,
                    "M6",
                    method,
                    "f1",
                    seed=options["seed"],
                    draws=options["bootstrap_draws"],
                )
            )
    for method in ("M6", "deterministic_graph_qa"):
        for group in sorted({r["category"] for r in shared}):
            pair = [
                {**r, "method": r["stage"]}
                for r in shared
                if r["method"] == method and r["category"] == group
            ]
            paired.append(
                {
                    **paired_bootstrap(
                        pair, "G2", "G0", "f1", seed=options["seed"], draws=options["bootstrap_draws"]
                    ),
                    "system": method,
                    "category": group,
                }
            )
    tables["paired_bootstrap"] = paired
    for name, rows in tables.items():
        write_table(out / (name + ".csv"), rows)
    atomic_json(
        out / "summary.json",
        {
            "questions": len(questions),
            "categories": dict(Counter(r["category"] for r in questions)),
            "reference_scopes": dict(Counter(r["reference_scope"] for r in questions)),
            "methods": tables["method_comparison"],
            "ablations": tables["ablation_results"],
            "paired": paired,
            "graph_comparison": tables["g0_g2_comparison"],
        },
    )
    fig, axis = plt.subplots(figsize=(9, 4), layout="constrained")
    methods = tables["method_comparison"]
    axis.bar(
        [x["method"].replace("deterministic_graph_qa", "Deterministic") for x in methods],
        [x["f1"] for x in methods],
        color="#39788a",
    )
    axis.set(ylim=(0, 1), ylabel="Mean Answer F1", title="Frozen Vietnamese GraphRAG benchmark")
    for ext in ("png", "svg"):
        fig.savefig(out / f"method_comparison.{ext}", dpi=180)
    plt.close(fig)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("g0", "g2", "sna", "common", "topic", "config", "source-root", "output"):
        p.add_argument("--" + n, type=Path, required=True)
    run(p.parse_args())
