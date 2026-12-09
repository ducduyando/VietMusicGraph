"""Write shareable aggregate analysis summaries without labeled graph records."""

from pathlib import Path

from vietmusicgraph.core.io import atomic_json, atomic_text


def _name(path: Path) -> str:
    resolved = path.resolve()
    return resolved.relative_to(Path.cwd()).as_posix() if resolved.is_relative_to(Path.cwd()) else path.name


def _fmt(value, digits: int = 4) -> str:
    if value is None:
        return "không xác định"
    return str(value) if isinstance(value, int) else f"{value:.{digits}f}"


def write_network_report(
    directory: Path, summary: dict, output_dir: Path, config_path: Path, config: dict
) -> None:
    comparison = summary["comparison_snapshot"]
    suffix = "_enriched" if comparison else ""
    source = _name(output_dir)
    lines = [
        "# Phân tích mạng cộng tác nghệ sĩ" + (" sau tích hợp" if comparison else ""),
        "",
        f"Snapshot **`{summary['snapshot_id']}`**. Các bảng, hình SVG và PNG 300 DPI cùng CSV tái tạo",
        f"nằm tại `{source}`. Manifest nghiệm thu mã băm ở `analysis_manifest.json` trong thư mục này.",
        "",
        "## Phép chiếu và độ nhạy theo chính sách",
        "",
        "Giữ toàn bộ nút Artist, kể cả nghệ sĩ cô lập. Mỗi cặp nghệ sĩ được nối qua các bài hát chung",
        "có bằng chứng cho hai khoản credit. Mỗi bài hát khác nhau đóng góp một đơn vị trọng số.",
        "Các vai trò đủ điều kiện gồm PERFORMED, FEATURED_ON, PRODUCED và SONGWRITER_OF.",
        "Strict dùng credit đã xác minh hoặc ứng viên được nguồn hỗ trợ. Working thêm ứng viên suy ra.",
        "Cùng album, thể loại, nhóm hoặc cuộc thi chỉ cung cấp ngữ cảnh.",
        "",
        "| Số đo | Strict | Working |",
        "| --- | ---: | ---: |",
    ]
    labels = {
        "nodes": "Nghệ sĩ",
        "edges": "Cặp cộng tác",
        "unique_shared_songs": "Bài hát chung phân biệt",
        "isolates": "Nghệ sĩ cô lập",
        "components": "Thành phần liên thông",
        "lcc_nodes": "Nghệ sĩ trong thành phần lớn nhất",
        "lcc_ratio": "Tỷ lệ nghệ sĩ trong thành phần lớn nhất",
        "density": "Mật độ",
        "mean_degree": "Bậc trung bình",
        "clustering": "Hệ số gom cụm cục bộ trung bình toàn mạng",
        "transitivity": "Độ bắc cầu toàn mạng",
        "lcc_transitivity": "Độ bắc cầu của thành phần lớn nhất",
        "mean_path_length": "Độ dài đường đi trung bình của thành phần lớn nhất",
        "diameter": "Đường kính của thành phần lớn nhất",
        "global_efficiency": "Hiệu suất toàn mạng",
        "modularity": "Modularity Louvain",
        "community_count": "Cộng đồng gồm cả nhóm đơn",
        "non_singleton_communities": "Cộng đồng có ít nhất hai nghệ sĩ",
        "max_core": "Bậc core tối đa",
    }
    scopes = summary["policies"]
    for key, label in labels.items():
        values = [_fmt(scopes[policy]["statistics"][key]) for policy in ("strict", "working")]
        lines.append(f"| {label} | {values[0]} | {values[1]} |")
    lines.extend(
        [
            "",
            "## Đối chứng mạng nhỏ",
            "",
            "Độ dài là số cạnh trên đường ngắn nhất. Cả độ bắc cầu và độ dài trung bình dùng",
            "thành phần liên thông lớn nhất của từng mạng. Hiệu suất toàn mạng coi cặp không thể đến nhau",
            "đóng góp bằng 0. Hai họ mạng đối chứng có cùng số nghệ sĩ và cạnh toàn đồ thị.",
            "G(n,m) chọn đều tập cạnh và có thể tạo thành phần lớn nhất với độ phủ khác.",
            "Hoán đổi đầu cạnh giữ nguyên bậc từng nút và phân hoạch thành phần.",
            f"Mỗi cấu hình có {config['null_realizations']} lần lặp với seed cố định và",
            f"{config['bootstrap_samples']} lần bootstrap theo cặp thống kê của mẫu đối chứng.",
            "Khoảng 95% phản ánh biến thiên Monte Carlo của đối chứng khi giữ mạng quan sát cố định.",
            "",
            "| Chính sách | Đối chứng | Tỷ lệ LCC đối chứng | C đối chứng | L đối chứng | Sigma | Khoảng 95% |",
            "| --- | --- | ---: | ---: | ---: | ---: | --- |",
        ]
    )
    for policy, row in scopes.items():
        for null in row["null_comparison"]:
            model = "G(n,m)" if null["model"] == "erdos_renyi_gnm" else "Giữ bậc"
            values = [
                _fmt(null["mean_null_lcc_ratio"]),
                _fmt(null["mean_null_transitivity"]),
                _fmt(null["mean_null_path_length"]),
                _fmt(null["sigma"]),
                f"{_fmt(null['sigma_bootstrap_low'])} – {_fmt(null['sigma_bootstrap_high'])}",
            ]
            lines.append("| " + " | ".join([policy, model, *values]) + " |")
    lines.extend(
        [
            "",
            "Sigma cao cho biết mạng có độ bắc cầu cao so với đối chứng sau khi tính tỷ lệ độ dài",
            "đường đi. Một bài hát có nhiều nghệ sĩ tạo một clique trong phép chiếu nên cần tính đến",
            "cơ chế này khi diễn giải. Độ phủ nguồn và credit ứng viên giới hạn suy luận về quần thể.",
            "Bảng `random_graph_metrics.csv` lưu seed, độ phủ LCC và số hoán đổi thành công.",
            "",
            "## Xếp hạng, cộng đồng và hạt nhân",
            "",
            f"PageRank có hệ số tắt dần {config['pagerank_damping']} và dùng số bài hát chung làm trọng số.",
            "Betweenness và closeness dùng khoảng cách không trọng số. Eigenvector dùng thành phần",
            "liên thông lớn nhất và để trống các nghệ sĩ ngoài thành phần đó.",
            "Độ ổn định cộng đồng dùng Adjusted Rand Index theo từng seed, độ phân giải và thuật toán.",
            "K-core áp dụng trên đồ thị không trọng số, cùng PageRank nội bộ và số cộng đồng lân cận.",
            "",
            "| Chính sách | Số lượt thử cộng đồng | ARI Louvain nhóm đang kết nối | ARI Leiden nhóm đang kết nối | Kích thước max-core | Nghệ sĩ nối cộng đồng |",
            "| --- | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for policy, row in scopes.items():
        ari = row["ari_active_primary_resolution"]
        values = [
            row["community_runs"],
            ari.get("louvain"),
            ari.get("leiden"),
            row["max_core_size"],
            row["bridge_artists"],
        ]
        lines.append("| " + " | ".join([policy, *map(_fmt, values)]) + " |")
    for comparison_row in summary["rank_sensitivity"]:
        comparison_label = comparison_row["comparison"]
        lines.extend(
            [
                "",
                f"Đối chiếu `{comparison_label}` xét {comparison_row['common_artists']} nghệ sĩ chung.",
                f"Spearman PageRank **{_fmt(comparison_row['spearman'])}** và {comparison_row['top10_overlap']} nghệ sĩ",
                "chung trong top 10.",
            ]
        )
    for skipped in summary["unavailable_methods"]:
        lines.extend(
            ["", f"Phương pháp {skipped['method']} ({skipped['policy']}) thiếu kết quả. {skipped['reason']}."]
        )
    if comparison:
        lines.extend(
            [
                "",
                f"So sánh trước và sau với `{comparison}` có trong `enrichment_impact.csv`,",
                "`ranking_changes.csv` và hình `figures/enrichment_comparison.svg`.",
            ]
        )
    lines.extend(
        [
            "",
            "## Tái tạo",
            "",
            f"Dùng cấu hình `{_name(config_path)}` và đường dẫn snapshot tương ứng. Dữ liệu theo nghệ sĩ,",
            "cạnh có bằng chứng và hình có nhãn nằm trong kết quả cục bộ.",
            "",
            "Tài liệu phương pháp",
            "",
            "- [Watts và Strogatz, Collective dynamics of ‘small-world’ networks, 1998](https://doi.org/10.1038/30918)",
            "- [Humphries và Gurney, Network ‘Small-World-Ness’, 2008](https://doi.org/10.1371/journal.pone.0002051)",
            "- [Blondel và cộng sự, Fast unfolding of communities in large networks, 2008](https://doi.org/10.1088/1742-5468/2008/10/P10008)",
            "- [Traag, Waltman và van Eck, From Louvain to Leiden, 2019](https://doi.org/10.1038/s41598-019-41695-z)",
            "- [Seidman, Network structure and minimum degree, 1983](https://doi.org/10.1016/0378-8733(83)90028-X)",
            "- [Kassis và cộng sự, Scientific Agent Skills, 2026](https://arxiv.org/abs/2609.00065)",
            "",
        ]
    )
    atomic_text(directory / f"social_network_analysis{suffix}_report.md", "\n".join(lines))
    atomic_json(directory / f"aggregate_metrics{suffix}.json", summary)
