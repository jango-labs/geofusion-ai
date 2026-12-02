"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Banner } from "@/components/ui";
export default function Page() {
  const [rows, setRows] = useState<any[] | null>(null); const [q, setQ] = useState("");
  useEffect(() => { api.cases().then(setRows); }, []);
  const shown = (rows || []).filter(r => (r.title + r.summary + r.tags.join(" ")).toLowerCase().includes(q.toLowerCase()));
  return <div className="page"><div><div className="t-label">Workspace</div><h1>Investigations</h1><p style={{ color: "var(--mist)", maxWidth: 760, margin: "6px 0 0" }}>Saved cases link source-backed entities, events, a map, an evidence timeline and a relationship graph. Open one by pressing <b>Investigate</b> on any map feature or table row in a scenario or the Live Map.</p></div>
    <input placeholder="Search cases" value={q} onChange={e => setQ(e.target.value)} aria-label="Search cases" style={{ maxWidth: 360 }} />
    {rows === null && <div role="status">Loading…</div>}
    {rows?.length === 0 && <Banner kind="info">No investigations yet. Run <Link href="/run/aviation_weather">Aviation + Weather</Link> or <Link href="/run/quake_infrastructure">Earthquake + Infrastructure</Link>, select a feature and press Investigate.</Banner>}
    <div className="hero-grid">{shown.map(r => <Link key={r.id} href={`/investigations/${r.id}`} className="card link" data-testid="case-card" style={{ textDecoration: "none" }}><h3>{r.title}</h3><div className="t-meta" style={{ margin: "4px 0 8px" }}>{r.summary.slice(0, 140)}</div>
      <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}><span className="chip">{r.entity_count} entities</span><span className="chip">{r.edge_count} relationships</span>{r.tags.map((t: string) => <span key={t} className="chip cap">{t}</span>)}</div><div className="t-meta" style={{ marginTop: 6 }}>updated {new Date(r.updated_at).toLocaleString()}</div></Link>)}</div></div>;
}
