"""Run separate NER, detected-endpoint RE, and reference-endpoint RE for held-out passages."""

import argparse
import json
from pathlib import Path

import yaml

from compare_career_ai import digest, read_json, write_json
from evaluate_career_gold import load_rows
from vietmusicgraph.evaluation.extraction_benchmark import inference_settings


def array_schema(key, fields):
    return {
        "type": "object",
        "required": [key],
        "additionalProperties": False,
        "properties": {
            key: {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": fields,
                    "required": list(fields),
                    "additionalProperties": False,
                },
            },
        },
    }


NER_PROMPT = (
    "Tìm đầy đủ các thực thể âm nhạc có tên trong văn bản, gồm mỗi lần xuất hiện. "
    "Sao chép nguyên văn tên trong trường text; không suy đoán. "
    "Mỗi loại phải thuộc danh sách được cung cấp. Phản hồi chỉ là JSON."
)
RE_PROMPT = (
    "Xác định quan hệ trong văn bản giữa các ID thực thể cung cấp. Chỉ dùng loại quan hệ được liệt kê. "
    "Dùng đúng hướng. Phân biệt cùng biểu diễn với sáng tác/sản xuất, quản lý với hãng đĩa, "
    "huấn luyện viên với người cùng thi, viết riêng với sáng tác thông thường. "
    "Chỉ tạo cạnh khi có bằng chứng rõ ràng. Giữ nguyên một trích đoạn ngắn làm bằng chứng. "
    "Trả JSON, dùng mảng rỗng nếu không có cạnh."
)
TOPIC = (
    "WROTE_EXCLUSIVELY_FOR",
    "PERFORMED_WITH",
    "MEMBER_OF",
    "CO_FOUNDED_GROUP_WITH",
    "MANAGED_BY",
    "SIGNED_TO_LABEL",
    "COACHED_BY",
)


def response(model, prompt, schema, task):
    r = model.generate(prompt, schema)
    try:
        output = json.loads(r["text"])
        items = output[task]
        if not isinstance(items, list):
            raise TypeError
        status = "returned"
    except (ValueError, KeyError, TypeError):
        items = []
        status = "malformed"
    return {
        "status": status,
        "finish_reason": r["finish_reason"],
        "items": items,
        "cache_key": r["cache_key"],
    }


def detected_entities(items, text):
    import re

    found = set()
    for item in items:
        surface = item.get("text") if isinstance(item, dict) else None
        if not surface or not isinstance(surface, str) or not item.get("type"):
            continue
        pattern = r"(?<!\w)" + re.escape(surface) + r"(?!\w)"
        for match in re.finditer(pattern, text):
            found.add((match.start(), match.end(), item["type"]))
    return [
        {"id": f"p{i}", "start": s, "end": e, "text": text[s:e], "type": t}
        for i, (s, e, t) in enumerate(sorted(found, key=lambda x: (x[0], x[1], str(x[2]))), 1)
    ]


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--directory", type=Path, default=Path("results/career-heldout-evaluation"))
    args = cli.parse_args()
    out = args.directory
    frozen = read_json(out / "reference_manifest.json")
    if digest(out / "codex_reference.csv") != frozen["reference_sha256"]:
        raise ValueError("Frozen held-out labels changed")
    gold = load_rows(out / "codex_reference.csv")
    schema = yaml.safe_load(Path("configs/graph_schema.yaml").read_text(encoding="utf8"))
    config = yaml.safe_load(Path("configs/corpus_model.yaml").read_text(encoding="utf8"))
    config.update(context_tokens=4096, generation_tokens=1100, timeout_seconds=150)
    model = inference_settings(Path.cwd(), config["primary_model"], out / "cache", config)
    if model.metadata["revision"] != config["primary_revision"]:
        raise ValueError("Unexpected model revision")
    types = schema["entities"]
    ner = array_schema("entities", {"text": {"type": "string"}, "type": {"enum": types}})
    re_schema = array_schema(
        "relations",
        {
            "type": {"enum": list(TOPIC)},
            "source": {"type": "string"},
            "target": {"type": "string"},
            "evidence": {"type": "string"},
        },
    )
    write_json(
        out / "run_manifest.json",
        {
            "reference_sha256": frozen["reference_sha256"],
            "model": model.metadata,
            "options": model.options,
            "ner_prompt": NER_PROMPT,
            "re_prompt": RE_PROMPT,
            "ner_schema": ner,
            "re_schema": re_schema,
        },
    )
    checkpoints = out / "checkpoints"
    checkpoints.mkdir(exist_ok=True)
    for sample, row in gold.items():
        path = checkpoints / (sample + ".json")
        if path.exists():
            continue
        text = row["text"]
        n = response(
            model,
            NER_PROMPT + "\n" + json.dumps({"types": types, "text": text}, ensure_ascii=False),
            ner,
            "entities",
        )
        detected = detected_entities(
            [e for e in n["items"] if isinstance(e, dict) and e.get("type") in types], text
        )
        result = {"ner": n, "detected_entities": detected}
        for stage, entities in (
            ("re", detected),
            ("reference_endpoints_re", json.loads(row["entities_json"])),
        ):
            data = {
                "types": {key: schema["relations"][key] for key in TOPIC},
                "text": text,
                "entities": [
                    {key: e[key] for key in ("id", "text", "type", "start", "end")} for e in entities
                ],
            }
            result[stage] = response(
                model, RE_PROMPT + "\n" + json.dumps(data, ensure_ascii=False), re_schema, "relations"
            )
        temporary = path.with_suffix(".tmp")
        write_json(temporary, result)
        temporary.replace(path)
        print(sample, {k: v["status"] for k, v in result.items() if isinstance(v, dict)}, flush=True)


if __name__ == "__main__":
    main()
