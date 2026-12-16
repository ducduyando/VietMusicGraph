"""Rebuild a private, auditable Atlas snapshot offline from the versioned selection."""

import argparse
from collections import Counter
from html import escape
import json
from pathlib import Path
import subprocess

from vietmusicgraph.core.io import atomic_json, sha256
from vietmusicgraph.knowledge_graph.snapshot import export_run, verify_run
from vietmusicgraph.preprocessing import atlas_quality


def cache():
    directory = Path("data/v2")
    paths = [
        *directory.glob("cache-*"),
        *directory.glob("tracks*"),
        *Path("data/competition-sources").glob("*.json"),
    ]
    metadata = {}
    inputs = {}
    for path in sorted(paths):
        data = json.loads(path.read_bytes())
        for row in data if isinstance(data, list) else data.get("results", []):
            if isinstance(row, dict) and "trackId" in row:
                metadata[str(row["trackId"])] = row
                if str(path) not in inputs:
                    inputs[str(path)] = sha256(path)
    if not metadata:
        raise ValueError("Missing offline metadata")
    return metadata, inputs


def report(parent, graph, audit):
    old = {x["id"]: x for x in parent["nodes"]}
    new = {x["id"]: x for x in graph["nodes"]}

    def table(headers, rows):
        return (
            "<div><table><thead><tr>"
            + "".join(f"<th>{escape(h)}</th>" for h in headers)
            + "</tr></thead><tbody>"
            + "".join("<tr>" + "".join(f"<td>{escape(str(s))}</td>" for s in row) + "</tr>" for row in rows)
            + "</tbody></table></div>"
        )

    removed = Counter(old[i]["type"] for i in audit["excluded"])
    merged = Counter(old[i]["type"] for i in audit["merged"])
    before = Counter(x["type"] for x in old.values())
    after = Counter(x["type"] for x in new.values())
    output = [
        """<!DOCTYPE html><html lang="vi"><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1">
    <title>VietMusicGraph · Kiểm tra chất lượng</title><style>
    body{font:16px/1.55 system-ui;margin:4vw auto;width:92%;max-width:1100px;background:#101521;color:#f4f4ee}h1{font-size:clamp(28px,5vw,54px);line-height:1.1}h2,summary,b{color:#83e5ce}table{width:100%;border-collapse:collapse}div{overflow:auto;max-height:65vh}td,th{text-align:left;padding:9px;border-bottom:1px solid #38455c}th{position:sticky;top:0;background:#253045}summary{cursor:pointer;padding:14px 0;font-weight:bold}p{max-width:80ch}input{padding:10px;width:90%;border-radius:5px}</style><body><b>VIET MUSIC GRAPH</b><h1>Kiểm tra chất lượng dữ liệu</h1>""",
        escape(parent["run_id"] + " → " + graph["run_id"]),
        "<p>Giữ nguyên bản nguồn. Cột tạm loại gồm dữ liệu ngoài phạm vi và các trường hợp thiếu bằng chứng. Đây không phải kết luận về quốc tịch. Các hồ sơ trùng tên chưa rõ danh tính vẫn tách theo nguồn.</p>",
        table(
            ["Loại", "Ban đầu", "Gộp", "Tạm loại", "Còn lại"],
            [(k, before[k], merged[k], removed[k], after[k]) for k in sorted(before)],
        ),
        f"<p>Quan hệ từ {len(parent['edges']):,} còn {len(graph['edges']):,}. Chi tiết ID, căn cứ và nguồn trong discovery_audit.json của bản dữ liệu.</p>",
        "<h2>Nguyên nhân tạm loại</h2>",
        table(["Lý do", "Số nút"], Counter(audit["excluded"].values()).most_common()),
        '<h2>Đối chiếu từng trường hợp</h2><input type="search" placeholder="Lọc tên hoặc ID trong các bảng dưới đây" aria-label="Lọc kết quả">',
    ]
    for heading, headers, rows in [
        (
            "Hồ sơ gộp",
            ["Tên từ nguồn", "Giữ lại", "Căn cứ"],
            [(" / ".join(r["names"]), new[r["canonical"]]["name"], r["reason"]) for r in audit["identities"]],
        ),
        (
            "Tài khoản Apple tách khỏi hồ sơ",
            ["Nghệ sĩ", "Apple ID cũ"],
            [(old[i]["name"], v) for i, v in audit["detached"].items()],
        ),
        (
            "Nghệ sĩ tạm loại",
            ["Nghệ sĩ", "Lý do"],
            [(old[i]["name"], r) for i, r in audit["excluded"].items() if old[i]["type"] == "Artist"],
        ),
        (
            "Đồng danh cần đối chiếu",
            ["Tên gốc", "Hồ sơ giữ riêng"],
            [(old[v[0]]["name"], " / ".join(new[i]["name"] for i in v)) for v in audit["collisions"]],
        ),
        (
            "Bản thu và album gộp",
            ["Tên", "ID cũ", "ID giữ lại", "Lý do"],
            [(old[i]["name"], i, j, r) for i, j, r in audit["duplicates"]],
        ),
        (
            "Nút tạm loại",
            ["Tên", "ID", "Lý do"],
            [(old[i]["name"], i, r) for i, r in audit["excluded"].items()],
        ),
    ]:
        output.append(
            f"<details><summary>{heading} ({len(rows)})</summary>" + table(headers, rows) + "</details>"
        )
    return (
        "".join(output)
        + """<script>document.querySelector('input').oninput=e=>{let q=e.target.value.trim().toLowerCase();for(let d of document.querySelectorAll('details')){let count=0;for(let r of d.querySelectorAll('tbody tr')){r.hidden=!r.textContent.toLowerCase().includes(q);if(!r.hidden)count++}d.open=!!q&&count>0}}</script></body></html>"""
    )


def build(output):
    config = Path("configs/atlas_quality.json")
    policy = json.loads(config.read_bytes())
    path = Path("data/runs") / policy["parent"]
    verify_run(path)
    if output.exists():
        raise FileExistsError(output)
    parent = json.loads((path / "preview.json").read_bytes())
    metadata, inputs = cache()
    graph, audit = atlas_quality.clean(parent, policy, output.name, metadata)
    stage = output.with_suffix(".building")
    stage.mkdir(parents=True)
    atomic_json(stage / "discovery_audit.json", audit)

    export_run(
        stage,
        graph,
        configuration=dict(
            parent_hash=sha256(path / "manifest.json"),
            inputs=inputs,
            policy=sha256(config),
            workflow=sha256(Path(__file__)),
            rules=sha256(Path(atlas_quality.__file__)),
        ),
        sources=[path.name, "vi.wikipedia.org", "itunes.apple.com"],
        code_commit=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
        rights="private_mixed_pending",
        lifecycle="private_preview",
    )
    manifest = verify_run(stage)
    if any(manifest["record_counts"][k] for k in ("isolated_nodes", "duplicate_external_id_occurrences")):
        raise ValueError("Failed graph quality gate")
    report_path = Path("results") / (output.name + "-quality.html")
    with report_path.open("x", encoding="utf-8") as handle:
        handle.write(report(parent, graph, audit))
    stage.rename(output)
    print(manifest["record_counts"]["nodes_by_type"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    build(parser.parse_args().output)
