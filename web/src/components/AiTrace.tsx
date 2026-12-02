"use client";
import { Cpu } from "lucide-react";
import { StateBadge } from "./ui";

const ORIGIN: Record<string, string> = { featured_card: "Predefined demo (card)", ask: "Ask GeoFusion (natural language)", saved_query: "Saved query re-run", custom_plan: "Custom tool plan (API)", flight_analysis: "Analyze Flight (Live Aviation)" };
const DECIDER: Record<string, string> = { user_initiated_analysis: "You started the analysis (fixed plan)", fixed_workflow: "Fixed workflow configuration", local_model: "Local AI model", "keyword_router (model proposal overridden)": "Keyword router (AI proposal overridden)", keyword_router: "Deterministic keyword router", saved_definition: "Saved definition", user_authored_plan: "User-authored plan" };

export function narrativeStatus(n: any) {
  if (!n) return { status: "not_requested_yet" };
  if (n.available) return { status: "generated", model: n.model, latency_ms: n.latency_ms, attempts: n.attempts, checks_passed: n.checks };
  if (n.rejected_reason) return { status: "withheld_failed_checks", reason: n.rejected_reason };
  return { status: "unavailable", reason: n.reason };
}
const NAR_TEXT: Record<string, string> = { generated: "generated and validated", withheld_failed_checks: "withheld — failed grounding checks", unavailable: "unavailable (results unaffected)", not_requested_yet: "not generated yet", generating: "being generated now" };
const kv = (o: any) => Object.entries(o || {}).map(([k, v]) => `${k}=${typeof v === "object" ? JSON.stringify(v) : String(v)}`).join(" · ");

