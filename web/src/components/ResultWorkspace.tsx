"use client";
import { useMemo, useState, useEffect, useCallback } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { ArrowLeft, Search, Save, FileText, Sliders, Radio, Layers, Crosshair, X, Radar } from "lucide-react";
import MapView, { BaseMode, Picked, flyTo } from "./MapView";
import ChartView from "./Chart";
import Narrative from "./Narrative";
import Replay from "./Replay";
import MapTools from "./MapTools";
import NowcoastPanel, { useNowcoast } from "./NowcoastPanel";
import AiTrace, { narrativeStatus } from "./AiTrace";
import { Banner, CapChips, DataTable, MetricCard, StateBadge, Toast } from "./ui";
import { api, Bundle, Card, ageText, fmt } from "@/lib/api";

const TYPE_LAYER: Record<string, string[]> = { aircraft: ["aircraft_hits", "aircraft"], vessel: ["vessels"], warning: ["warnings"], hospital: ["hospitals"], earthquake: ["mainshock", "aftershocks"], thermal_detection: ["fire"], region: ["buffer", "cd118"], locality: ["tracts"], tract: ["tracts"] };

function ParamEditor({ card, values, onChange }: { card: Card; values: Record<string, any>; onChange: (k: string, v: any) => void }) {
  return <div style={{ display: "grid", gap: 10 }}>
    {card.params.length === 0 && <div className="t-meta">This scenario has no adjustable parameters.</div>}
    {card.params.map(p => <label key={p.key} className="field"><span className="t-label">{p.label}</span>
      {p.type === "number" && <input type="number" min={p.min} max={p.max} step={p.step} value={values[p.key] ?? p.default} onChange={e => onChange(p.key, Number(e.target.value))} />}
      {p.type === "select" && <select value={String(values[p.key] ?? p.default)} onChange={e => onChange(p.key, e.target.value)}>{p.options!.map(o => <option key={String(o)} value={String(o)}>{String(o)}</option>)}</select>}
      {p.type === "bool" && <input type="checkbox" checked={Boolean(values[p.key] ?? p.default)} onChange={e => onChange(p.key, e.target.checked)} style={{ width: 20, height: 20 }} />}
      {p.type === "multi" && <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>{p.options!.map(o => { const cur: any[] = (values[p.key] ?? p.default).map(String); const on = cur.includes(String(o));
        return <button key={String(o)} type="button" className="chip" aria-pressed={on} style={{ cursor: "pointer", background: on ? "var(--kelp)" : "transparent", color: on ? "#fff" : undefined, borderColor: on ? "var(--aqua)" : undefined }}
          onClick={() => { const next = on ? cur.filter(x => x !== String(o)) : [...cur, String(o)]; if (next.length && next.length <= (p.max_items ?? 12)) onChange(p.key, typeof p.default[0] === "number" ? next.map(Number) : next); }}>{String(o)}</button>; })}</div>}
    </label>)}
  </div>;
}

