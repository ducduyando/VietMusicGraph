import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import cytoscape from "cytoscape";
import type { Core, ElementDefinition } from "cytoscape";
import { nodeNames, query, relationNames, useResource } from "./api";
import type { Evidence, GraphData, NodeRow, Scope } from "./api";

export const palette: Record<string, string> = { Artist: "#63d7ce", Song: "#6aa0e3", Album: "#ab92ef", Collective: "#5ba49f", Competition: "#f4b46f", Genre: "#adc4dd" };
const communityColors = ["#63d7ce", "#6aa0e3", "#ab92ef", "#f4b46f", "#7cbca8", "#b8a1d8"];
export const communityColor = (id: number) => communityColors[(id - 1 + communityColors.length) % communityColors.length];
const statusNames: Record<string, string> = { strict: "Có bằng chứng nguồn", working_only: "Ứng viên suy ra", projection: "Cộng tác theo sản phẩm", catalog_discovery: "Liên kết catalogue", human_verified: "Đã xác minh thủ công", source_supported_candidate: "Ứng viên có nguồn", inferred_candidate: "Ứng viên suy ra", includes_inferred_candidates: "Có cạnh ứng viên suy ra", source_supported_candidates: "Có ứng viên được nguồn hỗ trợ", derived_network_measurement: "Kết quả đo trên mạng" };

export function Status({ loading, error, empty }: { loading?: boolean; error?: string | null; empty?: string }) {
  if (!loading && !error && !empty) return null;
  return <div className={error ? "state state-error" : "state"} role={error ? "alert" : "status"}>{loading ? "Đang tải dữ liệu…" : error || empty}</div>;
}

export function Panel({ title, note, action, children, className = "" }: { title: string; note?: string; action?: ReactNode; children: ReactNode; className?: string }) {
  return <section className={"panel " + className}><header className="panel-head"><div><h2>{title}</h2>{note && <p>{note}</p>}</div>{action}</header>{children}</section>;
}

export function NodeKind({ kind }: { kind: string }) {
  return <span className="node-kind"><i style={{ backgroundColor: palette[kind] || "#88a0bb" }} />{nodeNames[kind] || kind}</span>;
}

export function Badge({ status }: { status?: string }) {
  if (!status) return null;
  return <span className={"badge " + (status.includes("inferred") || status === "working_only" ? "warm" : "")}>{statusNames[status] || status}</span>;
}

export function EvidenceList({ records }: { records: Evidence[] }) {
  if (!records.length) return <p className="muted">Chọn cạnh trong đồ thị tri thức để xem bằng chứng gốc.</p>;
  return <ul className="evidence-list">{records.map((e) => <li key={e.id}>
    <div><Badge status={e.status} />{e.source_url && <a href={e.source_url} target="_blank" rel="noreferrer">Mở nguồn ↗</a>}</div>
    {e.text && <p>{e.text}</p>}
    <small>{e.method} · {e.source_rights}</small>
  </li>)}</ul>;
}

export function SearchBox({ scope, label, kind, onPick, compact = false }: { scope: Scope; label: string; kind?: string; onPick: (node: NodeRow) => void; compact?: boolean }) {
  const [text, setText] = useState("");
  const [term, setTerm] = useState("");
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const timer = window.setTimeout(() => setTerm(text.trim()), 160);
    return () => window.clearTimeout(timer);
  }, [text]);
  const result = useResource<NodeRow[]>(open && term ? query("/graph/search", { ...scope, q: term, kind, limit: 9 }) : null);
  function choose(node: NodeRow) { setOpen(false); setText(node.name); onPick(node); }
  return <div className={compact ? "search compact" : "search"} ref={box} onBlur={(event) => {
    if (!box.current?.contains(event.relatedTarget)) setOpen(false);
  }}>
    <label>{label}<input type="search" placeholder={kind === "Artist" ? "Nhập tên hoặc bí danh…" : "Nhập tên thực thể…"} value={text} onFocus={() => setOpen(true)} onChange={(event) => { setText(event.target.value); setOpen(true); }} onKeyDown={(event) => {
      if (event.key === "Escape") setOpen(false);
      if (event.key === "Enter" && open && result.value?.length === 1) { event.preventDefault(); choose(result.value[0]); }
    }} autoComplete="off" /></label>
    {open && term && <div className="results">
      <Status loading={result.loading} error={result.error} empty={result.value?.length === 0 ? "Chưa tìm thấy thực thể phù hợp." : undefined} />
      {result.value?.map((node) => <button className="search-result" key={node.id} onClick={() => choose(node)}><span>{node.name}</span><NodeKind kind={node.type} /></button>)}
    </div>}
  </div>;
}