export default function AiTrace({ trace, narrative }: { trace: any; narrative: any }) {
  if (!trace || !trace.workflow) return null;
  const r = trace.routing, n = narrative ?? trace.narrative; const ex = trace.execution; const model = r.decided_by === "local_model";
  return <details data-testid="ai-trace" style={{ border: "1px solid var(--line)", borderRadius: 12, background: "var(--abyss-0)" }}>
    <summary style={{ cursor: "pointer", padding: "10px 12px", display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}><Cpu size={14} color="var(--aqua)" aria-hidden />
      <span className="t-label" style={{ color: "var(--mist)" }}>AI Execution Trace</span>
      <span className="chip">{DECIDER[r.decided_by] || r.decided_by}</span><span className="t-meta">{trace.tools.length} tool{trace.tools.length === 1 ? "" : "s"} · {ex.duration_ms} ms · narrative {NAR_TEXT[n.status]}</span></summary>
    <div style={{ padding: "0 12px 12px", display: "grid", gap: 10, fontSize: ".8rem" }}>
      <section aria-label="Request and decision"><div className="t-label">1 · Request & who decided what</div>
        <div><b>Origin:</b> {ORIGIN[trace.origin] || trace.origin}{trace.request.text && <> · <b>Request:</b> “{trace.request.text}”</>}</div>
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8, marginTop: 6 }}>
          <div className="panel" style={{ padding: 8 }}><div className="t-label">Fixed configuration</div><div className="t-meta">Workflow code, dataset list, tool allow-list, limits, validation rules{!model ? <>, <b>and the workflow choice itself</b></> : ""}.</div></div>
          <div className="panel" style={{ padding: 8 }}><div className="t-label">Local AI decisions</div>
            {model ? <div className="t-meta"><b>{r.model}</b> chose workflow <code>{r.model_selected_workflow}</code> and proposed parameters <code>{kv(r.model_proposed_parameters)}</code> in {r.planner_latency_ms} ms. Its one-sentence rationale: “{r.model_rationale}”</div>
              : <div className="t-meta">None for workflow selection. {r.decided_by === "keyword_router (model proposal overridden)" ? `The model proposed ${r.model_selected_workflow ?? "no workflow"}; the keyword router (${r.keyword_router_workflow}) was used instead.` : r.explanation}</div>}
            <div className="t-meta">The model is also used afterwards to write the narrative (see step 8).</div></div></div>
        {(r.notes || []).map((w: string, i: number) => <div key={i} className="t-meta">• {w}</div>)}</section>
      <section aria-label="Workflow and parameters"><div className="t-label">2 · Workflow & validated parameters</div>
        <div><b>{trace.workflow.title}</b> <span className="t-meta">({trace.workflow.kind}; fixed steps: {trace.workflow.fixed_steps.join(" → ") || "—"})</span></div>
        <div className="t-meta">Final validated: <code>{kv(trace.parameters.final_validated) || "none"}</code></div>
        <div className="t-meta">Parameter origin — model-proposed: {trace.parameters.origin.model_proposed_then_validated.join(", ") || "—"} · changed by you: {trace.parameters.origin.user_modified.join(", ") || "—"} · defaults: {trace.parameters.origin.defaults.join(", ") || "—"}</div></section>
      <section aria-label="Geography and time"><div className="t-label">3 · Geography & time</div>
        <div className="t-meta">{trace.geography_time.geography_label || "—"} · bbox <code>{trace.geography_time.bbox ? trace.geography_time.bbox.map((x: number) => (Math.round(x * 100) / 100)).join(", ") : "none (no map)"}</code> · time {trace.geography_time.time_range ? `${trace.geography_time.time_range.start?.slice(0, 16)} → ${trace.geography_time.time_range.end?.slice(0, 16)}` : "as-of dates per source"} · mode {trace.geography_time.mode} · <StateBadge s={trace.geography_time.data_state} />{trace.geography_time.evaluation_note && <> · {trace.geography_time.evaluation_note}</>}</div></section>
      {trace.analysis && <section aria-label="Aircraft observations and layers" data-testid="trace-flight"><div className="t-label">3b · Aircraft observations &amp; layers used</div>
        <div className="t-meta">Aircraft <code>{trace.analysis.hex}</code>{trace.analysis.callsign ? ` (${trace.analysis.callsign})` : ""} · {trace.analysis.observations} retained observation(s) from {trace.analysis.observation_sources.join(", ")} · {String(trace.analysis.first_observation).slice(11, 19)}Z → {String(trace.analysis.last_observation).slice(11, 19)}Z (window {trace.analysis.window_min} min)</div>
        <div className="t-meta">Weather layer evaluated: {trace.analysis.weather_layer} ({trace.analysis.weather_state}, retrieved {String(trace.analysis.weather_retrieved_at).slice(11, 19)}Z) · display-only overlays selected (not used in calculations): {trace.analysis.overlays_selected_display_only.join(", ") || "none"}</div></section>}
      <section aria-label="Data sources"><div className="t-label">4 · Data sources used</div>
        {trace.sources.map((s: any) => <div key={s.id} className="t-meta"><StateBadge s={s.state} /> <b>{s.id}</b> · {s.records.toLocaleString()} records · as of {String(s.as_of).slice(0, 19) || "—"}{s.retrieved_at ? ` · retrieved ${s.retrieved_at.slice(0, 19)}Z` : ""}</div>)}</section>
      <section aria-label="Deterministic tools"><div className="t-label">5 · Deterministic tools invoked (no AI)</div>
        <div className="tbl-wrap" style={{ maxHeight: 220 }}><table className="tbl"><thead><tr><th>#</th><th>Tool</th><th>Result</th><th>ms</th></tr></thead><tbody>{trace.tools.map((t: any, i: number) => <tr key={i}><td>{i + 1}</td><td><code>{t.tool}</code></td><td>{t.summary}</td><td className="num">{t.ms}</td></tr>)}</tbody></table></div></section>
      <section aria-label="Execution and results"><div className="t-label">6–7 · Execution status & result counts</div>
        <div className="t-meta">Status <b>{ex.status}</b> · {ex.duration_ms} ms · {ex.warnings} warning(s){ex.degraded ? ` · degraded: ${ex.degraded}` : ""} · {trace.results.metrics} metrics · {trace.results.tables.map((t: any) => `${t.rows} rows (${t.title.slice(0, 28)})`).join("; ") || "no tables"} · {trace.results.charts} chart(s) · {trace.results.evidence} evidence · {trace.results.calculations} calculation(s)</div>
        <div className="t-meta">Layers: {trace.results.layers.map((l: any) => `${l.title} ${l.features}`).join(" · ") || "none"}</div></section>
      <section aria-label="Narrative"><div className="t-label">8 · Narrative generation</div>
        <div className="t-meta"><b>{NAR_TEXT[n.status]}</b>{n.model ? ` · ${n.model}` : ""}{n.latency_ms ? ` · ${(n.latency_ms / 1000).toFixed(1)} s` : ""}{n.attempts ? ` · ${n.attempts} attempt(s)` : ""}{n.checks_passed ? ` · checks: ${n.checks_passed.join("; ")}` : ""}{n.reason ? ` · ${n.reason}` : ""}</div></section>
      <section aria-label="Attribution"><div className="t-label">9 · Source attribution</div>
        {trace.attribution.map((a: any) => <div key={a.source} className="t-meta"><b>{a.source}</b> — {a.attribution || "—"} · {a.licence || "—"}</div>)}</section>
      <div className="t-meta" style={{ borderTop: "1px solid var(--line)", paddingTop: 6 }}>{trace.note}</div>
    </div></details>;
}
