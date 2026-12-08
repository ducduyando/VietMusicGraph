"""Research figures keyed to measured tables, with reproducible SVG/PNG export."""

from vietmusicgraph.core.io import atomic_text
from vietmusicgraph.core.tables import write_table


def _bar(dest, stem, data, xlabel, title, *, accent=False, numeric=False):
    if not data or not any(data.values()):
        return []
    import matplotlib

    matplotlib.use("Agg")
    from matplotlib import pyplot as plt

    dest.mkdir(parents=True, exist_ok=True)
    pairs = (
        sorted(data.items(), key=lambda item: int(item[0]))
        if numeric
        else sorted(data.items(), key=lambda item: item[1])
    )
    labels, values = zip(*pairs, strict=True)
    write_table(dest / f"{stem}.csv", [{"category": label, "count": value} for label, value in pairs])
    with plt.rc_context(
        {
            "font.size": 10,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "svg.fonttype": "path",
            "svg.hashsalt": "vietmusicgraph-phase01",
            "savefig.facecolor": "white",
        }
    ):
        if numeric:
            fig, ax = plt.subplots(figsize=(7.2, 3.7), layout="constrained")
            ax.bar(range(len(values)), values, color="#167D8D", width=0.82)
            indices = sorted({0, len(values) - 1, *range(0, len(values), max(1, len(values) // 8))})
            ax.set_xticks(indices, [labels[i] for i in indices], rotation=30, ha="right")
            ax.set(xlabel=xlabel, ylabel="Số bản ghi", ylim=(0, None), title=title)
        else:
            fig, ax = plt.subplots(figsize=(7.4, max(3, 1.5 + len(values) * 0.34)), layout="constrained")
            bars = ax.barh(labels, values, color="#137485" if not accent else "#B65724")
            ax.bar_label(bars, padding=3)
            ax.set(xlabel=xlabel, xlim=(0, max(values) * 1.17), title=title)
        ax.grid(axis="y" if numeric else "x", color="#D4E1E6", linewidth=0.6)
        ax.set_axisbelow(True)
        fig.savefig(dest / f"{stem}.png", dpi=300)
        from io import StringIO

        vector = StringIO()
        fig.savefig(vector, format="svg", metadata={"Date": None})
        atomic_text(
            dest / f"{stem}.svg", "\n".join(line.rstrip() for line in vector.getvalue().splitlines()) + "\n"
        )
        plt.close(fig)
    return [f"{stem}.{suffix}" for suffix in ("svg", "png", "csv")]


def graph_figures(dest, stats):
    out = []
    for key, title in (
        ("nodes_by_type", "Loại thực thể"),
        ("relationships_by_type", "Loại quan hệ"),
        ("relationships_by_status", "Trạng thái quan hệ"),
        ("relationships_by_source", "Nguồn quan hệ"),
    ):
        out += _bar(dest, key, stats[key], "Số bản ghi", title)
    for key, label in (
        ("degree_distribution", "Bậc nút"),
        ("component_size_distribution", "Kích thước thành phần"),
    ):
        out += _bar(dest, key, stats["connectivity"][key], label, f"Phân bố {label.lower()}", numeric=True)
    out += _bar(
        dest,
        "strict_working",
        {name: row["connections"] for name, row in stats["artist_network_readiness"].items()},
        "Cặp nghệ sĩ",
        "Độ phủ mạng cộng tác theo chính sách",
        accent=True,
    )
    return out


def corpus_figures(dest, stats, coverage):
    out = []
    for key, title in (
        ("documents_by_source", "Tài liệu theo nguồn"),
        ("documents_by_source_type", "Tài liệu theo loại nguồn"),
        ("document_word_bins_250", "Độ dài tài liệu"),
        ("chunk_char_bins_100", "Độ dài đoạn"),
        ("collection_statuses", "Trạng thái thu thập"),
        ("keyword_counts", "Tín hiệu về quan hệ âm nhạc"),
        ("preprocessing_exclusions", "Các trường hợp bị loại khi tiền xử lý"),
    ):
        out += _bar(
            dest,
            key,
            stats[key],
            "Kích thước nhóm" if "bins" in key else "Số bản ghi",
            title,
            numeric="bins" in key,
        )
    out += _bar(
        dest,
        "artist_coverage",
        {
            "Có tài liệu theo chủ đề": stats["artist_topic_coverage"],
            "Tổng số seed nghệ sĩ": stats["artist_seed_registry"],
        },
        "Số nghệ sĩ",
        "Độ phủ seed nghệ sĩ",
    )
    out += _bar(
        dest,
        "processing_funnel",
        {
            "URL phát hiện": stats["discovered_urls"],
            "Tài liệu thu thập": stats["documents_collected"],
            "Tài liệu giữ lại": stats["documents_retained"],
        },
        "Số bản ghi",
        "Các bước lọc corpus",
        accent=True,
    )
    out += _bar(
        dest,
        "duplicate_detection",
        {
            "URL/revision trùng": stats["collection_statuses"].get("duplicate_revision_url", 0),
            "Văn bản trùng chính xác": stats["preprocessing_exclusions"].get("exact_duplicate", 0),
            "Văn bản gần trùng": stats["preprocessing_exclusions"].get("near_duplicate", 0),
        },
        "Số bản ghi bị loại",
        "Kiểm tra trùng lặp",
    )
    gaps = [row for row in coverage if not int(row["topic_documents"]) and row["entity_type"] == "Artist"]
    out += _bar(
        dest,
        "underrepresented_entities",
        {
            "Thiếu tài liệu theo chủ đề": len(gaps),
            "Có bài nhắc tên qua truy vấn bổ sung": sum(bool(int(row["targeted_mentions"])) for row in gaps),
        },
        "Số seed nghệ sĩ",
        "Khoảng trống tài liệu theo nghệ sĩ",
        accent=True,
    )
    write_table(
        dest / "underrepresented_seed_details.csv",
        gaps,
        fields=tuple(coverage[0]) if coverage else ("entity_id",),
    )
    return out + ["underrepresented_seed_details.csv"]