export function GraphCanvas({ graph, root, highlights = [], onSelection, showLabels = true, metric = "pagerank", colorBy = "type" }: { graph: GraphData; root?: string; highlights?: string[]; onSelection?: (item: { kind: "node" | "edge"; id: string }) => void; showLabels?: boolean; metric?: "pagerank" | "degree"; colorBy?: "type" | "community" }) {
  const div = useRef<HTMLDivElement>(null);
  const instance = useRef<Core | null>(null);
  const callback = useRef(onSelection);
  useEffect(() => { callback.current = onSelection; }, [onSelection]);
  useEffect(() => {
    if (!div.current) return;
    const edges = graph.edges;
    const degree = new Map<string, number>();
    for (const edge of edges) for (const endpoint of [edge.source, edge.target]) degree.set(endpoint, (degree.get(endpoint) || 0) + 1);
    const elements: ElementDefinition[] = [
      ...graph.nodes.map((node) => ({ data: { id: node.id, label: node.name, fill: colorBy === "community" ? (node.community == null ? "#8dadcb" : communityColor(node.community)) : palette[node.type] || "#8dadcb",
        extent: 18 + Math.min(36, metric === "degree" ? (degree.get(node.id) || 0) * 3 : Math.sqrt((node.centrality || 0) * 8000)),
        root: Number(node.id === root) }, classes: node.id === root ? "root" : "" })),
      ...edges.map((edge) => ({ data: { ...edge, strength: Math.min(5, edge.weight || 1), caption: relationNames[edge.relation] || edge.relation },
        classes: [edge.eligibility === "working_only" && "inferred", highlights.includes(edge.id) && "highlight", edge.relation === "WROTE_EXCLUSIVELY_FOR" && "exclusive", ["PERFORMED_WITH", "MEMBER_OF", "CO_FOUNDED_GROUP_WITH"].includes(edge.relation) && "performance", ["MANAGED_BY", "SIGNED_TO_LABEL"].includes(edge.relation) && "management", edge.relation === "COACHED_BY" && "mentorship"].filter(Boolean).join(" ") })),
    ];
    const cy = cytoscape({ container: div.current, elements, wheelSensitivity: 0.22, maxZoom: 2.4, minZoom: 0.22,
      style: [
        { selector: "node", style: { "background-color": "data(fill)", width: "data(extent)", height: "data(extent)", label: showLabels ? "data(label)" : "", color: "#e8f1fb", "font-size": 10, "font-family": "Segoe UI, sans-serif", "text-valign": "bottom", "text-margin-y": 5, "text-wrap": "ellipsis", "text-max-width": "112px", "text-background-color": "#101b29", "text-background-opacity": 0.94, "text-background-padding": "2px", "border-width": 1.5, "border-color": "#101b29" } },
        { selector: ".root", style: { "border-color": "#f2bc87", "border-width": 3, "font-weight": "bold" } },
        { selector: "node:selected", style: { "border-width": 3, "border-color": "#ffffff" } },
        { selector: "edge", style: { width: "data(strength)", "line-color": "#536d88", "curve-style": "bezier", opacity: 0.68 } },
        { selector: "edge.inferred", style: { "line-style": "dashed", "line-color": "#9e826f" } },
        { selector: "edge.exclusive", style: { "line-color": "#e9ae69", "target-arrow-shape": "triangle", "target-arrow-color": "#e9ae69" } },
        { selector: "edge.performance", style: { "line-color": "#65bfb0" } },
        { selector: "edge.management", style: { "line-color": "#b098e2", "target-arrow-shape": "triangle", "target-arrow-color": "#b098e2" } },
        { selector: "edge.mentorship", style: { "line-color": "#71a9e4", "target-arrow-shape": "triangle", "target-arrow-color": "#71a9e4" } },
        { selector: "edge.highlight, edge:selected", style: { width: 3.5, opacity: 1, "line-color": "#f4b46f" } },
      ],
      layout: graph.nodes.length > 2 ? { name: "cose", animate: false, fit: true, randomize: true, nodeDimensionsIncludeLabels: true, idealEdgeLength: 90, nodeRepulsion: 14000, padding: 36 } : { name: "circle", padding: 44 },
    });
    cy.on("tap", "node", (event) => callback.current?.({ kind: "node", id: event.target.id() }));
    cy.on("tap", "edge", (event) => callback.current?.({ kind: "edge", id: event.target.id() }));
    const observer = new ResizeObserver(() => cy.resize());
    observer.observe(div.current);
    instance.current = cy;
    return () => { observer.disconnect(); cy.destroy(); instance.current = null; };
  }, [graph, root, showLabels, highlights.join("|"), metric, colorBy]);
  return <div className="graph-stage">
    <div ref={div} className="graph-canvas" aria-label="Đồ thị tương tác" />
    <div className="graph-tools"><button type="button" aria-label="Phóng to" title="Phóng to" onClick={() => instance.current?.zoom((instance.current.zoom() || 1) * 1.16)}>+</button>
      <button type="button" aria-label="Thu nhỏ" title="Thu nhỏ" onClick={() => instance.current?.zoom((instance.current.zoom() || 1) * 0.86)}>−</button>
      <button type="button" aria-label="Vừa khung" title="Vừa khung" onClick={() => instance.current?.fit(undefined, 40)}>⌂</button></div>
  </div>;
}

export function MetricGrid({ values }: { values: { label: string; value: ReactNode; note?: string }[] }) {
  return <dl className="metrics">{values.map(({ label, value, note }) => <div key={label}><dt>{label}</dt><dd>{value}</dd>{note && <small>{note}</small>}</div>)}</dl>;
}
