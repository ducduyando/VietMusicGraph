"""Generate a portable Vietnamese report from verified local results."""

from argparse import ArgumentParser
import re
from pathlib import Path
from collections import Counter, defaultdict
from urllib.parse import quote
from html import escape
import json
import csv
from vietmusicgraph.knowledge_graph.snapshot import verify_run
from vietmusicgraph.core.io import sha256

parser = ArgumentParser(description=__doc__)
parser.add_argument(
    "--github", action="store_true", help="write the report with an attributed Wikipedia directory"
)
parser.add_argument("--run-id", default="vmg-v2-002")
args = parser.parse_args()

root = Path("data/runs") / args.run_id
results = Path("results") / f"{args.run_id}-network"
manifest = verify_run(root)


def read(f):
    return json.loads(f.read_bytes())


def fmt(i):
    return f"{i:,}".replace(",", ".")


base = read(root.parent / "local-v1.4/metrics.json")
stats = manifest["record_counts"]
audit = read(root / "discovery_audit.json")
a = read(root / "preview.json")
receipt = read(root / "import_receipt.json")
assert (
    receipt["snapshot_hash"]
    == sha256(root / "preview.json")
    == read(results / "analysis_manifest.json")["inputs"]["snapshot_sha256"]
)
summary = read(results / "analysis_summary.json")["policies"]["working"]["statistics"]
old = read(Path("results/local-v1.4-network/analysis_summary.json"))["policies"]["working"]["statistics"]
nodes = {n["id"]: n for n in a["nodes"]}
artists = [n for n in nodes.values() if n["type"] == "Artist"]
degree = defaultdict(Counter)
for e in a["edges"]:
    if e["source"] in nodes and nodes[e["source"]]["type"] == "Artist":
        degree[e["source"]][nodes[e["target"]]["type"]] += 1
origin = "http://127.0.0.1:8001/"


def link(n, view="artist"):
    return origin + "#" + view + "/" + quote(n["id"], safe="")


def tag(url, label):
    return f'<a href="{escape(url)}" target="_blank" rel="noopener noreferrer">{escape(label)}</a>'


def source(n):
    links = []
    if n.get("wiki_revision"):
        links.append(tag(n["wiki_revision"], "Wikipedia"))
    if not args.github and n.get("itunes_artist_id"):
        links.append(tag("https://music.apple.com/vn/artist/" + str(n["itunes_artist_id"]), "Apple Music"))
    return " · ".join(links) or "V1.4"


def table(head, rows):
    return (
        '<div class="scroll"><table><thead><tr>'
        + "".join("<th>" + c + "</th>" for c in head)
        + "</tr></thead><tbody>"
        + "".join("<tr>" + "".join("<td>" + str(c) + "</td>" for c in row) + "</tr>" for row in rows)
        + "</tbody></table></div>"
    )


pairs = [
    (label, base["nodes_by_type"][k], stats["nodes_by_type"][k])
    for k, label in [
        ("Artist", "Nghệ sĩ"),
        ("Song", "Bản ghi bài hát"),
        ("Album", "Album, EP và sân khấu"),
        ("Genre", "Thể loại"),
        ("Collective", "Nhóm và đội"),
        ("Competition", "Chương trình"),
    ]
] + [("Tổng nút", base["nodes"], stats["nodes"]), ("Quan hệ", base["relationships"], stats["relationships"])]
bars = table(
    ["Dữ liệu", "V1.4", "V2", "Thay đổi", "Tỷ lệ V1.4 trong V2"],
    [
        (
            label,
            fmt(x),
            fmt(y),
            "+" + fmt(y - x) if x != y else "—",
            f'<div class="bar"><i style="width:{100 * x / y:.1f}%"></i></div>',
        )
        for label, x, y in pairs
    ],
)
priority = [
    "Rocky CDE",
    "Yello $osa",
    "Yanbi",
    "WanBi Tuấn Anh",
    "Bùi Anh Tuấn",
    "Duy Mạnh",
    "Lệ Quyên (ca sĩ, sinh 1981)",
    "Lệ Quyên (ca sĩ, sinh 1959)",
    "Tuấn Hưng",
]
featured = [next(n for n in artists if n["name"] == name) for name in priority]


def line(n):
    d = degree[n["id"]]
    return [
        tag(link(n), n["name"]),
        fmt(d["Song"]),
        fmt(d["Album"]),
        fmt(d["Genre"]),
        source(n),
        tag(link(n, "graph"), "Xem đồ thị"),
    ]


