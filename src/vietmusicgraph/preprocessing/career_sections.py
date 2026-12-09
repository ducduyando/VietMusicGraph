"""Index section hierarchy against the exact canonical article offsets."""

from .normalize import accentless_candidate_key
from .text import article_blocks


def section_kind(hierarchy):
    for heading in hierarchy:
        label = accentless_candidate_key(heading)
        if any(
            term in label
            for term in (
                "su nghiep",
                "hoat dong am nhac",
                "hoat dong nghe thuat",
                "hanh trinh am nhac",
                "qua trinh hoat dong",
            )
        ):
            return "career"
        if any(term in label for term in ("danh sach dia", "danh muc dia", "dia nhac", "san pham am nhac")):
            return "discography"
        if any(term in label for term in ("cuoc thi", "chuong trinh truyen hinh")):
            return "competition"
    return "article" if hierarchy else "lead"


def career_sections(html, canonical_text):
    blocks = list(article_blocks(html))
    if "\n\n".join(value for _, value in blocks) != canonical_text:
        raise ValueError("HTML cleaning does not reproduce the frozen text offsets")
    rows, hierarchy = [], {}
    position = 0
    section = None
    for tag, value in blocks:
        if tag in {"h2", "h3", "h4"}:
            level = int(tag[1])
            hierarchy = {n: title for n, title in hierarchy.items() if n < level}
            hierarchy[level] = value
            section = None
        if section is None:
            headings = list(hierarchy.values())
            section = {"start": position, "hierarchy": headings, "kind": section_kind(headings)}
            rows.append(section)
        section["end"] = position + len(value)
        position = section["end"] + 2
    return rows
