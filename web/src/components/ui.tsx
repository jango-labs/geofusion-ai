"use client";
import { ReactNode } from "react";
import { DataState, fmt } from "@/lib/api";
import type { Metric } from "@/lib/api";

export const STATE_TEXT: Record<string, string> = { live: "Live", cached: "Cached", historical: "Historical", simulated: "Simulated", forecast: "Forecast", "ai-inferred": "AI-inferred", unavailable: "Unavailable", error: "Error" };
export function StateBadge({ s, label }: { s: DataState | string; label?: string }) { return <span className={`state ${s}`} title={`Data state: ${STATE_TEXT[s] || s}`}>{label || STATE_TEXT[s] || s}</span>; }
export function Banner({ kind, children }: { kind: "warn" | "err" | "info" | "ok"; children: ReactNode }) { return <div className={`banner ${kind}`} role={kind === "err" ? "alert" : "status"}><div>{children}</div></div>; }
export function Skeleton({ h = 18, w = "100%" }: { h?: number; w?: string | number }) { return <div className="skeleton" style={{ height: h, width: w }} aria-hidden />; }

export function MetricCard({ m, onCite }: { m: Metric; onCite?: (id: string) => void }) {
  const val = typeof m.value === "number" ? fmt(m.value) : (m.value ?? "—");
  const unavailable = m.value === "unavailable";
  return <div className="metric" data-testid={`metric-${m.key}`}>
    <div className="v" style={unavailable ? { color: "var(--danger)", fontSize: "1.1rem" } : undefined}>{val}{m.unit && <small>{m.unit}</small>}</div>
    <div className="l">{m.label}</div>
    {m.bounds && <div className="rng num">range {fmt(m.bounds[0])} – {fmt(m.bounds[1])}</div>}
    {m.note && <div className="n">{m.note}</div>}
    {(m.evidence?.length > 0 || m.calc) && <div className="cite">{m.evidence.map(e => <button key={e} onClick={() => onCite?.(e)} aria-label={`Show evidence ${e}`}>{e}</button>)}{m.calc && <button onClick={() => onCite?.(m.calc!)} aria-label={`Show calculation ${m.calc}`}>{m.calc}</button>}</div>}
  </div>;
}

export function CapChips({ items }: { items: string[] }) { return <div className="row" style={{ display: "flex", flexWrap: "wrap", gap: 5 }}>{items.map(c => <span key={c} className="chip cap">{c}</span>)}</div>; }
export function Toast({ msg, error, onClose }: { msg: string; error?: boolean; onClose: () => void }) { return <div className={`toast ${error ? "error" : ""}`} role="status" onClick={onClose}>{msg}</div>; }

export function DataTable({ cols, rows, onRow, selected, max = 80 }: { cols: { key: string; label: string }[]; rows: Record<string, any>[]; onRow?: (r: Record<string, any>) => void; selected?: string | null; max?: number }) {
  return <div className="tbl-wrap"><table className="tbl"><thead><tr>{cols.map(c => <th key={c.key}>{c.label}</th>)}</tr></thead><tbody>
    {rows.slice(0, max).map((r, i) => <tr key={i} className={onRow ? `click ${selected && r._id === selected ? "sel" : ""}` : ""} onClick={() => onRow?.(r)} tabIndex={onRow ? 0 : undefined} onKeyDown={e => { if (onRow && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); onRow(r); } }}>
      {cols.map(c => <td key={c.key} className="num">{typeof r[c.key] === "number" ? fmt(r[c.key]) : (r[c.key] ?? "—")}</td>)}</tr>)}
    {rows.length === 0 && <tr><td colSpan={cols.length} className="t-meta">No rows — the filters matched nothing, or the source returned no data.</td></tr>}
  </tbody></table></div>;
}
