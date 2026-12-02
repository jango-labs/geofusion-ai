"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Banner } from "@/components/ui";
export default function Page() {
  const [rows, setRows] = useState<any[] | null>(null); useEffect(() => { api.reports().then(setRows); }, []);
  return <div className="page"><div><div className="t-label">Briefings</div><h1>Reports</h1><p style={{ color: "var(--mist)", maxWidth: 760, margin: "6px 0 0" }}>Self-contained HTML briefings (title, region, sources, timestamps, maps, charts, tables, calculations, AI interpretation, caveats, reproducibility). Open one and use <b>Print / Save as PDF</b> in your browser.</p></div>
    {rows?.length === 0 && <Banner kind="info">No reports yet — press <b>Export Report</b> in any scenario or case.</Banner>}
    <div className="tbl-wrap"><table className="tbl"><thead><tr><th>Title</th><th>Created</th><th>Kind</th><th /></tr></thead><tbody>{(rows || []).map(r => <tr key={r.id} data-testid="report-row"><td>{r.title}</td><td>{new Date(r.created_at).toLocaleString()}</td><td>{r.case_id ? "investigation" : "scenario"}</td><td><a className="btn sm" href={`/api/reports/${r.id}.html`} target="_blank" rel="noopener noreferrer">Open</a></td></tr>)}</tbody></table></div></div>;
}
