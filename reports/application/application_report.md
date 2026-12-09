# VietMusicGraph application acceptance

The application ran locally on 9 December 2026 against verified graph snapshots `phase01-001-g0` and `complete-research-001-g2`, their collaboration analytics, and the canonical Vietnamese text corpus. FastAPI served the production React, TypeScript and Cytoscape build over loopback. Its `/api/v1` contract is available at `/docs` on the local server. See the [application README](../../app/README.md) for startup and browser commands.

## Measurements and checks

| Area | Check performed |
| --- | --- |
| Startup | The TypeScript check and Vite production build completed. The PowerShell launcher started Uvicorn and the health endpoint reported both verified snapshots. |
| Network overview | Compared the G0 and G2 graph counts, displayed the collaboration projection, and checked the PageRank leader against the ranking endpoint and both small-world comparison rows. |
| Artist 360° | Searched for an artist returned by the current PageRank ranking and opened the profile and personal collaboration graph. A missing artist returned HTTP 404 and an unmatched name displayed an empty search state. |
| Graph explorer | Filtered a neighborhood by relationship type, expanded to two hops, selected a destination, and inspected evidence for a relationship on the highlighted two-hop path. |
| Communities | Opened another community and displayed the community graph, core members and bridge artists. |
| Assistant | Checked citations, fact evidence and the reasoning graph in the interface. The local API retrieved a four-edge shared-producer path, used measured analytics for membership, PageRank comparison and k-core, and returned an abstention for an out-of-domain question. |
| Browser and API | Chromium used 1440 × 1000 and 390 × 844 viewports. All five mobile views fit the viewport and the mobile overview retained the graph canvas. The browser recorded zero page errors and a query from another origin received HTTP 403. |

| Policy | G0 semantic edges | G2 semantic edges |
| --- | ---: | ---: |
| Working | 9,694 | 9,775 |
| Strict | 4,813 | 4,894 |

The overview, artist, explorer, community, assistant and mobile screenshots were captured as part of the browser run. The screenshots contain local graph data and are stored in ignored `results/application/` alongside the aggregate `browser_evidence.json`. The synthetic unittest fixtures separately check accent-insensitive alias search, evidence status preservation, traversal limits, and shared-producer selection across distinct songs.

## Scope of verification

The assistant uses deterministic GraphRAG with verified text, graph and network artifacts. The browser checks covered this local retrieval path. A separate API request confirmed lexical and dense retrieval with the cached E5 model. Generative baselines were run separately for the research benchmark. Neo4j, production deployment, Safari and Firefox were outside this verification run.
