# Follow-up review of the locked G2 sample

The original sample lock remains unchanged. This AI-assisted follow-up concerns the 127 originally uncertain edges in the 200-edge random cohort. It newly confirms 24 edges, including 21 by reading competition tables at their original revisions, one attributed Wikidata statement and two recording-level producer credits. It leaves 103 uncertain and has no confirmed errors. Not all 103 received individual external adjudication. The retained set includes 88 Apple-tagged PERFORMED records whose current evidence does not establish recording-level performance.

| Edge scope | Correct | Incorrect | Uncertain | Confirmed precision | Wilson 95% CI |
|---|---:|---:|---:|---:|---:|
| Working / all | 97 | 0 | 103 | 48.50% | 41.67–55.39% |
| Strict | 91 | 0 | 11 | 89.22% | 81.71–93.87% |

The coursework criterion above 90% remains unproven. These figures supersede the corresponding random-edge estimates for this follow-up. Entity and supplementary-strata figures from the original report have not been recomputed. The denominator still includes every uncertain item in scope.

The competition checks inspected the title and stage, team headers, member/contestant columns and rowspans. Pháp Kiều's separate member row inherits the Regret song cell. Lou Hoàng occurs in the authors cell for a medley and is absent from the performer cell, so that performance assertion remains uncertain. Dương Domic occurs in the authors cell for Làn ưu tiên while the performer cell identifies MOPIUS. The five unresolved Wikipedia genre claims require recovery of the original infobox field or equivalent evidence from the exact revisions. The [Lamoon statement](https://www.wikidata.org/w/index.php?title=Q137669833&oldid=2531568602) was checked at the entity and property level. Its genre claim has no cited reference.

The [DROWNING credit](https://www.qobuz.com/ch-fr/album/beat-taast-vol2-touliver/cf4pk8fsrfawb) and [Ta (Tổng Cóc) credit](https://www.qobuz.com/gb-en/album/de-men-cuoc-phieu-luu-toi-xom-lay-loi-original-motion-picture-soundtrack-masew/gkx7t23xrjnrc) name producers and match the corresponding Apple release title, track title and duration. The [MusicBrainz listing for Behind The Lake](https://musicbrainz.org/release/6e973ad5-ae9e-4ec5-8e3f-49e5492510f4) confirms track identity but did not establish a producer relationship. [Sony-supplied Short Remix credits](https://www.youtube.com/watch?v=ohiSEY32noU) do not resolve the production role. The original [Lửng Lơ video credit](https://shotby.tv/masew/lung-lo-masew-x-bray) is a lead pending exact Apple edition matching.

## Historical attribution

| Recovered run | Inferred PERFORMED from default artist role | Inferred PRODUCED from default artist role |
|---|---:|---:|
| V1 rebuild 002 | 4,162 | 230 |
| V1.1 recovery 001 | 4,210 | 230 |
| V1.2 reconciliation 002 | 4,210 | 230 |
| V1.3 graph fix 001 | 4,210 | 230 |
| V1.4 001 | 4,388 | 230 |
| V1.4 competition 006 | 4,431 | 230 |
| Official G2 | 4,431 | 230 |

The shared crawler and collection recovery code turn a matched catalog track artist into PRODUCED if the artist's default role is producer and into PERFORMED otherwise. The source supports the catalog association, while the applied rule supplies the role. A recording-specific source can independently confirm either predicate. The historical runs also contain separate Wikipedia performance edges. This is a systematic gap between the assertion and its provenance even when some individual assertions are true.

## Proposed correction

1. Preserve official G2 and its results. Build a new snapshot from the recorded parent manifest under a new run ID once the proposed scope is accepted.
2. Move the 4,661 default-role links to catalog association unless independently corroborated. Keep the original IDs, evidence, candidate status and legacy predicate in provenance. Exclude discovery links from the semantic acceptance counts and common network and reasoning views.
3. Admit explicit credit using the recording or performance version. Prefer authoritative role-specific credits, exact recording identifiers or corroborated release/title/duration alignment. Use the performer column of event tables and model authorship and act-level credits separately.
4. A dry count after removing the 4,661 default-role assertions from the semantic frame leaves 5,422 edges, 16 instantiated relation types and 3,786 incident nodes. This meets the size thresholds on paper without counting isolated nodes or catalog substitutions. The remaining 5,422 claims are not yet certified. The margin above the edge floor is 422, and credit review can shrink it.
5. Freeze the corrected snapshot, then independently lock a fresh random sample and supplementary strata before scoring. Use the same denominator and report Wilson intervals. Re-run frozen SNA and GraphRAG protocols against both versions. Compare populated projections, connectedness, centrality, path and citation coverage, and answer metrics before recommending promotion.

## Neo4j

Import and readback remain blocked. There is no configured Bolt target, no local Bolt listener and no running Docker engine. Separately, the repository's storage gate rejects pending evidence rights. G2 records 8,520 edges with relationship-level rights marked pending. Require an authorized storage decision and a G2-aware import into a dedicated database, retaining snapshot checksums. In a separate Neo4j session, count distinct snapshot nodes, directed relationships and actual relationship types, and compare the per-predicate counts and import digest to the frozen export.
