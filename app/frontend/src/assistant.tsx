import { useRef, useState } from "react";
import { Badge, EvidenceList, GraphCanvas, MetricGrid, Panel, Status } from "./components";
import { number, query, receive, relationNames, useResource } from "./api";
import type { ArtistScore, Evidence, GraphData, NodeRow, Scope } from "./api";

type NetworkMetrics = { community?: number; member_count?: number; max_core?: number; representative?: string; results?: ArtistScore[] };
type Answer = { answer?: string; abstained: boolean; abstention_reason?: string; evidence_status: string; execution_mode: "slm_graph_grounded" | "slm_verified_verbalization" | "deterministic_fallback" | "insufficient_evidence"; graph: GraphData; sources: { url?: string; source_url?: string; type?: string; reference?: string; artifact?: string }[]; facts: { id: string; source_name: string; target_name: string; relation: string; validation_status: string; evidence: Evidence[] }[]; paths: { entity_ids: string[]; relationship_ids: string[] }[]; latency_ms?: number; numeric_answer?: number; network_metrics?: NetworkMetrics; context?: { text_chunks?: { text: string; document_id: string; source_url?: string }[] }; plan?: { intent: string; entity_queries: string[]; candidates?: { name: string; id: string }[] }; model?: { model?: string }; planning?: { mode: string }; uncertain?: boolean };
const executionLabels = { slm_verified_verbalization: "Mô hình diễn đạt kết quả đồ thị đã kiểm chứng", slm_graph_grounded: "Mô hình trả lời dựa trên đồ thị", deterministic_fallback: "Trả lời bằng truy vấn xác định", insufficient_evidence: "Thiếu bằng chứng" };

function sourceUrl(value?: string) {
  try { return value && ["http:", "https:"].includes(new URL(value).protocol) ? value : null; }
  catch { return null; }
}

