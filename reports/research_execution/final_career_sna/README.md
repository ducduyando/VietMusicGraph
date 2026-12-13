# Final career network evaluation (RQ3)

The manifest records frozen snapshot and configuration checksums, dependency versions, seeds and result checksums. Each null ensemble uses 100 G(n,m) Erdős–Rényi or component-preserving degree-swap graphs and 1,000 paired null draws. C is LCC transitivity and L is mean shortest-path length on the LCC. C and L are fixed observed statistics, while the reported intervals describe the null-model estimates and derived ratios. Undefined sigma is kept blank. Check null LCC coverage, swap counts and interval support before interpreting sigma.

The direct Artist–Artist projection excludes Artist–Organization and Artist–Collective links. The combined artist network adds the music-credit projection to the direct artist layers. Management and membership are separate bipartite views. Topology, centrality and communities use undirected views for cross-projection comparability. Directed source relations are identified in the topology table. Weight is shared-credit count for music products and one per observed direct relation layer. Distances use unweighted paths. The fractional credit sensitivity gives each artist unit incident weight per credited product; the pairs-only sensitivity removes contributions of products with more than two credited artists.

Betweenness and cross-community links identify bridging, while PageRank and degree measure other structural characteristics. Top-20 rankings, rank changes, community representatives, bridge candidates and nucleus membership are exported alongside the underlying tables.

```powershell
$env:PYTHONPATH = (Resolve-Path src).Path
python scripts/final_career_sna.py --g0 E:/VietMusicGraph/data/snapshots/G0 --g2 results/career-relations-full-inference/snapshots/G2 --config configs/network_analysis.yaml --output results/final-career-sna
```
