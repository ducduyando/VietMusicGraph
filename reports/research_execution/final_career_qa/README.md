# Frozen GraphRAG evaluation (RQ4/RQ5)

All methods receive the same Vietnamese questions and work against the sealed benchmark manifest. The independent source-supported AI references are reported as a separate stratum. They were checked against frozen Wikipedia revisions and are not human-verified. Graph-derived questions compare to the frozen reference graph or to the matching music-credit SNA artifact. G0 and G2 use the same corpus and pinned vector retrieval index. Enrichment and SNA questions are analyzed separately from common QA.

| ID | Implementation |
| --- | --- |
| M0 | Vanilla Qwen, without access to retrieved text or graph evidence |
| M1 | Dense vector retrieval plus Qwen |
| M2 | One-hop graph retrieval plus Qwen |
| M3 | Multi-hop graph retrieval plus Qwen |
| M4 | Graph and text retrieval plus Qwen |
| M5 | M4 with access to measured network statistics |
| M6 | Production verified graph reasoning with conditional SLM planning and fact-preserving verbalization |
| Deterministic | Verified graph reasoning without SLM |

M0 and M1 retain no deterministic answers. M2–M5 abstain when grounded generation fails. M6 reports planning and presentation fallbacks separately. Paired percentile intervals use 1,000 draws over matching question IDs. The test is purposive and the intervals are conditional on this set. Numerical accuracy covers explicit numeric references. A missing denominator is exported as blank. Unsupported answer is estimated conservatively: a graph citation must bind to a verified path using its evidence ID and source; text quotes need independent claim support in the source-supported stratum. Text retrieval elsewhere may return a relevant quote without receiving credit under this stricter policy. Runtime includes reasoning and recorded model generation time. Cache hits retain the generation latency recorded when that response was first generated.

Ablations remove one existing production control at a time. Removing vector retrieval affects the conditional planning route. The graph schema switch affects intents that use the repository's configurable relation constraints. Removing verbalization preserves factual fields, so entity-level answer F1 can remain unchanged even if latency falls. A bridge-node question measures current coverage; its reference comes from SNA, and the runtime may abstain.

```powershell
$env:PYTHONPATH = (Resolve-Path src).Path
python scripts/final_career_qa.py --g0 E:/VietMusicGraph/data/snapshots/G0 --g2 results/career-relations-full-inference/snapshots/G2 --sna results/final-career-sna --common E:/VietMusicGraph/results/graphrag/benchmark_questions.jsonl --topic results/career-relations-full-inference/qa/item_scores.jsonl --config configs/graphrag.yaml --source-root E:/VietMusicGraph --output results/final-career-qa
```
