"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Banner } from "@/components/ui";
export default function Page() {
  const [sys, setSys] = useState<any>(null); const [msg, setMsg] = useState<string | null>(null);
  useEffect(() => { api.system().then(setSys); }, []);
  if (!sys) return <div className="page" role="status">Loading…</div>;
  return <div className="page"><div><div className="t-label">System</div><h1>Settings</h1></div>
    <section className="card" style={{ display: "grid", gap: 6 }}><h3>Runtime</h3>
      <div>Bound to <code>{sys.host}</code> · API port {sys.api_port} · UI port {sys.ui_port} · {sys.platform} · Python {sys.python} · uptime {Math.round(sys.uptime_s / 60)} min</div>
      <div>Local AI (Ollama): {sys.ollama.up ? <b>running</b> : <b style={{ color: "var(--warn)" }}>not reachable</b>} · model <code>{sys.ollama.model}</code> {sys.ollama.model_present ? "present" : "missing"} · installed: {sys.ollama.models.join(", ") || "—"}</div>
      <div className="t-meta">Change the model with <code>GEOFUSION_OLLAMA_MODEL</code> before starting. GeoFusion never pulls or deletes Ollama models.</div></section>
    <section className="card" style={{ display: "grid", gap: 6 }}><h3>Disk footprint</h3>
      <div>Data packs {sys.disk.packs_mb} MB · models {sys.disk.models_mb} MB · HTTP cache {sys.disk.http_cache_mb} MB (quota {sys.disk.cache_quota_mb} MB) · runtime (db, exports) {sys.disk.runtime_mb} MB · free on volume {sys.disk.free_gb} GB</div></section>
    <section className="card" style={{ display: "grid", gap: 8 }}><h3>Backup</h3><div className="t-meta">Exports saved queries, cases, relationships, evidence and notes as JSON (featured queries are rebuilt automatically).</div>
      <div style={{ display: "flex", gap: 8 }}><button className="btn" onClick={async () => { const r = await api.backup(); setMsg(`Saved ${r.file} — ${r.cases} case(s), ${r.queries} custom query(ies)`); }} data-testid="backup">Create local backup</button><a className="btn" href="/api/backup/export" download>Download JSON</a></div>
      {msg && <Banner kind="ok">{msg}</Banner>}</section>
    <section className="card"><h3>Privacy & scope</h3><ul style={{ margin: 0, paddingLeft: 18 }}><li>No voter-level data, no facial recognition, no image geolocation by guessing.</li><li>No cloud AI, no telemetry, no paid services; outbound requests only to the allow-listed public data hosts listed in Sources / Health.</li><li>No remote access or Tailscale exposure is configured; enabling it needs your explicit decision.</li></ul></section></div>;
}
