import { useEffect, useState } from "react";
import { Badge, communityColor, EvidenceList, GraphCanvas, MetricGrid, NodeKind, Panel, SearchBox, Status } from "./components";
import { nodeNames, number, query, relationNames, useResource } from "./api";
import type { ArtistProfile, ArtistScore, CommunityScore, GraphData, NodeRow, Overview, Partner, Scope } from "./api";

type NavActions = { onArtist: (node: Pick<NodeRow, "id" | "name">) => void; onExplore: (node: Pick<NodeRow, "id" | "name">) => void; onCommunity: (id: number) => void };
const rate = (value?: number) => value == null ? "—" : number(value * 100, 1) + "%";

export function RankingTable({ rows, onArtist, count = 10 }: { rows: ArtistScore[]; onArtist: NavActions["onArtist"]; count?: number }) {
  if (!rows.length) return <Status empty="Chưa có kết quả xếp hạng cho snapshot này." />;
  return <div className="table-wrap"><table><thead><tr><th>Hạng</th><th>Nghệ sĩ</th><th>PageRank</th><th>Bậc</th></tr></thead>
    <tbody>{rows.slice(0, count).map((row) => <tr key={row.id}><td>{row.rank ?? "—"}</td><td><button className="text-button" onClick={() => onArtist(row)}>{row.name}</button></td><td className="digits">{number(row.pagerank, 5)}</td><td className="digits">{number(row.degree)}</td></tr>)}</tbody>
  </table></div>;
}

export function CommunityBars({ rows, onCommunity }: { rows: CommunityScore[]; onCommunity: NavActions["onCommunity"] }) {
  const sorted = [...rows].sort((a, b) => b.size - a.size).slice(0, 7);
  if (!sorted.length) return <Status empty="Chưa có kết quả phân cụm cho snapshot này." />;
  return <div className="bars">{sorted.map((row) => <button key={row.community} className="bar-row" onClick={() => onCommunity(row.community)} aria-label={`Mở cộng đồng ${row.community}`}>
    <span>Cộng đồng {row.community}</span><i><b style={{ width: `${row.size / sorted[0].size * 100}%` }} /></i><strong>{number(row.size)}</strong>
  </button>)}</div>;
}

