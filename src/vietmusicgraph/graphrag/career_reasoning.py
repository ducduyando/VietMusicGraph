"""Query bounded topic-specific paths with explicit direction and event status."""

from vietmusicgraph.preprocessing.normalize import accentless_candidate_key

# Relation, endpoint orientation, number of named artists.
SPECS = {
    "exclusive_songwriters": ({"WROTE_EXCLUSIVELY_FOR"}, "in", 1),
    "exclusive_songwriting_targets": ({"WROTE_EXCLUSIVELY_FOR"}, "out", 1),
    "performance_partners": ({"PERFORMED_WITH"}, "either", 1),
    "duet_partners": ({"PERFORMED_WITH"}, "either", 1),
    "group_membership": ({"MEMBER_OF"}, "out", 1),
    "group_cofounders": ({"CO_FOUNDED_GROUP_WITH"}, "either", 1),
    "artist_management_history": ({"MANAGED_BY"}, "out", 1),
    "current_management": ({"MANAGED_BY"}, "out", 1),
    "former_management": ({"MANAGED_BY"}, "out", 1),
    "terminated_management": ({"MANAGED_BY"}, "out", 1),
    "expired_management": ({"MANAGED_BY"}, "out", 1),
    "record_labels": ({"SIGNED_TO_LABEL"}, "out", 1),
    "mentors": ({"COACHED_BY"}, "out", 1),
    "students": ({"COACHED_BY"}, "in", 1),
    "shared_management": ({"MANAGED_BY"}, "out", 2),
    "shared_record_label": ({"SIGNED_TO_LABEL"}, "out", 2),
    "shared_coach": ({"COACHED_BY"}, "out", 2),
    "cross_relation_path": (
        {
            "WROTE_EXCLUSIVELY_FOR",
            "PERFORMED_WITH",
            "MEMBER_OF",
            "MANAGED_BY",
            "SIGNED_TO_LABEL",
            "COACHED_BY",
            "CO_FOUNDED_GROUP_WITH",
        },
        "either",
        2,
    ),
}
PHRASES = (
    ("cross_relation_path", ("duong di da quan he", "noi hai nghe si qua cac quan he")),
    ("shared_management", ("cung cong ty quan ly", "chung cong ty quan ly")),
    ("shared_record_label", ("cung hang dia", "chung hang dia")),
    ("shared_coach", ("cung huan luyen vien", "chung huan luyen vien")),
    ("terminated_management", ("cham dut hop dong", "thanh ly hop dong")),
    ("expired_management", ("hop dong het han", "het han hop dong", "het hop dong")),
    ("former_management", ("cong ty quan ly cu", "tung roi cong ty")),
    ("current_management", ("cong ty nao dang quan ly", "hien do cong ty nao quan ly")),
    ("artist_management_history", ("cong ty quan ly nao", "lich su quan ly", "tung thuoc cong ty quan ly")),
    ("record_labels", ("hang dia nao", "hang thu am nao")),
    ("group_cofounders", ("cung thanh lap nhom", "dong sang lap nhom")),
    ("group_membership", ("tung thuoc nhom nhac", "thanh vien nhom nhac nao", "thuoc nhom nhac nao")),
    ("duet_partners", ("song ca voi ai", "hat doi voi ai")),
    ("performance_partners", ("bieu dien cung ai", "doi tac bieu dien")),
    ("students", ("ai tung duoc", "ai la hoc tro cua", "nhung hoc tro nao")),
    ("mentors", ("hoc tro cua ai", "hoc tro cua huan luyen vien nao", "duoc ai huan luyen")),
)


def topic_intent(question):
    key = accentless_candidate_key(question)
    exclusive = any(
        part in key for part in ("viet rieng cho", "sang tac rieng cho", "sang tac doc quyen cho")
    )
    if exclusive:
        return (
            "exclusive_songwriters"
            if any(
                start in key
                for start in (
                    "ai tung",
                    "ai da",
                    "ai viet rieng",
                    "ai sang tac rieng",
                    "nhac si nao",
                    "nhung nhac si nao",
                    "duoc ai",
                )
            )
            else "exclusive_songwriting_targets"
        )
    for intent, phrases in PHRASES:
        if any(phrase in key for phrase in phrases):
            if intent != "students" or "hoc tro" in key or "huan luyen" in key:
                return intent
    return None


def topic_paths(repository, plan, limit):
    intent = plan.intent
    predicates, direction, targets = SPECS[intent]
    one, *other = plan.selected_entities
    if intent == "cross_relation_path":
        path = repository.shortest_path(one, other[0], predicates, max_hops=plan.max_hops)
        return [(other[0], *path)] if path else []

    def permitted(node):
        result = {}
        for edge in repository.neighbors(node, predicates, limit=20_000):
            if direction == "out" and edge["source"] != node or direction == "in" and edge["target"] != node:
                continue
            if intent == "duet_partners" and edge.get("performance_kind") != "duet":
                continue
            if intent == "current_management" and edge.get("contract_status") != "active":
                continue
            if intent == "terminated_management" and edge.get("event_type") != "termination":
                continue
            if intent == "expired_management" and edge.get("event_type") != "expiration":
                continue
            if intent == "former_management" and edge.get("contract_status") not in {
                "terminated",
                "historical",
            }:
                continue
            item = repository.opposite(edge, node)
            scope = edge.get("competition_id") or edge.get("stage_scope")
            key = (item, scope) if intent == "shared_coach" else (item, None)
            result.setdefault(key, []).append(edge["id"])
        return result

    first = permitted(one)
    if targets == 1:
        return [(node, (one, node), (edge,)) for (node, _), edges in first.items() for edge in edges][:limit]
    second = permitted(other[0])
    return [
        (key[0], (one, key[0], other[0]), (first[key][0], second[key][0]))
        for key in sorted(first.keys() & second.keys(), key=str)
        if intent != "shared_coach" or key[1]
    ][:limit]
