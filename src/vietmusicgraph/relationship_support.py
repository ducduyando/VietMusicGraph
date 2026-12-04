"""Capability matrix describes parser rules, not claims about live source coverage."""
from .models import SCHEMA

RULES = {
    "PERFORMED": ("partially_supported", "Wikipedia recording credits", "explicit performer + verified Artist/recording; iTunes artistName alone is insufficient"),
    "FEATURED_ON": ("partially_supported", "Wikipedia recording credits", "explicit featured role; never title feat. text or multiple artists alone"),
    "PRODUCED": ("partially_supported", "Wikipedia recording credits", "explicit recording producer; not mixer/album-level credit"),
    "SONGWRITER_OF": ("partially_supported", "Wikipedia recording-specific credits", "composer/lyricist explicitly matched to this version; work-only remains staging"),
    "CONTAINS": ("supported", "iTunes collection lookup", "wrapperType=track,kind=song,collectionId matches queried collection; trackId exists; rights gate"),
    "RELEASED": ("partially_supported", "iTunes collection metadata / Wikipedia", "collection artistId maps to reviewed Artist; never infer from album title"),
    "AFFILIATED_WITH": ("supported", "Wikidata P463/P264 / Wikipedia", "referenced statement and reviewed Collective; not associated acts/co-credit"),
    "CONTESTANT_IN": ("partially_supported", "Wikipedia season table", "explicit contestant role and verified season; participant property alone insufficient"),
    "COACH_IN": ("partially_supported", "Wikipedia season table", "explicit coach column and verified season"),
    "JUDGE_IN": ("partially_supported", "Wikipedia season table", "explicit judge column and verified season"),
    "COACHED_BY": ("partially_supported", "Wikipedia team assignment", "one contestant and one coach in same explicit team row; Competition context required"),
    "PERFORMED_AT": ("partially_supported", "Wikipedia verified event edition", "explicit completed performance; a future lineup/attendance alone is insufficient"),
}


def support_matrix(graph):
    rows = []
    for relation, (source_type, target_type) in SCHEMA.items():
        status, source, rule = RULES[relation]
        rows.append({"relation": relation, "source_type": source_type, "target_type": target_type,
                     "support": status, "possible_source": source, "required_field_or_evidence": rule,
                     "itunes_role_support": status if relation in {"CONTAINS", "RELEASED"} else "unsupported",
                     "accepted_live_edges": sum(e.relation == relation for e in graph.edges.values())})
    return rows
