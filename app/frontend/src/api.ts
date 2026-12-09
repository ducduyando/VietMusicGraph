import { useEffect, useState } from "react";

export type Snapshot = "G0" | "G2" | "G2_IMPROVED" | "G2_TOPIC";
export type Policy = "working" | "strict";
export type Scope = { snapshot: Snapshot; policy: Policy };
export type NodeRow = { id: string; name: string; type: string; aliases: string[]; sources: string[]; primary_role?: string; secondary_roles?: string[]; centrality?: number; community?: number };
export type Evidence = { id: string; text: string; source_url: string | null; source_record: string; status: string; method: string; source_rights: string };
export type EdgeRow = { id: string; source: string; target: string; relation: string; eligibility: string; status?: string; evidence: Evidence[]; weight?: number; product_ids?: string[]; evidence_ids?: string[]; contract_status?: string; event_type?: string; start_date?: string; end_date?: string; competition_id?: string; stage_scope?: string };
export type GraphData = { snapshot: Snapshot; nodes: NodeRow[]; edges: EdgeRow[]; omitted_edges?: number; found?: boolean; hops?: number };
export type ArtistScore = { id: string; name: string; rank: number; pagerank: number; degree: number; weighted_degree: number; betweenness: number; closeness: number; community: number | null; core: number; external_degree: number; community_pagerank?: number; bridge_communities?: number[] };
export type CommunityScore = { community: number; size: number; internal_edges: number; external_edges: number; density: number; representatives: unknown[] };
export type GraphStats = { snapshot_id: string; nodes: number; relationships: number; semantic_relationships: number; policy_relationships: number; node_types: Record<string, number>; eligibility: Record<string, number> };
export type Overview = { graph: GraphStats; available: boolean; network: Record<string, number> | null; rankings: ArtistScore[]; communities: CommunityScore[]; small_world: Record<string, string>[]; preview?: GraphData; modularity?: number };
export type ArtistProfile = { artist: NodeRow; counts: Record<string, number>; groups: Record<string, { node: NodeRow; relations: EdgeRow[] }[]>; credits: { node: NodeRow; product: NodeRow; relation: EdgeRow }[]; sources: string[]; biography: { text: string; title: string; url: string; source_rights: string } | null; topic_groups: Record<string, {node: NodeRow; relation: EdgeRow}[]> };
export type Partner = EdgeRow & { partner: NodeRow; metrics?: ArtistScore };
export const number = (value: number | null | undefined, digits = 0) => value == null ? "—" : new Intl.NumberFormat("vi-VN", { maximumFractionDigits: digits }).format(value);
export const nodeNames: Record<string, string> = { Artist: "Nghệ sĩ", Song: "Bài hát", Album: "Album", Collective: "Nhóm nhạc", Competition: "Cuộc thi", Genre: "Thể loại" };
export const relationNames: Record<string, string> = { RELEASED: "Phát hành", PRODUCED: "Sản xuất", SONGWRITER_OF: "Sáng tác", PERFORMED: "Biểu diễn", FEATURED_ON: "Góp giọng", CONTESTANT_IN: "Thí sinh", COACH_IN: "Huấn luyện viên", JUDGE_IN: "Giám khảo", AFFILIATED_WITH: "Tham gia nhóm", COACHED_BY: "Được hướng dẫn bởi", CONTAINS: "Bao gồm", HAS_GENRE: "Thuộc thể loại", STAGE_OF: "Vòng thi", SHARED_PRODUCTS: "Sản phẩm chung", CATALOG_ASSOCIATION: "Khám phá catalogue" };
nodeNames.Organization = "Tổ chức âm nhạc";
Object.assign(relationNames, { WROTE_EXCLUSIVELY_FOR: "Sáng tác riêng cho", PERFORMED_WITH: "Biểu diễn cùng", MEMBER_OF: "Thành viên nhóm", CO_FOUNDED_GROUP_WITH: "Đồng sáng lập nhóm", MANAGED_BY: "Trực thuộc quản lý", SIGNED_TO_LABEL: "Gắn với hãng đĩa" });

const apiRoot = "/api/v1";
export function query(path: string, params: Record<string, string | number | null | undefined> = {}) {
  const url = new URL(apiRoot + path, location.origin);
  for (const [key, value] of Object.entries(params)) {
    if (value != null && value !== "") url.searchParams.set(key, String(value));
  }
  return url.pathname + url.search;
}

export async function receive<T>(url: string, options?: RequestInit): Promise<T> {
  const response = await fetch(url, options);
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(typeof body?.detail === "string" ? body.detail : "Yêu cầu không hợp lệ hoặc máy chủ chưa sẵn sàng.");
  }
  return body;
}

export function useResource<T>(url: string | null) {
  const [state, setState] = useState<{ url: string | null; value: T | null; error: string | null }>({ url: null, value: null, error: null });
  useEffect(() => {
    if (!url) return;
    const signal = new AbortController();
    receive<T>(url, { signal: signal.signal }).then(
      (value) => setState({ url, value, error: null }),
      (error: Error) => { if (error.name !== "AbortError") setState({ url, value: null, error: error.message }); },
    );
    return () => signal.abort();
  }, [url]);
  return url && state.url === url ? { ...state, loading: false } : { value: null, error: null, loading: Boolean(url) };
}
