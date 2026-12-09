"""Select reproducible local examples from measured graph and QA results."""

from argparse import ArgumentParser
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=ROOT / "results")
    results = parser.parse_args().results
    qa = results / "graphrag"
    prompts = load_jsonl(qa / "benchmark_questions.jsonl")
    predictions = load_jsonl(qa / "model_predictions.jsonl")
    verified = {}
    for row in predictions:
        if row.get("variant") == "M7":
            key = row.get("question_id") or row.get("id")
            value = row.get("prediction", row)
            verified[key] = value
    chosen = {}
    for name, condition in (
        ("multihop", lambda q: q["required_hops"] >= 2 and q["answerable"]),
        ("analytics", lambda q: q.get("uses_analytics") and q["answerable"]),
        ("abstention", lambda q: not q["answerable"]),
    ):
        for q in prompts:
            pred = verified.get(q.get("question_id") or q.get("id"))
            if (
                q["split"] == "test"
                and pred
                and condition(q)
                and pred.get("abstained") == (name == "abstention")
            ):
                chosen[name] = {"question": q["question"], "measured": pred}
                break
    ranking = results / "network_analysis/g0/pagerank.csv"
    with ranking.open(encoding="utf-8", newline="") as stream:
        rows = [row for row in csv.DictReader(stream) if row.get("policy") == "working"]
    if rows:
        chosen["artist_profile"] = max(rows, key=lambda row: float(row.get("pagerank") or 0))
    output = results / "application/demo_examples.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(chosen, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print("Demo examples:", ", ".join(chosen))


if __name__ == "__main__":
    main()
