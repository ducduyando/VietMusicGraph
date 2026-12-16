# Annotation guidelines for the extraction benchmark

These rules apply to the validation and test windows locked by
`scripts/build_extraction_benchmark.py`. They follow the conventions of the existing
100-passage development reference so that results remain comparable. Labels are written
before any system output on validation or test is inspected.

## Entities

Annotate every mention, including repeated mentions, with one of the seven schema types.

| Type | Include | Exclude |
|---|---|---|
| Artist | Named people working in music or entertainment: singers, rappers, composers, producers, DJs, coaches, judges, hosts, actors and directors, including foreign artists and real names | Athletes, politicians, private family members, fictional roles, pronouns |
| Song | Titles of songs, singles, music videos and stage numbers, without quotation marks | Programme titles |
| Album | Albums, EPs, mixtapes and minishow/concert album titles named as albums | Tours |
| Collective | Bands, groups and duos | Competition teams |
| Competition | Music contests and music television or reality programmes | Award ceremonies, non-music variety shows |
| Genre | Music genres and styles | Instruments |
| Organization | Companies, labels, broadcasters, platforms, schools, troupes, venues and foundations | Places, dates |

The span is the shortest exact surface naming the entity. A shorter name nested inside a longer
annotated name is not annotated separately.

## Entity linking and identity

The gold link is the unique catalogue node of the same type matched by exact normalized name or
alias. A mention without a unique match is `UNRESOLVED` and is excluded from EL scoring. Short and
full forms of one entity in a window share one identity cluster, and the cluster's link applies to
all members.

## Relations

Only the four focus relations are annotated. A relation needs explicit textual support in the
window. Coreference through pronouns or short forms is allowed when the antecedent is unambiguous
within the window.

| Relation | Direction | Positive evidence | Not this relation |
|---|---|---|---|
| WROTE_EXCLUSIVELY_FOR | writer → singer | "viết riêng", "sáng tác riêng", "dành riêng cho" a named singer | Writing or singing a song without exclusivity |
| PERFORMED_WITH | symmetric | Duets, joint stage performances, singing or performing the same number together, including explicit joint vocals on one song ("hòa giọng", "góp giọng … cùng") | Collaborations or features described only as "kết hợp", "hợp tác", "ft" or a joint release; appearing in the same programme; sharing an award |
| MANAGED_BY | artist → organization | Exclusive artist of, signing with, joining, leaving or being managed by a management or entertainment company | Record-label signing, production companies, broadcasters |
| COACHED_BY | contestant or student → coach or teacher | Joining a coach's team, being coached, mentored or taught by a named person | Coaches or judges appearing in the same programme without a team link |

Endpoint mentions for the mention-level metric are the first mention of each identity cluster.
