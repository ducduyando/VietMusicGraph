"""Rank broad Vietnamese intent examples with the optional local E5 encoder."""

from functools import lru_cache

EXAMPLES = {
    "credits": ("Ai đứng tên biểu diễn bản thu này?", "Mình nghe bài đó, giọng hát của ai vậy?"),
    "songwriter": ("Phần nhạc và lời của bài ấy do ai viết?", "Ai là tác giả ca khúc?"),
    "producer": ("Ai phụ trách sản xuất bản ghi?", "Producer của ca khúc là người nào?"),
    "album": ("Đĩa này có các bản thu nào?",),
    "artist_profile": ("Cho mình thông tin về nghệ sĩ này.",),
    "artist_album_songs": ("Những bài nào nằm trong các đĩa của nghệ sĩ?",),
    "shared_products": (
        "Hai ca sĩ cùng xuất hiện trên bản thu nào?",
        "Có tác phẩm nào ghi công cả hai người?",
    ),
    "shared_producers": ("Ai từng làm sản xuất cho cả hai nghệ sĩ, qua hai bản thu riêng?",),
    "shared_competitions": ("Hai người đã dự cùng chương trình thi nào?",),
    "competition": ("Các thí sinh của chương trình ấy là ai?",),
    "path": ("Có thể nối hai nghệ sĩ qua những người hoặc bản nhạc nào?",),
    "count_songs": ("Nghệ sĩ này có mấy bài đã hát trong dữ liệu?",),
    "comparison": ("Trong hai nghệ sĩ ai có nhiều bản trình bày hơn?",),
    "community": ("Trong mạng cộng tác nghệ sĩ này thuộc nhóm nào?",),
    "pagerank_comparison": ("Điểm PageRank hai người chênh nhau ra sao?",),
    "ranking": ("Những ai đứng đầu bảng xếp hạng PageRank?",),
    "core": ("Ai nằm ở lõi chính của mạng cộng tác?",),
}


@lru_cache(maxsize=4)
def _example_vectors(encoder):
    texts = [text for examples in EXAMPLES.values() for text in examples]
    return encoder.encode(texts, prefix="passage: ")


def retrieve_intents(dense, question, limit=4):
    if dense is None:
        return ()
    encoder = dense.embedder
    scores = iter(_example_vectors(encoder) @ encoder.encode([question], prefix="query: ")[0])
    ranked = [(max(next(scores) for _ in examples), intent) for intent, examples in EXAMPLES.items()]
    return tuple(intent for _, intent in sorted(ranked, reverse=True)[:limit])
