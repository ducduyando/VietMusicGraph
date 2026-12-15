# Storage and distribution review

Reviewed 16 December 2026. Reading authorized historical data on the local research machine, copying evidence to a managed database, and publishing or distributing a dataset are different uses. The local experiments read frozen data within the authorized workspace. This audit does not extend that access to durable database storage or public redistribution. The repository preserves the recorded permissions and does not promote pending records.

| Source | Evidence records in the official graph | Policy and disposition |
|---|---:|---|
| Apple Music links and iTunes catalog lookup | 3,858 Apple Music evidence URLs. Both Apple Music and iTunes URLs also occur on nodes. | The Search API describes lookup and promotional-use conditions. MusicKit has separate program terms if the registered API was used. The reviewed material did not establish a grant to persist or distribute this catalog evidence and associated IDs as part of the project database. Store only within an authorized scope and under a documented applicable grant. [Search API](https://performance-partners.apple.com/search-api) · [Apple Developer terms](https://developer.apple.com/support/terms/apple-developer-program-license-agreement/) |
| Vietnamese and English Wikipedia | 1,524 | Reuse must follow applicable licensing and attribution. Keep revision links and attribution, check material imported under additional terms, and apply ShareAlike where required for distribution. The database gate also checks endpoint nodes and combined evidence. [Wikimedia terms](https://foundation.wikimedia.org/wiki/Policy:Terms_of_Use) |
| Wikidata | 82 | Structured statements are CC0. Keep provenance. A CC0 statement does not authorize other evidence or endpoints on the same edge. [Wikidata licensing](https://www.wikidata.org/wiki/Wikidata:Licensing) |
| Qobuz | 2 | The release pages are corroborating role evidence. The reviewed terms describe bounded personal and non-commercial rights, with no applicable durable export grant established for this project. Keep pending. [Qobuz terms](https://www.qobuz.com/us-en/legal/terms) |
| Thanh Niên | 2 | The site provides access under its terms. A reusable database or redistribution license for the collected evidence was not established. Keep pending and cite the original article when reporting findings. [Thanh Niên terms](https://thanhnien.vn/user/policy.html) |
| VTV | 2 | VTV provides written-permission and attribution requirements in its copyright notice. The provenance link can be cited. No applicable permission for copying its source material into the database was established. [VTV copyright notice](https://vtv.vn/the-thao/su-dung-hinh-anh-va-video.html) |
| VieON | 1 | The source page is an official episode listing. The reviewed page and publicly available service information did not establish a reusable database license. Keep pending. [VieON source page](https://vieon.vn/playlist-rap-viet-mua-2--eps-mv-lyrics-cam-nhan-seachains.html) |
| Znews | 1 | The publisher claims copyright and the source remains citable. No applicable durable storage or redistribution permission was found. Keep pending. [Znews copyright notice](https://znews.vn/) |
| MusicBrainz | 0 in this snapshot | The project permits core-data use under the applicable license. Supplementary data have separate terms. MusicBrainz lookup or research references do not alter the frozen official evidence records. [MusicBrainz data license](https://musicbrainz.org/doc/About/Data_License) |

## Neo4j and Aura

Recovered receipts show earlier private imports, including 4,688 nodes and 5,383 edges in an early rebuild and 5,667 nodes and 9,694 edges in the final recovered competition run. Other runs recorded DNS failure before authentication. Those receipts establish historical imports only. They do not identify current credentials or verify the current graph.

The audit checked the historical receipts, recovered configuration, current and historical workspaces, and the presence of connection settings in process, user and machine scopes. Only connection templates were found and there was no usable Aura URI and credential set. No live Aura authentication or readback was attempted. Local Bolt also did not respond. Aura requires the active instance URI and instance credentials in private configuration. [Neo4j Aura connection guide](https://neo4j.com/docs/aura/getting-started/connect-instance/)

The repository's existing gate rejected the complete snapshot. One first failing reason was recorded per edge, so counts describe the preflight path rather than mutually independent policy violations.

| Preflight disposition | Semantic edges |
|---|---:|
| Pending evidence or attribution | 3,864 |
| Endpoint missing source provenance | 331 |
| No applicable iTunes storage permission | 197 |
| No applicable Apple Music storage permission | 7 |
| Passes evidence and endpoint preflight | 1,025 |

The 1,025 records are candidates for a separately approved partial import. They do not meet the assignment's full-graph requirement. No subset was created or uploaded.

After rights and connection authorization, use the existing Neo4j configuration and the full manifest-verified folder with the CLI. The importer checks the storage gate before writes. A separate read session counts scoped nodes and relationships and compares actual relationship types and per-type counts. The report remains blocked until the receipt matches the frozen export.
