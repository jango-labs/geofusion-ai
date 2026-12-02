"use client";
import { useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { api, ageText } from "@/lib/api";
import { StateBadge, Banner } from "@/components/ui";
export default function Page() {
  const [s, setS] = useState<any>(null); const [res, setRes] = useState<Record<string, any>>({}); const [busy, setBusy] = useState<string | null>(null);
  const load = () => api.sources().then(setS); useEffect(() => { load(); }, []);
  async function probe(id: string) { setBusy(id); try { const r = await api.checkSource(id); setRes(x => ({ ...x, [id]: r })); load(); } catch (e: any) { setRes(x => ({ ...x, [id]: { checked: true, ok: false, error: e.message } })); } setBusy(null); }
  if (!s) return <div className="page" role="status">Loading sources…</div>;
  return <div className="page"><div><div className="t-label">Operations</div><h1>Sources / Health</h1><p style={{ color: "var(--mist)", maxWidth: 820, margin: "6px 0 0" }}>Every provider adapter with its licence, coverage, authentication need, latest successful fetch and error state. A provider outage is shown as <StateBadge s="unavailable" /> — never as “no events”.</p></div>
    <div className="tbl-wrap" style={{ maxHeight: "none" }}><table className="tbl" data-testid="sources-table"><thead><tr><th>Source</th><th>Coverage</th><th>Licence / attribution</th><th>Auth</th><th>Last OK</th><th>Status</th><th /></tr></thead><tbody>
      {s.adapters.map((a: any) => <tr key={a.id} data-testid={`src-${a.id}`}><td><b>{a.name}</b><div className="t-meta"><a href={a.docs_url || a.url} target="_blank" rel="noopener noreferrer">docs ↗</a> · {a.cadence_note || (a.refresh_interval_s ? `refresh ≥ ${a.refresh_interval_s}s` : "")}</div></td><td>{a.coverage}</td><td>{a.license}<div className="t-meta">{a.attribution}</div></td>
        <td>{a.auth === "none" ? "none" : <span className="chip" style={{ color: a.auth_status === "ok" ? "var(--ok)" : "var(--warn)" }}>{a.auth.replace("_", " ")}{a.auth_status === "missing_key" ? " · key missing" : ""}</span>}</td>
        <td className="num">{a.last_ok_at ? ageText(a.last_ok_at) : "never (this session store)"}</td>
        <td>{a.last_error ? <span className="state unavailable" title={a.last_error}>error</span> : a.last_ok_at ? <StateBadge s={a.last_state === "live" ? "live" : "cached"} /> : <span className="t-meta">not yet fetched</span>}{a.last_error && <div className="t-meta">{a.last_error.slice(0, 70)}</div>}{res[a.id]?.checked && <div className="t-meta">{res[a.id].ok ? `✓ ${res[a.id].count} records in ${res[a.id].ms} ms (${res[a.id].state})` : `✗ ${res[a.id].error}`}</div>}</td>
        <td><button className="btn sm" onClick={() => probe(a.id)} disabled={busy === a.id} aria-label={`Check ${a.name}`}><RefreshCw size={13} className={busy === a.id ? "spin" : ""} />Check</button></td></tr>)}</tbody></table></div>
    <h2>Credentials & manual steps</h2>{s.missing_credentials.map((m: any) => <Banner key={m.source} kind="warn"><b>{m.source}</b> — {m.how}</Banner>)}
    <h2>Bundled data packs (offline fixtures)</h2><div className="tbl-wrap" style={{ maxHeight: "none" }}><table className="tbl"><thead><tr><th>Pack / file</th><th>Source</th><th>State</th><th>As of</th><th>Records</th><th>Licence</th></tr></thead><tbody>{s.pack_files.map((p: any, i: number) => <tr key={i}><td>{p.pack}/{p.file}</td><td>{p.source_id}</td><td><StateBadge s={p.state} /></td><td>{String(p.as_of).slice(0, 25)}</td><td className="num">{p.records ?? "—"}</td><td>{p.license}</td></tr>)}</tbody></table></div></div>;
}