heads = ["Nghệ sĩ", "Credit bài hát", "Phát hành", "Thể loại", "Đối chiếu", "Atlas"]
people = table(heads, [line(n) for n in featured])
ordered_artists = sorted(artists, key=lambda n: n["name"].lower())
if args.github:
    allrows = table(
        ["Nghệ sĩ", "Nguồn"],
        [(escape(n["name"]), source(n)) for n in ordered_artists if n.get("wiki_revision")],
    )
    directory_note = (
        f"Danh bạ gồm {len([n for n in ordered_artists if n.get('wiki_revision')])} hồ sơ có nguồn Wikipedia."
    )
    delivery_note = "Số liệu đo trên bản xem trước V2 tại máy. GitHub kèm dữ liệu Wikipedia và các ví dụ có nguồn đối chiếu."
else:
    allrows = table(heads, [line(n) for n in ordered_artists])
    directory_note = "Danh bạ dùng được ngoại tuyến."
    delivery_note = (
        "Liên kết Atlas cần máy chủ cục bộ ở cổng 8001. Số liệu trong báo cáo dùng được ngoại tuyến."
    )
rankings = [r for r in csv.DictReader((results / "centrality.csv").open()) if r["policy"] == "working"]
top = table(
    ["Nghệ sĩ", "Cộng tác viên", "PageRank", "Trung gian"],
    [
        (
            tag(link(nodes[r["id"]]), r["name"]),
            r["degree"],
            f"{float(r['pagerank']):.5f}",
            f"{float(r['betweenness']):.5f}",
        )
        for r in sorted(rankings, key=lambda r: -float(r["pagerank"]))[:8]
    ],
)
review = Counter(i[1] for i in audit["review"])
queue = table(["Lý do cần xem lại", "Số mục"], [(escape(k), v) for k, v in review.most_common()])
tracks = [("6774106818", "Venum Mode"), ("6774106579", "Laodi0fank"), ("1444523864", "Giấc Mơ")]
connections = []
for tid, name in tracks:
    item = nodes["itunes:song:" + tid]
    performers = [
        nodes[e["source"]]
        for e in a["edges"]
        if e["target"] == item["id"] and e["relation"] in {"PERFORMED", "FEATURED_ON"}
    ]
    connections.append(
        [
            tag(link(item, "graph"), name),
            " · ".join(tag(link(n), n["name"]) for n in performers),
            tag(item["source_urls"][0], "Bản ghi"),
        ]
    )
proof = table(["Bài hát", "Nghệ sĩ đã nối", "Nguồn"], connections)
missing = len(audit["old_unmatched"])
nsongs = sum(bool(degree[n["id"]]["Song"]) for n in artists)
nwiki = sum(bool(n.get("wiki_revision")) for n in artists)
nprofiles = len(artists)
new = nprofiles - 342
diff = summary["edges"] - old["edges"]
data = locals().copy()
for group in (audit, summary, receipt, stats, stats["relationships_by_status"]):
    for k, v in group.items():
        if isinstance(v, int):
            data[k] = fmt(v)
data.update(
    run_id=escape(manifest["id"]),
    remote_nodes=fmt(receipt["nodes"]),
    remote_edges=fmt(receipt["edges"]),
    profile_count=fmt(nprofiles),
    total=fmt(stats["nodes"]),
    n_edges=fmt(stats["relationships"]),
    old_pairs=fmt(old["edges"]),
    pairs_now=fmt(summary["edges"]),
    old_isolates=fmt(old["isolates"]),
    queue_count=len(audit["review"]),
    stamp=manifest["created_at"][:10],
    hash_short=receipt["dataset_hash"][:16],
    genre_only=sum(set(degree[n["id"]]) == {"Genre"} for n in artists),
)
template = Path("scripts/atlas_report.html").read_text()


def sub(m):
    return str(data[m[1]])


rendered = re.sub(r"@@(\w+)@@", sub, template)
if args.github:
    rendered = re.sub(
        r'<a href="http://127\.0\.0\.1:8001/[^"]*"[^>]*>([^<]+)</a>', r"<span>\1</span>", rendered
    )
    output = Path("docs/VietMusicGraph-V2.html")
else:
    output = Path("results/VietMusicGraph-V2.html")
output.write_text(rendered, encoding="utf-8")
