import { useState } from "react";
import { createRoot } from "react-dom/client";
import { AssistantScreen } from "./assistant";
import { query, useResource } from "./api";
import type { NodeRow, Policy, Snapshot } from "./api";
import { ArtistScreen, CommunityScreen, ExplorerScreen, OverviewScreen } from "./screens";
import "./style.css";

const pages = [
  { id: "overview", label: "Tổng quan", title: "Tổng quan mạng", symbol: "◈", info: "Đo lường cấu trúc cộng tác của nghệ sĩ Việt Nam từ các sản phẩm chung." },
  { id: "artist", label: "Artist 360°", title: "Artist 360°", symbol: "◎", info: "Khám phá sản phẩm, nguồn và vị trí trong mạng của từng nghệ sĩ." },
  { id: "graph", label: "Đồ thị tri thức", title: "Đồ thị tri thức", symbol: "◇", info: "Duyệt thực thể, mở rộng lân cận và kiểm tra bằng chứng của từng quan hệ." },
  { id: "community", label: "Cộng đồng", title: "Cộng đồng nghệ sĩ", symbol: "⊞", info: "Xem cấu trúc cụm, các nghệ sĩ đại diện và những cầu nối giữa các cộng đồng." },
  { id: "assistant", label: "Trợ lý GraphRAG", title: "Trợ lý GraphRAG", symbol: "✦", info: "Hỏi về thực thể và quan hệ, rồi kiểm tra đường đi và nguồn của câu trả lời." },
] as const;
type Page = typeof pages[number]["id"];

function App() {
  const [page, setPage] = useState<Page>("overview");
  const [selectedSnapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [policy, setPolicy] = useState<Policy>("working");
  const [artist, setArtist] = useState<Pick<NodeRow, "id" | "name"> | null>(null);
  const [entity, setEntity] = useState<Pick<NodeRow, "id" | "name"> | null>(null);
  const [community, setCommunity] = useState<number | null>(null);
  const snapshots = useResource<{ name: Snapshot; available: boolean; id: string | null; rights: string | null }[]>(query("/graph/snapshots"));
  const g2Ready = snapshots.value?.some((entry) => entry.name === "G2" && entry.available);
  const improvedReady = snapshots.value?.some((entry) => entry.name === "G2_IMPROVED" && entry.available);
  const topicReady = snapshots.value?.some((entry) => entry.name === "G2_TOPIC" && entry.available);
  const snapshot = selectedSnapshot ?? (page === "artist" && topicReady ? "G2_TOPIC" : "G0");
  const scope = { snapshot, policy };
  const activeSnapshot = snapshots.value?.find((entry) => entry.name === snapshot);
  const current = pages.find((entry) => entry.id === page)!;
  const actions = {
    onArtist: (node: Pick<NodeRow, "id" | "name">) => { setArtist(node); setPage("artist"); window.scrollTo(0, 0); },
    onExplore: (node: Pick<NodeRow, "id" | "name">) => { setEntity(node); setPage("graph"); window.scrollTo(0, 0); },
    onCommunity: (id: number) => { setCommunity(id); setPage("community"); window.scrollTo(0, 0); },
  };
  return <div className="app-shell">
    <a className="skip-link" href="#main">Đến nội dung chính</a>
    <aside className="rail"><button className="brand" onClick={() => setPage("overview")} aria-label="VietMusicGraph, trang tổng quan">
      <span className="signal" aria-hidden="true"><i/><i/><i/><i/></span><span>VietMusicGraph<small>Phòng phân tích âm nhạc Việt</small></span></button>
      <nav aria-label="Không gian làm việc">{pages.map((item) => <button key={item.id} aria-current={page === item.id ? "page" : undefined} className={page === item.id ? "active" : ""} onClick={() => { setPage(item.id); window.scrollTo(0, 0); }}><i aria-hidden="true">{item.symbol}</i>{item.label}</button>)}</nav>
      <div className="rail-footer"><span className="dot live" /> Dữ liệu nghiên cứu cục bộ</div>
    </aside>
    <main id="main">
      <header className="workspace-head"><div><h1>{current.title}</h1><p>{current.info}</p></div>
      <div className="scope"><label>Snapshot<select value={snapshot} onChange={(event) => { setSnapshot(event.target.value as Snapshot); setArtist(null); setEntity(null); setCommunity(null); }}><option value="G0">G0 · Cơ sở</option><option value="G2" disabled={!g2Ready}>G2 · {g2Ready ? "Làm giàu trước đó" : "Chưa có"}</option>{improvedReady && <option value="G2_IMPROVED">G2 · Kiểm chứng ngữ nghĩa</option>}{topicReady && <option value="G2_TOPIC">G2 · Quan hệ sự nghiệp</option>}</select></label>
      <label>Bằng chứng<select value={policy} onChange={(event) => { setPolicy(event.target.value as Policy); setCommunity(null); }}><option value="working">Working</option><option value="strict">Strict</option></select></label></div></header>
      <div className="scope-description"><span className="dot live" />{activeSnapshot?.id || snapshot}<span>{activeSnapshot?.rights?.startsWith("Synthetic") ? "Dữ liệu minh họa tổng hợp" : policy === "working" ? "Gồm ứng viên có nguồn và ứng viên suy ra" : "Chỉ giữ quan hệ có nguồn hoặc đã xác minh"}</span></div>
      <div className="screen-stack">
        {page === "overview" && <OverviewScreen scope={scope} {...actions} />}
        {page === "artist" && <ArtistScreen scope={scope} selected={artist} setSelected={setArtist} {...actions} />}
        {page === "graph" && <ExplorerScreen scope={scope} selected={entity} setSelected={setEntity} onArtist={actions.onArtist} />}
        {page === "community" && <CommunityScreen scope={scope} selected={community} onCommunity={actions.onCommunity} onArtist={actions.onArtist} />}
        {page === "assistant" && <AssistantScreen key={snapshot + policy} scope={scope} onArtist={actions.onArtist} />}
      </div>
    </main>
  </div>;
}

createRoot(document.getElementById("root")!).render(<App />);