export function AssistantScreen({ scope, onArtist }: { scope: Scope; onArtist: (node: NodeRow) => void }) {
  const examples = useResource<string[]>(query("/chat/examples", scope));
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState<Answer | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const latest = useRef(0);
  const [activePath, setActivePath] = useState(0);
  async function ask(raw: string) {
    const text = raw.trim();
    if (text.length < 3) return;
    const generation = ++latest.current;
    setQuestion(text); setAnswer(null); setError(null); setLoading(true); setActivePath(0);
    try {
      const result = await receive<Answer>(query("/chat/query"), { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: text, ...scope, max_hops: 4 }) });
      if (generation === latest.current) setAnswer(result);
    } catch (e) {
      if (generation === latest.current) setError(e instanceof Error ? e.message : "Không thể truy xuất dữ liệu.");
    } finally { if (generation === latest.current) setLoading(false); }
  }
  const highlighted = answer?.paths[activePath]?.relationship_ids || [];
  const names = new Map((answer?.graph.nodes || []).map((node) => [node.id, node.name]));
  const network = answer?.network_metrics;
  const summaries = [
    { label: "Cộng đồng", value: network?.community },
    { label: "Số thành viên", value: network?.member_count },
    { label: "Số lõi k lớn nhất", value: network?.max_core },
  ].flatMap(({ label, value }) => value == null ? [] : [{ label, value: number(value) }]);
  return <>
    <Panel className="assistant-composer" title="Đặt câu hỏi từ đồ thị">
      <form onSubmit={(event) => { event.preventDefault(); void ask(question); }}><label htmlFor="question">Câu hỏi bằng tiếng Việt</label>
        <div><textarea id="question" rows={3} maxLength={350} placeholder="Hai nghệ sĩ này từng góp mặt trên bài hát nào?" value={question} onChange={(e) => setQuestion(e.target.value)} />
        <button className="primary" type="submit" disabled={question.trim().length < 3 || loading}>Truy xuất</button></div></form>
      {examples.value?.length ? <div className="question-pills" aria-label="Câu hỏi từ dữ liệu">{examples.value.map((item) => <button key={item} disabled={loading} onClick={() => void ask(item)}>{item}</button>)}</div> : null}
    </Panel>
    <Status loading={loading} error={error} />
    {answer && <>
      <Panel title={answer.abstained ? "Chưa đủ bằng chứng" : "Kết quả truy xuất"} note={[executionLabels[answer.execution_mode], answer.latency_ms != null ? `${number(answer.latency_ms, 1)} ms` : null].filter(Boolean).join(" · ")}>
        <div className={answer.abstained ? "answer abstain" : "answer"}><p>{answer.abstained ? answer.abstention_reason : answer.answer}</p>
          {!answer.abstained && <Badge status={answer.evidence_status} />}
          {answer.model?.model && <small> {answer.model.model}</small>}
          {answer.uncertain && <small> · Mô hình báo còn mơ hồ</small>}
          {answer.plan && <details><summary>Kế hoạch truy vấn</summary><p>{answer.planning?.mode === "slm_plan" ? "Mô hình chọn ý định" : "Định tuyến theo quy tắc"} · {answer.plan.intent}{answer.plan.entity_queries.length ? ` · ${answer.plan.entity_queries.join(", ")}` : ""}</p></details>}
          {answer.plan?.candidates?.length ? <ul className="simple-list">{answer.plan.candidates.map((row) => <li key={row.id}>{row.name}</li>)}</ul> : null}</div>
      </Panel>
      <div className="fill-grid overview-grid">
        <Panel title="Đường đi và đồ thị truy xuất" note="Cạnh trên đường đi đã chọn có màu hổ phách.">
          {answer.graph.nodes.length ? <GraphCanvas graph={answer.graph} highlights={highlighted} onSelection={(item) => { const node = answer.graph.nodes.find((row) => row.id === item.id); if (item.kind === "node" && node?.type === "Artist") onArtist(node); }} /> : <Status empty="Câu hỏi này chưa có đường đi đồ thị để hiển thị." />}
          {answer.paths.length > 0 && <div className="question-pills">{answer.paths.slice(0, 6).map((path, index) => <button key={index} aria-pressed={activePath === index} onClick={() => setActivePath(index)}>{path.entity_ids.map((id) => names.get(id) ?? id).join(" → ")} · {path.relationship_ids.length} bước</button>)}</div>}
        </Panel>
        <Panel title="Bằng chứng và nguồn">
          {answer.sources.length > 0 && <ul className="source-list">{answer.sources.slice(0, 12).map((source, index) => {
            const url = sourceUrl(source.url || source.source_url);
            return <li key={index}>{url ? <a href={url} target="_blank" rel="noreferrer">{new URL(url).hostname} ↗</a> : <span>{source.artifact || source.reference || source.type}</span>}</li>;
          })}</ul>}
          {answer.facts.length ? <ul className="facts">{answer.facts.slice(0, 10).map((fact) => <li key={fact.id}><details><summary>{fact.source_name} · {relationNames[fact.relation] || fact.relation} · {fact.target_name}</summary><Badge status={fact.validation_status} /><EvidenceList records={fact.evidence} /></details></li>)}</ul> : <Status empty="Không có quan hệ cụ thể để trích dẫn." />}
        </Panel>
      </div>
      {network && <Panel title="Chỉ số mạng liên quan">
        {summaries.length > 0 && <MetricGrid values={summaries} />}
        {network.representative && <p className="copy">Đại diện cộng đồng <strong>{names.get(network.representative)}</strong></p>}
        {Boolean(network.results?.length) && <div className="table-wrap"><table><thead><tr><th>Nghệ sĩ</th><th>PageRank</th><th>Hạng</th><th>Số lõi k</th></tr></thead><tbody>{network.results?.map((row) => <tr key={row.id}><td>{row.name}</td><td>{number(row.pagerank, 8)}</td><td>{number(row.rank)}</td><td>{number(row.core)}</td></tr>)}</tbody></table></div>}
      </Panel>}
      {answer.context?.text_chunks?.length ? <Panel title="Đoạn văn liên quan" note="Các đoạn được truy xuất để cung cấp ngữ cảnh."><div className="context-grid">{answer.context.text_chunks.slice(0, 4).map((chunk, i) => {
        const url = sourceUrl(chunk.source_url);
        return <blockquote key={i}>{chunk.text}{url && <a href={url} target="_blank" rel="noreferrer">Xem đoạn nguồn ↗</a>}</blockquote>;
      })}</div></Panel> : null}
    </>}
  </>;
}