export default function ResultWorkspace({ bundle, card, onRun, onBack, backLabel = "Back to Discovery", running }: { bundle: Bundle; card?: Card; onRun?: (params: any, mode: "offline" | "live") => void; onBack?: () => void; backLabel?: string; running?: boolean }) {
  const router = useRouter();
  const [visible, setVisible] = useState<Record<string, boolean>>({}); const [opacity, setOpacity] = useState<Record<string, number>>({});
  const [base, setBase] = useState<BaseMode>("offline"); const [tab, setTab] = useState("results"); const [sel, setSel] = useState<{ layerId: string; id: string; props: any } | null>(null);
  const [draft, setDraft] = useState<Record<string, any>>(bundle.params); const [showMod, setShowMod] = useState(false); const [toast, setToast] = useState<{ m: string; e?: boolean } | null>(null);
  const [narr, setNarr] = useState<{ n: any; busy: boolean }>({ n: null, busy: false }); const [focusEv, setFocusEv] = useState<string | null>(null); const [layersOpen, setLayersOpen] = useState(() => typeof window === "undefined" || window.innerWidth >= 1500);
  useEffect(() => { setDraft(bundle.params); setSel(null); setVisible(Object.fromEntries(bundle.layers.map(l => [l.id, l.default_visible]))); }, [bundle.execution_id]);  // eslint-disable-line
  useEffect(() => { if (!toast) return; const t = setTimeout(() => setToast(null), 5000); return () => clearTimeout(t); }, [toast]);

  const findFeature = useCallback((layerId: string, id: string) => bundle.layers.find(l => l.id === layerId)?.geojson.features.find(f => String(f.properties?._id) === id || String(f.properties?._id).startsWith(id + "@")), [bundle]);
  const selectFeature = useCallback((layerId: string, id: string, pan = true) => {
    const f = findFeature(layerId, id); if (!f) return false;
    const rid = String(f.properties?._id); setSel({ layerId, id: rid, props: f.properties });
    if (pan && f.geometry) { const g: any = f.geometry; const c = g.type === "Point" ? g.coordinates : (() => { const pts = JSON.stringify(g.coordinates).match(/-?\d+\.?\d*/g)!.map(Number); let sx = 0, sy = 0, n = 0; for (let i = 0; i + 1 < pts.length; i += 2) { sx += pts[i]; sy += pts[i + 1]; n++; } return [sx / n, sy / n]; })(); flyTo(c[0], c[1], g.type === "Point" ? 10 : 9); }
    return true;
  }, [findFeature]);

  const onPick = (p: Picked) => { if (p.props._id) setSel({ layerId: p.layerId, id: String(p.props._id), props: p.props }); };
  const bbox = bundle.viewport.bbox; const noMap = bundle.viewport.no_map || !bbox;
  const srcFor = (sid: string) => bundle.sources.find(s => s.source_id === sid);
  const NC_BY_KEY: Record<string, string[]> = { aviation_weather: ["radar", "goes_ir", "goes_vis", "warnings", "lightning"], maritime_weather: ["warnings", "goes_ir", "radar", "lightning", "sst"] };
  const ncAllowed = NC_BY_KEY[bundle.template_key || ""] || (bundle.media?.flight_analysis ? NC_BY_KEY.aviation_weather : []);
  const nc = useNowcoast(ncAllowed);
  const replay = bundle.media?.replay;
  const newest = bundle.sources.map(x => x.retrieved_at).filter(Boolean).sort().pop(); const ageH = newest && bundle.data_state === "cached" ? (Date.now() - new Date(newest).getTime()) / 3.6e6 : null;

  async function investigate() {
    if (!sel) return;
    try { const c = await api.investigate(bundle.execution_id, sel.layerId, sel.id); router.push(`/investigations/${c.id}`); }
    catch (e: any) { setToast({ m: `Could not open investigation: ${e.message}`, e: true }); }
  }
  async function saveAs() {
    const title = window.prompt("Name this query", `${bundle.title} — custom`); if (!title) return;
    try { await api.createQuery({ title, prompt: bundle.question, category: "custom", plan: { base: bundle.template_key, params: draft } }); setToast({ m: "Saved to Saved Queries." }); } catch (e: any) { setToast({ m: e.message, e: true }); }
  }
  async function exportReport() {
    try { const r = await api.execReport(bundle.execution_id); window.open(r.url, "_blank", "noopener"); setToast({ m: "Report created — use Print → Save as PDF in the new tab." }); } catch (e: any) { setToast({ m: e.message, e: true }); }
  }
  const hint = sel ? null : bundle.layers.some(l => l.geojson.features.length) ? "Click a feature or table row to inspect its source evidence" : null;
  const cardParams = card?.params || [];

  return <div className="ws" data-testid="workspace">
    <div className="mapcol">
      {noMap ? <div style={{ display: "grid", placeItems: "center", height: "100%", padding: 24 }}>{bundle.media?.annotated_url ? <figure style={{ margin: 0, maxWidth: "100%" }}><img src={bundle.media.annotated_url} alt={`Annotated detections for ${bundle.media.image_title}`} style={{ maxWidth: "100%", maxHeight: "calc(100vh - 140px)", borderRadius: 12 }} /><figcaption className="t-meta">{bundle.media.image_title} · {bundle.media.width}×{bundle.media.height}px · detector output (boxes), not interpretation</figcaption></figure> : <Banner kind="info">No map for this result.</Banner>}</div> : <>
        <MapView layers={bundle.layers} visible={visible} opacity={opacity} bbox={bbox} base={base} onPick={onPick} selected={sel ? { layerId: sel.layerId, id: sel.id } : null} ariaLabel={`Map for ${bundle.title}`} fitPadding={{ top: 60, bottom: 40, left: layersOpen ? 300 : 40, right: 40 }} rasters={nc.rasters} onRasterStatus={nc.onRasterStatus} />
        <div className="layerbox" role="group" aria-label="Map layers">
          <details open={layersOpen} onToggle={e => setLayersOpen((e.target as HTMLDetailsElement).open)}><summary><Layers size={12} style={{ verticalAlign: -2 }} /> Layers</summary>
            <div className="seg" role="group" aria-label="Layer presets" style={{ margin: "4px 6px" }}><button data-testid="preset-default" onClick={() => setVisible(Object.fromEntries(bundle.layers.map(l => [l.id, l.default_visible])))}>Default</button><button data-testid="preset-all" onClick={() => setVisible(Object.fromEntries(bundle.layers.map(l => [l.id, true])))}>All</button><button data-testid="preset-none" onClick={() => setVisible(Object.fromEntries(bundle.layers.map(l => [l.id, false])))}>None</button></div>
            {bundle.layers.map(l => <div className="layerrow" key={l.id}>
              <input type="checkbox" id={`lv-${l.id}`} checked={visible[l.id] ?? l.default_visible} onChange={e => setVisible(v => ({ ...v, [l.id]: e.target.checked }))} aria-label={`Show ${l.title}`} />
              <label htmlFor={`lv-${l.id}`} className="nm">{l.title}<span className="t-meta"> · {l.count}</span></label>
              <StateBadge s={l.state} />
              <div className="sub"><input type="range" min={0.1} max={1} step={0.05} value={opacity[l.id] ?? 1} onChange={e => setOpacity(o => ({ ...o, [l.id]: Number(e.target.value) }))} aria-label={`${l.title} opacity`} style={{ width: 90 }} />
                {l.observed_range && <span className="t-meta" title={l.observed_range}>obs {ageText(l.observed_range.split(" → ")[1])}</span>}</div>
              {(visible[l.id] ?? l.default_visible) && l.legend.length > 0 && <div className="legend" style={{ gridColumn: "1 / -1" }}>{l.legend.map(g => <span key={g.label}><i style={{ background: g.color }} />{g.label}</span>)}</div>}
              {(visible[l.id] ?? l.default_visible) && l.note && <div className="t-meta" style={{ gridColumn: "1 / -1" }}>{l.note}</div>}
            </div>)}
          </details>
          {ncAllowed.length > 0 && <NowcoastPanel nc={nc} referenceTime={bundle.data_state === "cached" ? newest : null} contextNote={bundle.data_state === "historical" ? "These overlays show CURRENT conditions from NOAA. They do not depict this scenario's historical date." : bundle.data_state === "cached" ? "Overlays show the latest NOAA frames, not necessarily the moment of the cached snapshot." : undefined} />}
        </div>
        <MapTools layers={bundle.layers} visible={visible} />
        <div className="maptools"><div className="seg" role="group" aria-label="Basemap"><button aria-pressed={base === "offline"} onClick={() => setBase("offline")} title="Offline public-domain vector basemap">Offline</button><button aria-pressed={base === "usgs"} onClick={() => setBase("usgs")} title="Online: USGS National Map tiles">USGS</button><button aria-pressed={base === "osm"} onClick={() => setBase("osm")} title="Online: OpenStreetMap tiles (light use only)">OSM</button></div>
          <button className="btn sm icon-btn" onClick={() => bbox && (window as any).__gfmap?.fitBounds([[bbox[0], bbox[1]], [bbox[2], bbox[3]]], { padding: 40 })} aria-label="Fit to results"><Crosshair size={14} /></button></div>
        {hint && <div className="hint">{hint}</div>}
      </>}
    </div>

    <aside className="panelcol" aria-label="Results panel">
      <div className="pad" style={{ paddingBottom: 6 }}>
        <div style={{ display: "flex", gap: 8, alignItems: "center" }}><button className="btn sm" onClick={onBack ?? (() => router.push("/"))} data-testid="back"><ArrowLeft size={14} />{backLabel}</button><div className="spacer" />
          <StateBadge s={bundle.data_state} /><span className="chip" title="Execution mode">{bundle.mode === "live" ? "Live refresh" : "Offline fixture"}</span></div>
        <h2 data-testid="result-title">{bundle.title}</h2><div style={{ color: "var(--mist)" }}>{bundle.question}</div>
        <div className="t-meta">Run {new Date(bundle.finished_at).toLocaleTimeString()} · {bundle.duration_ms} ms · execution <code>{bundle.execution_id}</code></div>
        <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
          {bundle.template_key === "aviation_weather" && <Link href="/aviation/live" className="btn sm" data-testid="to-live-aviation"><Radar size={14} />Live tracking</Link>}
          {card && <button className="btn sm" onClick={() => setShowMod(s => !s)} aria-expanded={showMod} data-testid="modify"><Sliders size={14} />Modify Query</button>}
          <button className="btn sm" onClick={investigate} disabled={!sel} data-testid="investigate" title={sel ? "Open an investigation on the selected feature" : "Select a feature first"}><Search size={14} />Investigate</button>
          <button className="btn sm" onClick={saveAs} data-testid="saveas"><Save size={14} />Save As</button>
          <button className="btn sm" onClick={exportReport} data-testid="export"><FileText size={14} />Export Report</button>
          {card?.live && onRun && <button className="btn sm" onClick={() => onRun(draft, "live")} disabled={running} data-testid="run-live"><Radio size={14} />Refresh live</button>}
        </div>
        {showMod && card && <div className="panel" data-testid="mod-panel"><ParamEditor card={card} values={draft} onChange={(k, v) => setDraft(d => ({ ...d, [k]: v }))} />
          <div style={{ display: "flex", gap: 8, marginTop: 10 }}><button className="btn primary sm" disabled={running} onClick={() => onRun?.(draft, "offline")} data-testid="rerun">Run with these values</button><button className="btn sm" onClick={() => setDraft(Object.fromEntries(card.params.map(p => [p.key, p.default])))}>Reset values</button></div></div>}
      </div>
      {running && <div className="aibar" style={{ margin: "0 14px" }} />}

      {sel && <div className="pad" style={{ paddingTop: 0 }}><div className="panel" data-testid="selected" aria-live="polite"><div style={{ display: "flex", alignItems: "center" }}><span className="t-label">Selected · {bundle.layers.find(l => l.id === sel.layerId)?.title}</span><div className="spacer" /><button className="btn sm icon-btn ghost" onClick={() => setSel(null)} aria-label="Clear selection"><X size={14} /></button></div>
        <dl style={{ display: "grid", gridTemplateColumns: "auto 1fr", gap: "2px 10px", margin: "8px 0 0", fontSize: ".8rem" }}>
          {Object.entries(sel.props).filter(([k, v]) => !k.startsWith("_") && v !== null && v !== "" && typeof v !== "object").slice(0, 14).map(([k, v]) => <><dt key={k + "k"} className="t-meta">{k.replace(/_/g, " ")}</dt><dd key={k + "v"} style={{ margin: 0, wordBreak: "break-word" }}>{typeof v === "number" ? fmt(v) : String(v)}</dd></>)}
        </dl>
        <div className="t-meta" style={{ marginTop: 8, borderTop: "1px solid var(--line)", paddingTop: 6 }}>Source <b>{sel.props._source}</b> · <StateBadge s={sel.props._state || "cached"} /> · observed {sel.props._observed_at ? new Date(sel.props._observed_at).toISOString().replace("T", " ").slice(0, 19) + "Z" : "n/a"} · retrieved {ageText(srcFor(sel.props._source)?.retrieved_at)}
          {sel.props._url && <> · <a href={sel.props._url} target="_blank" rel="noopener noreferrer">record ↗</a></>}</div></div></div>}

      <div role="tablist" className="tabs" aria-label="Result sections">
        {[["results", "Results"], ["evidence", "Evidence"], ["methods", "Methods"], ["sources", "Sources"]].map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)} data-testid={`tab-${k}`}>{l}</button>)}
      </div>
      {tab === "results" && <div className="pad">
        {ageH !== null && ageH >= 1 && bundle.data_state === "cached" && <Banner kind="info" ><b>Cached snapshot from {Math.round(ageH)} h ago.</b> Everything below describes that moment, not now{card?.live ? " — press Refresh live to re-fetch" : ""}.</Banner>}
        <div className="metric-grid">{bundle.metrics.map(m => <MetricCard key={m.key} m={m} onCite={id => { setFocusEv(id); setTab("evidence"); }} />)}</div>
        {bundle.degraded && <Banner kind="warn"><b>{bundle.degraded.component} unavailable.</b> {bundle.degraded.message}</Banner>}
        {bundle.warnings.map((w, i) => <Banner key={i} kind="warn">{w}</Banner>)}
        <Narrative executionId={bundle.execution_id} existing={bundle.narrative} onStatus={(n, busy) => setNarr({ n, busy })} />
        <AiTrace trace={bundle.trace} narrative={narr.busy ? { status: "generating" } : (narr.n ? narrativeStatus(narr.n) : undefined)} />
        {bundle.investigate?.length > 0 && <div><div className="t-label" style={{ marginBottom: 6 }}>Start an investigation from</div><div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
          {bundle.investigate.slice(0, 10).map((it: any) => { const ls = TYPE_LAYER[it.type] || []; const hit = ls.find(l => findFeature(l, String(it.id))); return <button key={it.type + it.id} className="chip" disabled={!hit} style={{ cursor: hit ? "pointer" : "default", opacity: hit ? 1 : .5 }} onClick={() => hit && selectFeature(hit, String(it.id))} title={hit ? "Select on map" : "Not shown as a map feature"}>{it.type}: {String(it.label).slice(0, 26)}</button>; })}</div></div>}
        {bundle.tables.map(t => <div key={t.id}><div className="t-label" style={{ marginBottom: 6 }}>{t.title}</div>
          <DataTable cols={t.columns} rows={t.rows} selected={sel?.id} onRow={t.row_geometry_layer ? (r => { if (r._id && !selectFeature(t.row_geometry_layer!, String(r._id))) setToast({ m: "That row has no map feature in this view." }); }) : undefined} />
          {t.note && <div className="t-meta" style={{ marginTop: 4 }}>{t.note}</div>}</div>)}
        {bundle.charts.map(c => <ChartView key={c.id} chart={c} />)}
        {bundle.media?.metadata && <div className="panel"><div className="t-label">Image metadata</div><div className="t-meta">{bundle.media.metadata.format} · {bundle.media.metadata.width}×{bundle.media.metadata.height} · EXIF GPS: {bundle.media.metadata.gps ? "present" : "none (not geolocated)"}</div>
          <div style={{ marginTop: 6 }}><a href={bundle.media.json_url} target="_blank" rel="noopener noreferrer" className="btn sm">Download JSON</a> <a href={bundle.media.annotated_url} download className="btn sm">Download annotated image</a></div></div>}
        <div><div className="t-label" style={{ marginBottom: 6 }}>Limitations</div><ul style={{ margin: 0, paddingLeft: 18 }}>{bundle.limitations.map((l, i) => <li key={i} className="t-meta" style={{ marginBottom: 3 }}>{l}</li>)}</ul></div>
      </div>}
      {tab === "evidence" && <div className="pad">
        <div className="t-label">Evidence ({bundle.evidence.length})</div>
        {bundle.evidence.map(e => <div key={e.id} className="panel" style={{ outline: focusEv === e.id ? "2px solid var(--aqua)" : undefined }}><div style={{ display: "flex", gap: 8 }}><b>{e.id}</b><StateBadge s={e.state || "cached"} /><span className="chip">{e.kind}</span></div>
          <div style={{ color: "var(--mist)", margin: "4px 0" }}>{e.claim}</div><div className="t-meta">source {e.source_id}{e.observed_at && ` · observed ${e.observed_at.slice(0, 19)}Z`}{e.retrieved_at && ` · retrieved ${e.retrieved_at.slice(0, 19)}Z`}{e.calc && ` · calc ${e.calc}`}{e.url && <> · <a href={e.url} target="_blank" rel="noopener noreferrer">link ↗</a></>}</div>
          {e.record_ids.length > 0 && <div className="t-meta">records: {e.record_ids.slice(0, 8).join(", ")}{e.record_ids.length > 8 ? "…" : ""}</div>}</div>)}
        <div className="t-label">Calculations ({bundle.calculations.length})</div>
        {bundle.calculations.map(c => <div key={c.id} className="panel" style={{ outline: focusEv === c.id ? "2px solid var(--aqua)" : undefined }}><b>{c.id} · {c.name}</b><div className="t-meta" style={{ margin: "4px 0" }}>{c.method}</div><code style={{ display: "block", whiteSpace: "pre-wrap", fontSize: ".72rem" }}>params {JSON.stringify(c.parameters)}{"\n"}inputs {JSON.stringify(c.inputs)}{"\n"}outputs {JSON.stringify(c.outputs)}</code></div>)}
      </div>}
      {tab === "methods" && <div className="pad"><div className="t-label">Method</div><ol style={{ margin: 0, paddingLeft: 18 }}>{bundle.methodology.map((m, i) => <li key={i} style={{ marginBottom: 4 }}>{m}</li>)}</ol>
        <div className="t-label">Tool plan executed (allow-listed, validated)</div>
        <div className="tbl-wrap"><table className="tbl"><thead><tr><th>Tool</th><th>Result</th><th>ms</th></tr></thead><tbody>{bundle.tool_calls.map((c, i) => <tr key={i}><td><code>{c.tool}</code></td><td>{c.summary}</td><td className="num">{c.ms}</td></tr>)}</tbody></table></div>
        <div className="t-meta">Parameters: <code>{JSON.stringify(bundle.params)}</code></div></div>}
      {tab === "sources" && <div className="pad">{bundle.sources.map(s => <div key={s.source_id} className="panel"><div style={{ display: "flex", gap: 8, alignItems: "center" }}><b>{s.source_id}</b><StateBadge s={s.state} /></div>
        <div className="t-meta">licence: {s.license || "—"}<br />attribution: {s.attribution || "—"}<br />as of {s.as_of || "—"} · retrieved {s.retrieved_at ? ageText(s.retrieved_at) : "—"} · {s.records.toLocaleString()} records · pack {s.pack || "—"}{s.url && <><br /><a href={s.url} target="_blank" rel="noopener noreferrer">{s.url}</a></>}</div>
        {s.notes.map((n, i) => <div key={i} className="t-meta">• {n}</div>)}</div>)}</div>}
    </aside>

    <div className="timeline" data-testid="timeline">
      {replay ? <Replay replay={replay} timeRange={bundle.time_range as any} /> :
        <div className="t-meta" style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}>
          <span className="t-label">Timeline</span>
          {bundle.time_range?.start ? <span>Observations {bundle.time_range.start.slice(0, 16).replace("T", " ")}Z → {bundle.time_range.end?.slice(0, 16).replace("T", " ")}Z</span> : <span>{bundle.data_state === "cached" ? `Cached snapshot captured ${ageText(newest)}; no ordered historical series in this scenario.` : bundle.data_state === "historical" ? "Static historical dataset (as-of dates on each layer); no time dimension in this scenario." : "No time dimension in this result."}</span>}
          <span>· Replay is disabled here: playback needs genuine, retained, time-ordered observations (never synthesized).</span></div>}
    </div>
    {toast && <Toast msg={toast.m} error={toast.e} onClose={() => setToast(null)} />}
  </div>;
}
