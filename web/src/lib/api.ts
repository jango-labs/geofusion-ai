// Typed, minimal client for the local GeoFusion API (same-origin via Next rewrite).
export type DataState = "live" | "cached" | "historical" | "simulated" | "forecast" | "ai-inferred" | "unavailable";
export interface Param { key: string; label: string; type: "number" | "select" | "bool" | "multi"; default: any; min?: number; max?: number; step?: number; options?: any[]; max_items?: number }
export interface Card { key: string; icon: string; title: string; question: string; geography: string; sources: string[]; capabilities: string[]; ai_capabilities: string[]; outputs: string[]; params: Param[]; live: boolean; query_id: string;
  status: { state: DataState; label: string; detail: string; live_available?: boolean } }
export interface Metric { key: string; label: string; value: number | string | null; unit: string; note: string; calc?: string | null; evidence: string[]; bounds?: [number, number] | null }
export interface LayerSpec { id: string; title: string; geojson: GeoJSON.FeatureCollection; geometry_type: string; style: Record<string, any>; state: DataState; source_id: string; count: number; attribution: string; observed_range: string; note: string;
  legend: { label: string; color: string }[]; default_visible: boolean; opacity: number;
  group?: string; resolution?: string; license?: string; source_url?: string; as_of?: string; retrieved_at?: string | null; bbox?: number[] | null; region?: string }
export interface Table { id: string; title: string; columns: { key: string; label: string }[]; rows: Record<string, any>[]; note: string; row_geometry_layer?: string | null }
export interface Chart { id: string; title: string; type: "bar" | "line" | "scatter" | "hbar"; x_label: string; y_label: string; categories: string[]; series: { name: string; data: any[] }[]; note: string; bands: { from: string; to: string }[] }
export interface Evidence { id: string; claim: string; kind: string; source_id: string; record_ids: string[]; observed_at?: string | null; retrieved_at?: string | null; calc?: string | null; url?: string | null; state: string }
export interface Calc { id: string; name: string; method: string; parameters: any; inputs: any; outputs: any }
export interface SourceRef { source_id: string; name: string; url: string; license: string; attribution: string; state: DataState; retrieved_at?: string | null; as_of: string; records: number; pack?: string | null; notes: string[] }
export interface Bundle { execution_id: string; template_key: string | null; title: string; question: string; mode: string; data_state: DataState; viewport: { bbox: number[] | null; no_map?: boolean }; time_range: { start?: string; end?: string };
  layers: LayerSpec[]; metrics: Metric[]; tables: Table[]; charts: Chart[]; evidence: Evidence[]; calculations: Calc[]; sources: SourceRef[]; warnings: string[]; limitations: string[]; methodology: string[]; tool_calls: any[];
  params: Record<string, any>; narrative: any; degraded: { component: string; state: string; message: string; manual_files?: any } | null; trace?: any; media: Record<string, any>; started_at: string; finished_at: string; duration_ms: number; investigate: any[] }