export function OverviewScreen({ scope, onArtist, onCommunity, onExplore }: { scope: Scope } & NavActions) {
  const result = useResource<Overview>(query("/analytics/overview", scope));
  const career = useResource<{ layers: Record<string, { statistics: Record<string, number> }> }>(scope.snapshot === "G2_TOPIC" ? query("/analytics/career-layers", scope) : null);
  const [layer, setLayer] = useState("combined");
  const g2 = useResource<Overview>(scope.snapshot === "G0" ? query("/analytics/overview", { ...scope, snapshot: "G2" }) : query("/analytics/overview", { ...scope, snapshot: "G0" }));
  const value = result.value;
  if (!value) return <Status loading={result.loading} error={result.error} />;
  const g = value.graph;
  const n = value.network;
  const preview = value.preview;
  const lead = value.rankings[0];
  const layerLabels: Record<string, string> = { exclusive_songwriting: "Sáng tác độc quyền", performance: "Hợp tác biểu diễn", management: "Trực thuộc quản lý", mentorship: "Thầy – Trò", combined: "Tổng hợp nghệ sĩ" };
  const layerStats = career.value?.layers[layer]?.statistics;
  return <>
    <MetricGrid values={[
      { label: "Nút đồ thị", value: number(g.nodes) }, { label: "Quan hệ ngữ nghĩa", value: number(g.policy_relationships) },
      { label: "Nghệ sĩ", value: number(g.node_types.Artist) }, { label: "Bài hát", value: number(g.node_types.Song) },
      { label: "Album", value: number(g.node_types.Album) }, { label: "Cộng đồng", value: value.available ? number(value.communities.length) : "—" },
    ]} />
    {scope.snapshot === "G2_TOPIC" && <Panel title="Mạng theo lớp quan hệ" action={<label>Lớp <select value={layer} onChange={(event) => setLayer(event.target.value)}>{Object.entries(layerLabels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label>}>
      {layerStats ? <MetricGrid values={[{label: "Cặp trong lớp", value: number(layerStats.edges)}, {label: "Nút cô lập", value: number(layerStats.isolates)}, {label: "Thành phần lớn nhất", value: number(layerStats.lcc_nodes)}, {label: "Hiệu suất toàn mạng", value: number(layerStats.global_efficiency, 4)}]} /> : <Status loading={career.loading} error={career.error} empty="Chưa có số đo của lớp đã chọn." />}
    </Panel>}
    <div className="fill-grid overview-grid">
      <Panel className="feature-panel" title="Mạng cộng tác" note={lead ? `Lân cận của ${lead.name}, nghệ sĩ đứng đầu PageRank` : "Kết quả từ đồ thị chiếu nghệ sĩ"} action={lead && <button className="secondary" onClick={() => onExplore(lead)}>Mở đồ thị</button>}>
        {preview?.nodes.length ? <GraphCanvas graph={preview} root={lead?.id} onSelection={(item) => {
          const node = preview.nodes.find((row) => row.id === item.id);
          if (item.kind === "node" && node) onArtist(node);
        }} /> : <Status empty="Chưa tìm thấy tệp đồ thị chiếu khớp snapshot." />}
        <div className="panel-foot"><span className="dot live"/> Nghệ sĩ <span className="legend-text">Cạnh nối hai nghệ sĩ có sản phẩm âm nhạc chung.</span></div>
      </Panel>
      <Panel title="Nghệ sĩ nổi bật" note="PageRank trên mạng cộng tác đã chọn"><RankingTable rows={value.rankings} onArtist={onArtist} count={8} /></Panel>
    </div>
    <div className="fill-grid">
      <Panel title="Cấu trúc mạng" note="Độ dài đường đi tính trên thành phần liên thông lớn nhất.">
        <MetricGrid values={[{ label: "Thành phần", value: number(n?.components) }, { label: "Cụm trung bình", value: number(n?.clustering, 3) },
          { label: "Đường đi TB", value: number(n?.mean_path_length, 2) }, { label: "Độ phủ thành phần lớn nhất", value: rate(n?.lcc_ratio) }]} />
        {value.small_world.length ? <div className="table-wrap"><table><thead><tr><th>Mô hình so sánh</th><th>C ngẫu nhiên</th><th>L ngẫu nhiên</th><th>σ</th></tr></thead><tbody>
          {value.small_world.map((row, i) => {
            const stat = (...keys: string[]) => { const value = keys.map((key) => row[key]).find((item) => item != null && item.trim() !== ""); return value && !isNaN(Number(value)) ? number(Number(value), 3) : value ?? "—"; };
            return <tr key={i}><td>{row.model === "erdos_renyi_gnm" ? "Erdős–Rényi" : row.model === "degree_preserving" ? "Giữ nguyên bậc" : row.model || "Mạng ngẫu nhiên"}</td><td>{stat("mean_null_transitivity")}</td><td>{stat("mean_null_path_length")}</td><td>{stat("sigma")}</td></tr>;
          })}</tbody></table></div> : <Status empty="Chưa có phép so sánh small-world khớp snapshot." />}
      </Panel>
      <Panel title="Phân bố cộng đồng" note="Các nhóm đông thành viên nhất"><CommunityBars rows={value.communities} onCommunity={onCommunity} /></Panel>
    </div>
    <Panel title="So sánh snapshot G0 và G2" note="Các số đo cùng dùng chính sách đang chọn.">
      {g2.value ? <div className="table-wrap"><table><thead><tr><th>Snapshot</th><th>Nút</th><th>Quan hệ ngữ nghĩa</th><th>Cặp nghệ sĩ</th><th>Đường đi TB</th></tr></thead><tbody>
        {[{ key: scope.snapshot, value }, { key: scope.snapshot === "G0" ? "G2" : "G0", value: g2.value }].sort((a, b) => a.key.localeCompare(b.key)).map((item) => <tr key={item.key}><td>{item.key}</td><td>{number(item.value.graph.nodes)}</td><td>{number(item.value.graph.policy_relationships)}</td><td>{number(item.value.network?.edges)}</td><td>{number(item.value.network?.mean_path_length, 2)}</td></tr>)}
      </tbody></table></div> : <Status loading={g2.loading} empty={!g2.loading ? "Snapshot còn lại chưa khả dụng để so sánh." : undefined} />}
    </Panel>
  </>;
}

export function ArtistScreen({ scope, selected, setSelected, onArtist, onCommunity, onExplore }: { scope: Scope; selected: Pick<NodeRow, "id" | "name"> | null; setSelected: (node: NodeRow) => void } & NavActions) {
  const path = selected ? "/artists/" + encodeURIComponent(selected.id) : null;
  const person = useResource<ArtistProfile>(path ? query(path, scope) : null);
  const metrics = useResource<{ metrics?: ArtistScore }>(path ? query(path + "/metrics", scope) : null);
  const net = useResource<{ available: boolean; graph?: GraphData; partners?: Partner[]; partner_count?: number }>(path ? query(path + "/network", scope) : null);
  const overview = useResource<Overview>(selected ? null : query("/analytics/overview", scope));
  const layerMetrics = useResource<{ artist_metrics: { layer: string; pagerank: string; degree: string; core: string }[] }>(selected && scope.snapshot === "G2_TOPIC" ? query("/analytics/career-layers", { ...scope, artist: selected.id }) : null);
  const [topicLayer, setTopicLayer] = useState("all");
  const p = person.value, m = metrics.value?.metrics, collaboration = net.value;
  const topicLabels = { exclusive: "Sáng tác độc quyền", performance: "Hợp tác biểu diễn", management: "Trực thuộc quản lý", mentorship: "Thầy – Trò" };
  const layerNames: Record<string, string> = { exclusive_songwriting: topicLabels.exclusive, performance: topicLabels.performance, management: topicLabels.management, mentorship: topicLabels.mentorship, combined: "Tổng hợp nghệ sĩ" };
  const selectedRelations = p ? Object.entries(p.topic_groups || {}).filter(([key]) => topicLayer === "all" || key === topicLayer).flatMap(([, rows]) => rows).slice(0, 35) : [];
  return <>
    <SearchBox scope={scope} label="Tìm nghệ sĩ" kind="Artist" onPick={setSelected} />
    {!selected && <Panel title="Nghệ sĩ gợi ý" note="Xếp theo PageRank của snapshot"><RankingTable rows={overview.value?.rankings || []} onArtist={onArtist} /></Panel>}
    <Status loading={person.loading} error={person.error} />
    {p && <>
      <section className="artist-banner"><div className="artist-monogram">{p.artist.name.split(" ").slice(0, 2).map((word) => word[0]).join("")}</div><div>
        <NodeKind kind="Artist" /><h2>{p.artist.name}</h2>
        <p>{[p.artist.primary_role, ...(p.artist.secondary_roles || [])].filter(Boolean).join(" · ") || "Vai trò đang được bổ sung"}</p>
        {p.artist.aliases.length > 0 && <p>Bí danh {p.artist.aliases.join(", ")}</p>}
      </div><button className="secondary" onClick={() => onExplore(p.artist)}>Khám phá nút</button></section>
      <MetricGrid values={[
        { label: "Bài hát liên quan", value: number(p.counts.Song ?? 0) }, { label: "Album liên quan", value: number(p.counts.Album ?? 0) },
        { label: "PageRank", value: number(m?.pagerank, 5), note: m?.rank ? `Xếp hạng ${number(m.rank)}` : undefined },
        { label: "Bậc cộng tác", value: number(m?.degree) }, { label: "Betweenness", value: number(m?.betweenness, 4) }, { label: "Số lõi k", value: number(m?.core) },
      ]} />
      <div className="fill-grid">
        {Object.entries(topicLabels).map(([key, label]) => <Panel key={key} title={label}>
          {p.topic_groups?.[key]?.length ? <ul className="simple-list">{p.topic_groups[key].map(({node, relation}) => <li key={relation.id}>
            <button className="text-button" onClick={() => node.type === "Artist" ? onArtist(node) : onExplore(node)}>{node.name}</button>
            <small>{relationNames[relation.relation] || relation.relation}{relation.source === p.artist.id ? " →" : " ←"}</small>
            {relation.contract_status && <small>{({terminated: "Đã chấm dứt", historical: "Đã ghi nhận trong quá khứ", active: "Đang hiệu lực", unknown: "Chưa xác định hiệu lực"})[relation.contract_status] || relation.contract_status}{[relation.start_date, relation.end_date].filter(Boolean).join(" – ") ? ` · ${[relation.start_date, relation.end_date].filter(Boolean).join(" – ")}` : ""}</small>}
            {relation.competition_id && <small>{p.groups.Competition?.find((row) => row.node.id === relation.competition_id)?.node.name || relation.competition_id}</small>}
            <details><summary>Bằng chứng</summary><EvidenceList records={relation.evidence} /></details>
          </li>)}</ul> : <Status empty="Chưa có bằng chứng theo ảnh chụp và chính sách đã chọn." />}
        </Panel>)}
      </div>
      {scope.snapshot === "G2_TOPIC" && <Panel title="Mạng quan hệ của nghệ sĩ" action={<label>Lớp quan hệ <select value={topicLayer} onChange={(e) => setTopicLayer(e.target.value)}><option value="all">Tất cả</option>{Object.entries(topicLabels).map(([key, label]) => <option key={key} value={key}>{label}</option>)}</select></label>}>
        {selectedRelations.length ? <GraphCanvas graph={{snapshot: scope.snapshot, nodes: [p.artist, ...Array.from(new Map(selectedRelations.map(({node}) => [node.id, node])).values())], edges: selectedRelations.map(({relation}) => relation)}} root={p.artist.id} onSelection={(item) => { const row = selectedRelations.find(({node}) => node.id === item.id); if (item.kind === "node" && row?.node.type === "Artist") onArtist(row.node); }} /> : <Status empty="Chưa có cạnh cho lớp này." />}
        {!!layerMetrics.value?.artist_metrics.length && <ul className="simple-list">{layerMetrics.value.artist_metrics.map((row) => <li key={row.layer}>{layerNames[row.layer]} · PageRank {number(Number(row.pagerank), 5)} · Bậc {row.degree} · K-core {row.core}</li>)}</ul>}
      </Panel>}
      <div className="fill-grid overview-grid">
        <Panel title="Mạng cộng tác cá nhân" note={collaboration?.available ? `${number(collaboration.partner_count)} cộng tác viên theo đồ thị chiếu` : "Đồ thị chiếu nghệ sĩ"} action={m?.community != null && <button className="secondary" onClick={() => onCommunity(m.community!)}>Cộng đồng {m.community}</button>}>
          {collaboration?.graph ? <GraphCanvas graph={collaboration.graph} root={p.artist.id} onSelection={(item) => { const node = collaboration.graph?.nodes.find((row) => row.id === item.id); if (item.kind === "node" && node && node.id !== p.artist.id) setSelected(node); }} /> : <Status loading={net.loading} error={net.error} empty="Chưa có mạng cá nhân theo chính sách này." />}
        </Panel>
        <Panel title="Đối tác và vị trí trong mạng" note="Sắp theo số sản phẩm chung.">
          {collaboration?.partners?.length ? <div className="table-wrap"><table><thead><tr><th>Nghệ sĩ</th><th>Sản phẩm chung</th><th>PageRank</th></tr></thead><tbody>
            {collaboration.partners.slice(0, 9).map((row) => <tr key={row.partner.id}><td><button className="text-button" onClick={() => setSelected(row.partner)}>{row.partner.name}</button></td><td className="digits">{number(row.weight)}</td><td className="digits">{number(row.metrics?.pagerank, 5)}</td></tr>)}
          </tbody></table></div> : <Status empty="Chưa ghi nhận đối tác theo chính sách này." />}
          {m && <p className="panel-foot legend-text">Bậc có trọng số {number(m.weighted_degree)} · Độ gần {number(m.closeness, 4)} · Kết nối ngoài cộng đồng {number(m.external_degree)}</p>}
        </Panel>
      </div>
      <div className="fill-grid">
        <Panel title="Tiểu sử và nguồn">
          {p.biography ? <div className="copy"><p>{p.biography.text}</p><a href={p.biography.url} target="_blank" rel="noreferrer">{p.biography.title} ↗</a><small>{p.biography.source_rights}</small></div> : <Status empty="Chưa có bài tiểu sử trong corpus gắn với URL danh tính của nút." />}
          <ul className="source-list">{p.sources.slice(0, 7).map((url) => <li key={url}><a href={url} target="_blank" rel="noreferrer">{new URL(url).hostname} ↗</a></li>)}</ul>
        </Panel>
        <Panel title="Sản phẩm và vai trò" note="Bài hát, album, vai trò sáng tác và sản xuất theo các cạnh đủ điều kiện.">
          <ul className="simple-list">{["Song", "Album", "Competition"].flatMap((kind) =>
            (p.groups[kind] || []).slice(0, 4).map(({ node, relations }) => <li key={node.id}><button className="text-button" onClick={() => onExplore(node)}>{node.name}</button><Badge status={relations[0]?.eligibility} /><small>{relationNames[relations[0]?.relation] || relations[0]?.relation}</small></li>))}</ul>
          {p.credits.length > 0 && <details><summary>Sản xuất và sáng tác trên cùng bài hát</summary><ul className="simple-list">{p.credits.slice(0, 12).map((credit) => <li key={credit.relation.id}><button className="text-button" onClick={() => onArtist(credit.node)}>{credit.node.name}</button> <span>{relationNames[credit.relation.relation]} · {credit.product.name}</span></li>)}</ul></details>}
          {!p.credits.length && <p className="panel-foot legend-text">Chưa có liên kết sản xuất hoặc sáng tác với đối tác khác theo chính sách này.</p>}
        </Panel>
      </div>
    </>}
  </>;
}

export function ExplorerScreen({ scope, selected, setSelected, onArtist }: { scope: Scope; selected: Pick<NodeRow, "id" | "name"> | null; setSelected: (node: NodeRow) => void; onArtist: NavActions["onArtist"] }) {
  const meta = useResource<{ node_types: string[]; relations: string[] }>(query("/graph/schema"));
  const ranking = useResource<{ artists: ArtistScore[] }>(selected ? null : query("/analytics/rankings", { ...scope, limit: 1 }));
  const communityData = useResource<{ communities: CommunityScore[] }>(query("/analytics/communities", scope));
  const [type, setType] = useState(""), [relation, setRelation] = useState(""), [community, setCommunity] = useState("");
  const [hops, setHops] = useState(1), [target, setTarget] = useState<NodeRow | null>(null);
  const [detail, setDetail] = useState<{ kind: "node" | "edge"; id: string } | null>(null);
  const [metric, setMetric] = useState<"degree" | "pagerank">("degree");
  const [colorBy, setColorBy] = useState<"type" | "community">("type");
  const root = selected || ranking.value?.artists[0] || null;
  const neighbor = useResource<GraphData>(root ? query("/graph/neighborhood", { ...scope, id: root.id, kind: type, relation, community, hops, limit: 46 }) : null);
  const path = useResource<GraphData>(root && target ? query("/graph/path", { ...scope, source: root.id, target: target.id, relation }) : null);
  const graph = target ? path.value : neighbor.value;
  const graphCommunities = [...new Set(graph?.nodes.flatMap((node) => node.community == null ? [] : [node.community]))].sort((a, b) => a - b);
  const graphRelations = [...new Set(graph?.edges.map((edge) => edge.relation))];
  const focusedNode = detail?.kind === "node" ? graph?.nodes.find((node) => node.id === detail.id) : graph?.nodes.find((node) => node.id === root?.id);
  const focusedEdge = detail?.kind === "edge" ? graph?.edges.find((edge) => edge.id === detail.id) : undefined;
  useEffect(() => { setDetail(null); setTarget(null); }, [scope.snapshot, scope.policy, root?.id]);
  return <>
    <div className="filter-bar"><SearchBox compact scope={scope} label="Tìm nút bắt đầu" onPick={setSelected} />
      <label>Loại nút<select value={type} onChange={(e) => setType(e.target.value)}><option value="">Tất cả</option>{meta.value?.node_types.map((key) => <option key={key} value={key}>{nodeNames[key] || key}</option>)}</select></label>
      <label>Quan hệ<select value={relation} onChange={(e) => setRelation(e.target.value)}><option value="">Tất cả</option>{meta.value?.relations.map((key) => <option key={key} value={key}>{relationNames[key] || key}</option>)}</select></label>
      <label>Cộng đồng<select value={community} onChange={(e) => setCommunity(e.target.value)}><option value="">Tất cả</option>{communityData.value?.communities.filter((row) => row.size > 1).map((row) => <option key={row.community} value={row.community}>{row.community}</option>)}</select></label>
      <label>Số bước<select value={hops} onChange={(e) => setHops(Number(e.target.value))}><option value={1}>1 bước</option><option value={2}>2 bước</option><option value={3}>3 bước</option></select></label>
      <label>Màu nút<select value={colorBy} onChange={(e) => setColorBy(e.target.value as "type" | "community")}><option value="type">Loại nút</option><option value="community">Cộng đồng</option></select></label>
    </div>
    <div className="fill-grid overview-grid">
      <Panel className="feature-panel" title={root?.name || "Đồ thị tri thức"} note={target ? `Đường đi tới ${target.name}${graph?.found ? ` · ${graph.hops} bước` : ""}` : "Chọn một nút hoặc cạnh để xem chi tiết."} action={<label className="inline-label">Kích thước<select value={metric} onChange={(e) => setMetric(e.target.value as "pagerank" | "degree")}><option value="degree">Bậc hiển thị</option><option value="pagerank">PageRank</option></select></label>}>
        {graph?.nodes.length ? <GraphCanvas graph={graph} root={root?.id} highlights={target ? graph.edges.map((edge) => edge.id) : []} onSelection={setDetail} metric={metric} colorBy={colorBy} /> : <Status loading={target ? path.loading : neighbor.loading} error={target ? path.error : neighbor.error} empty={graph?.found === false ? "Không tìm thấy đường đi trong giới hạn cho phép." : "Chọn thực thể để bắt đầu."} />}
        {graph?.nodes.length ? <div className="panel-foot graph-legend">
          {colorBy === "type" ? [...new Set(graph.nodes.map((node) => node.type))].map((kind) => <NodeKind kind={kind} key={kind} />) : <>
            {graphCommunities.map((id) => <span className="node-kind" key={id}><i style={{ backgroundColor: communityColor(id) }} />Cộng đồng {id}</span>)}
            {graph.nodes.some((node) => node.community == null) && <span className="node-kind"><i style={{ backgroundColor: "#8dadcb" }} />Chưa có cộng đồng</span>}
          </>}
          {graphRelations.length > 0 && <span className="legend-text">{graphRelations.map((key) => relationNames[key] || key).join(" · ")}</span>}
          {graph.edges.some((edge) => edge.eligibility === "working_only") && <span className="legend-text">Nét đứt: ứng viên suy ra.</span>}
          {graph.omitted_edges ? <span className="legend-text">Đã giới hạn {number(graph.omitted_edges)} lượt mở rộng.</span> : null}</div> : null}
      </Panel>
      <Panel title={focusedEdge ? relationNames[focusedEdge.relation] || focusedEdge.relation : focusedNode?.name || "Chi tiết và đường đi"}>
        {focusedEdge ? <div className="copy"><Badge status={focusedEdge.status || focusedEdge.eligibility} /><EvidenceList records={focusedEdge.evidence} /></div> : focusedNode ? <div className="copy"><NodeKind kind={focusedNode.type} /><div className="button-row">
          <button className="secondary" onClick={() => { setSelected(focusedNode); setHops(1); }}>Mở lân cận</button>
          {focusedNode.type === "Artist" && <button className="text-button" onClick={() => onArtist(focusedNode)}>Artist 360°</button>}
        </div><ul className="source-list">{focusedNode.sources.slice(0, 4).map((url) => <li key={url}><a href={url} target="_blank" rel="noreferrer">{new URL(url).hostname} ↗</a></li>)}</ul></div> : null}
        {root && <div className="copy"><SearchBox compact scope={scope} label="Tìm nút đích để xem đường đi" onPick={setTarget} />
          {target && <button className="text-button" onClick={() => setTarget(null)}>Quay lại lân cận</button>}</div>}
        {graph && <details className="graph-access"><summary>Danh sách nút và cạnh</summary><ul className="simple-list">
          {graph.nodes.slice(0, 22).map((node) => <li key={node.id}><button className="text-button" onClick={() => setDetail({ kind: "node", id: node.id })}>{node.name}</button></li>)}
          {graph.edges.slice(0, 22).map((edge) => <li key={edge.id}><button className="text-button" onClick={() => setDetail({ kind: "edge", id: edge.id })}>{graph.nodes.find((node) => node.id === edge.source)?.name} · {relationNames[edge.relation] || edge.relation} · {graph.nodes.find((node) => node.id === edge.target)?.name}</button></li>)}
        </ul></details>}
      </Panel>
    </div>
  </>;
}

export function CommunityScreen({ scope, selected, onCommunity, onArtist }: { scope: Scope; selected: number | null; onCommunity: NavActions["onCommunity"]; onArtist: NavActions["onArtist"] }) {
  const collection = useResource<{ communities: CommunityScore[]; statistics?: Record<string, number> }>(query("/analytics/communities", scope));
  const active = selected ?? collection.value?.communities[0]?.community;
  const result = useResource<{ community: CommunityScore; graph: GraphData; members: ArtistScore[]; bridges: ArtistScore[] }>(active == null ? null : query(`/analytics/communities/${active}`, scope));
  const data = result.value;
  return <div className="fill-grid community-layout">
    <Panel title="Cộng đồng nghệ sĩ" note={collection.value?.statistics?.modularity != null ? `Modularity ${number(collection.value.statistics.modularity, 3)}` : "Phân cụm trên đồ thị cộng tác"}>
      <Status loading={collection.loading} error={collection.error} empty={collection.value?.communities.length === 0 ? "Chưa có dữ liệu phân cụm." : undefined} />
      <div className="community-list">{collection.value?.communities.map((row) => <button className={row.community === active ? "active" : ""} key={row.community} onClick={() => onCommunity(row.community)}><span>Cộng đồng {row.community}</span><strong>{number(row.size)}</strong></button>)}</div>
    </Panel>
    <div className="screen-stack"><Status loading={result.loading} error={result.error} />
      {data && <><Panel title={`Cộng đồng ${active}`} note="Đồ thị con của tối đa 36 thành viên được xếp hạng trước.">
        <MetricGrid values={[{ label: "Nghệ sĩ", value: number(data.community.size) }, { label: "Cạnh nội bộ", value: number(data.community.internal_edges) }, { label: "Cạnh bên ngoài", value: number(data.community.external_edges) }, { label: "Mật độ", value: rate(data.community.density) }]} />
        <GraphCanvas graph={data.graph} onSelection={(item) => { const node = data.graph.nodes.find((row) => row.id === item.id); if (item.kind === "node" && node) onArtist(node); }} />
      </Panel><div className="fill-grid">
        <Panel title="Thành viên và lõi"><div className="table-wrap"><table><thead><tr><th>Nghệ sĩ</th><th>Số lõi k</th><th>PageRank nội bộ</th></tr></thead><tbody>{data.members.slice(0, 12).map((row) => <tr key={row.id}><td><button className="text-button" onClick={() => onArtist(row)}>{row.name}</button></td><td>{number(row.core)}</td><td>{number(row.community_pagerank, 4)}</td></tr>)}</tbody></table></div></Panel>
        <Panel title="Cầu nối"><ul className="simple-list">{data.bridges.map((row) => <li key={row.id}><button className="text-button" onClick={() => onArtist(row)}>{row.name}</button><strong>{number(row.external_degree)} kết nối ngoài</strong></li>)}</ul>{!data.bridges.length && <Status empty="Cộng đồng này chưa có cạnh nối ra ngoài." />}</Panel>
      </div></>}
    </div>
  </div>;
}