async function j<T>(r: Response): Promise<T> {
  if (!r.ok) { let m = r.statusText; try { const d = await r.json(); m = d.detail || d.error || m; } catch {} throw new Error(typeof m === "string" ? m : JSON.stringify(m)); }
  return r.json();
}
const post = (u: string, body?: any) => fetch(u, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body ?? {}) });
export const api = {
  domainMap: (d: string) => fetch(`/api/domain/${d}/map`).then(j<any>),
  cards: () => fetch("/api/cards").then(j<Card[]>),
  system: () => fetch("/api/system").then(j<any>),
  sources: () => fetch("/api/sources").then(j<any>),
  checkSource: (id: string) => post(`/api/sources/${id}/check`).then(j<any>),
  runCard: (key: string, params: any = {}, mode = "offline") => post(`/api/run/card/${key}`, { params, mode }).then(j<Bundle>),
  ask: (question: string, mode = "offline") => post("/api/ask", { question, mode }).then(j<any>),
  execution: (id: string) => fetch(`/api/executions/${id}`).then(j<any>),
  executions: () => fetch("/api/executions?limit=8").then(j<any[]>),
  narrative: (id: string) => post(`/api/executions/${id}/narrative`).then(j<any>),
  surprise: () => fetch("/api/surprise").then(j<any>),
  reset: () => post("/api/reset").then(j<any>),
  queries: (q = "") => fetch(`/api/queries?q=${encodeURIComponent(q)}`).then(j<any[]>),
  createQuery: (b: any) => post("/api/queries", b).then(j<any>),
  updateQuery: (id: string, b: any) => fetch(`/api/queries/${id}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) }).then(j<any>),
  deleteQuery: (id: string) => fetch(`/api/queries/${id}`, { method: "DELETE" }).then(j<any>),
  duplicateQuery: (id: string) => post(`/api/queries/${id}/duplicate`).then(j<any>),
  runQuery: (id: string, params: any = {}, mode = "offline") => post(`/api/queries/${id}/run`, { params, mode }).then(j<Bundle>),
  live: (layer: string, bbox: number[], extra = "") => fetch(`/api/live/${layer}?bbox=${bbox.join(",")}${extra}`).then(j<any>),
  investigateLive: (fetch_ids: string[], layer_id: string, feature_id: string) => post("/api/investigate/live", { fetch_ids, layer_id, feature_id }).then(j<any>),
  av: {
    live: (bbox: number[], client: string, since?: string, force = false) => fetch(`/api/aviation/live?bbox=${bbox.map(x => Math.round(x * 1000) / 1000).join(",")}&client=${client}${since !== undefined ? `&since=${encodeURIComponent(since)}` : ""}${force ? "&force=true" : ""}`).then(j<any>),
    status: () => fetch("/api/aviation/status").then(j<any>), search: (q: string) => fetch(`/api/aviation/search?q=${encodeURIComponent(q)}`).then(j<any>),
    aircraft: (hex: string, minutes = 60) => fetch(`/api/aviation/aircraft/${hex}?minutes=${minutes}`).then(j<any>), position: (hex: string) => fetch(`/api/aviation/position/${hex}`).then(j<any>),
    trail: (hex: string, minutes: number) => fetch(`/api/aviation/trail/${hex}?minutes=${minutes}`).then(j<any>), replay: (bbox: number[], minutes: number) => fetch(`/api/aviation/replay?bbox=${bbox.join(",")}&minutes=${minutes}`).then(j<any>),
    analyze: (hex: string, window_min: number, overlays: string[]) => post("/api/aviation/analyze", { hex, window_min, overlays }).then(j<any>), config: (retention_min: number) => post("/api/aviation/config", { retention_min }).then(j<any>),
  },
  trail: (source: string, ext: string) => fetch(`/api/trail/${source}/${ext}`).then(j<any>),
  investigate: (execution_id: string, layer_id: string, feature_id: string) => post("/api/investigate", { execution_id, layer_id, feature_id }).then(j<any>),
  cases: () => fetch("/api/cases").then(j<any[]>),
  case: (id: string) => fetch(`/api/cases/${id}`).then(j<any>),
  updateCase: (id: string, b: any) => fetch(`/api/cases/${id}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) }).then(j<any>),
  deleteCase: (id: string) => fetch(`/api/cases/${id}`, { method: "DELETE" }).then(j<any>),
  addToCase: (id: string, b: any) => post(`/api/cases/${id}/items`, b).then(j<any>),
  caseEdge: (id: string, b: any) => post(`/api/cases/${id}/relationships`, b).then(j<any>),
  delEntity: (id: string, e: string) => fetch(`/api/cases/${id}/entities/${e}`, { method: "DELETE" }).then(j<any>),
  delEdge: (id: string, r: string) => fetch(`/api/cases/${id}/relationships/${r}`, { method: "DELETE" }).then(j<any>),
  hypotheses: (id: string) => post(`/api/cases/${id}/hypotheses`).then(j<any>),
  setHyp: (id: string, h: string, status: string) => fetch(`/api/cases/${id}/hypotheses/${h}`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ status }) }).then(j<any>),
  caseReport: (id: string) => post(`/api/cases/${id}/report`).then(j<any>),
  execReport: (id: string) => post(`/api/executions/${id}/report`).then(j<any>),
  reports: () => fetch("/api/reports").then(j<any[]>),
  backup: () => post("/api/backup").then(j<any>),
  cvSamples: () => fetch("/api/cv/samples").then(j<any[]>),
  cvDetect: (file: File, conf: number) => { const f = new FormData(); f.append("file", file); return fetch(`/api/cv/detect?conf=${conf}`, { method: "POST", body: f }).then(j<any>); },
  cvCaption: (annotated: string) => post("/api/cv/caption", { annotated }).then(j<any>),
};
export const fmt = (v: any) => typeof v === "number" ? (Math.abs(v) >= 1000 ? Math.round(v).toLocaleString() : String(Math.round(v * 100) / 100)) : v ?? "—";
export const ageText = (iso?: string | null) => { if (!iso) return "—"; const s = (Date.now() - new Date(iso).getTime()) / 1000; if (s < 90) return `${Math.round(s)} s ago`; if (s < 5400) return `${Math.round(s / 60)} min ago`; if (s < 172800) return `${Math.round(s / 3600)} h ago`; return `${Math.round(s / 86400)} d ago`; };
