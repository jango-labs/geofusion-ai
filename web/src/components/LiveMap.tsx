"use client";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { RefreshCw, Search, X } from "lucide-react";
import MapView, { BaseMode, Picked } from "./MapView";
import MapTools from "./MapTools";
import NowcoastPanel, { useNowcoast } from "./NowcoastPanel";
import { Banner, StateBadge } from "./ui";
import { api, LayerSpec, ageText, fmt } from "@/lib/api";

const LABEL: Record<string, string> = { aircraft: "Aircraft (ADS-B)", alerts: "NWS alerts", earthquakes: "Earthquakes (USGS)", buoys: "Buoys (NDBC)", fires: "Thermal detections (FIRMS)", storms: "Tropical cyclones (NHC)", storm_forecast: "NHC forecast cone & track (forecast)", ais: "AIS vessels (needs free key)" };
// km² caps mirror the backend (protects providers); area is computed in km², not degrees
const PRESETS: Record<string, string[]> = { Aviation: ["aircraft", "alerts"], Weather: ["alerts", "buoys", "storms"], Hazards: ["earthquakes", "fires", "alerts", "storm_forecast"], Marine: ["buoys", "alerts", "storms", "ais"] };
const MAXKM2: Record<string, number> = { aircraft: 1_100_000, alerts: 2_800_000, earthquakes: 90_000_000, buoys: 90_000_000, fires: 2_800_000, storms: 90_000_000, storm_forecast: 90_000_000, ais: 60_000 };
const areaKm2 = (b: number[]) => Math.abs((b[2] - b[0]) * 111.32 * Math.cos(((b[1] + b[3]) / 2) * Math.PI / 180) * (b[3] - b[1]) * 110.57);

export default function LiveMap({ layers, bbox, height = "calc(100vh - 52px)", about, aboutTick = 0, onStatus }: { layers: string[]; bbox: number[]; height?: string; about?: React.ReactNode; aboutTick?: number; onStatus?: (s: { label: string; state: string; detail?: string }[]) => void }) {
  const router = useRouter();
  const [on, setOn] = useState<Record<string, boolean>>(() => Object.fromEntries(layers.map((l, i) => [l, i < 3]))); const [data, setData] = useState<Record<string, any>>({}); const [busy, setBusy] = useState<Record<string, boolean>>({});
  const [opacity, setOpacity] = useState<Record<string, number>>({}); const [base, setBase] = useState<BaseMode>("offline"); const [sel, setSel] = useState<Picked | null>(null);
  const [acFilter, setAcFilter] = useState({ min: 0, max: 50000, ground: "any" as "any" | "air" | "ground", q: "" }); const nc = useNowcoast(["radar", "goes_ir", "goes_vis", "warnings", "lightning", "sst"]); const [radarInfo, setRadarInfo] = useState<any>(null); const [auto, setAuto] = useState(false); const [trail, setTrail] = useState<any>(null); const [msg, setMsg] = useState<string | null>(null); const [days, setDays] = useState(3); const [minMag, setMinMag] = useState(2.5);
  const view = useRef<number[]>(bbox); const aboutRef = useRef<HTMLDetailsElement>(null);
  useEffect(() => { if (aboutTick > 0 && aboutRef.current) { aboutRef.current.open = true; aboutRef.current.scrollIntoView({ block: "nearest" }); } }, [aboutTick]);
  useEffect(() => { onStatus?.(layers.filter(l => on[l]).map(l => { const d = data[l]; return d?.spec ? { label: `${LABEL[l]}: ${d.count}`, state: d.state, detail: `fetched ${ageText(d.retrieved_at)} · ${d.source.name}` } : { label: LABEL[l], state: d?.error ? "unavailable" : "cached", detail: d?.error ? "unavailable" : d?.tooBig ? "zoom in to load" : "loading…" }; })); }, [JSON.stringify(Object.keys(data).map(k => [k, data[k]?.retrieved_at, data[k]?.error, data[k]?.tooBig])), JSON.stringify(on)]);  // eslint-disable-line

  const fetchLayer = useCallback(async (l: string) => {
    const m = (window as any).__gfmap; const b = m ? m.getBounds() : null; const bb = b ? [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()].map(x => Math.round(x * 1000) / 1000) : bbox;
    view.current = bb; if (areaKm2(bb) > MAXKM2[l]) { setData(d => ({ ...d, [l]: { tooBig: true } })); return; }
    setBusy(x => ({ ...x, [l]: true }));
    try { const r = await api.live(l, bb, l === "earthquakes" ? `&days=${days}&min_mag=${minMag}` : ""); setData(d => ({ ...d, [l]: r })); }
    catch (e: any) { setData(d => ({ ...d, [l]: { error: e.message, count: 0 } })); }
    finally { setBusy(x => ({ ...x, [l]: false })); }
  }, [bbox, days, minMag]);

  // initial + toggle fetches
  useEffect(() => { const t = setTimeout(() => layers.filter(l => on[l]).forEach(fetchLayer), 900); return () => clearTimeout(t); }, [JSON.stringify(on), days, minMag]);  // eslint-disable-line
  // viewport-based reload (debounced)
  useEffect(() => {
    let timer: any, bound = false, mm: any;
    const attach = () => { mm = (window as any).__gfmap; if (!mm) return false; const h = () => { clearTimeout(timer); timer = setTimeout(() => layers.filter(l => on[l]).forEach(fetchLayer), 1200); }; mm.on("moveend", h); bound = true; return () => mm.off("moveend", h); };
    let off: any = attach(); const poll = !off ? setInterval(() => { off = attach(); if (off) clearInterval(poll); }, 400) : undefined;
    return () => { clearTimeout(timer); poll && clearInterval(poll); typeof off === "function" && off(); };
  }, [JSON.stringify(on), fetchLayer]);  // eslint-disable-line
    // aircraft auto refresh at provider-friendly cadence (>= 20 s)
  useEffect(() => { if (!auto || !on.aircraft) return; const t = setInterval(() => fetchLayer("aircraft"), 20000); return () => clearInterval(t); }, [auto, on.aircraft, fetchLayer]);

  const acShown = useMemo(() => {
    const spec = data.aircraft?.spec as LayerSpec | undefined; if (!spec) return null; const q = acFilter.q.trim().toLowerCase();
    const feats = spec.geojson.features.filter(f => { const p: any = f.properties || {}; const alt = p.alt_baro_ft;
      if (acFilter.ground === "ground" && p.on_ground !== true) return false; if (acFilter.ground === "air" && p.on_ground === true) return false;
      if (alt != null && (alt < acFilter.min || alt > acFilter.max)) return false; if (alt == null && (acFilter.min > 0 || acFilter.max < 50000) && p.on_ground !== true) return false;
      if (q && !`${p.callsign || ""} ${p.type || ""} ${p.hex || ""} ${p.registration || ""}`.toLowerCase().includes(q)) return false; return true; });
    return { spec: { ...spec, geojson: { ...spec.geojson, features: feats }, count: feats.length }, total: spec.geojson.features.length };
  }, [data.aircraft, acFilter]);
  const specs: LayerSpec[] = layers.filter(l => on[l] && data[l]?.spec).map(l => (l === "aircraft" && acShown ? acShown.spec : data[l].spec));
  const onPick = async (p: Picked) => { setSel(p); setTrail(null); if (p.layerId === "aircraft" && p.props._id) { try { setTrail(await api.trail("adsb_lol", String(p.props._id))); } catch {} } };
  async function investigate() {
    if (!sel?.props._id) return; const ids = layers.filter(l => on[l] && data[l]?.fetch_id).map(l => data[l].fetch_id);
    try { const c = await api.investigateLive(ids, sel.layerId, String(sel.props._id)); router.push(`/investigations/${c.id}`); } catch (e: any) { setMsg(e.message); }
  }
  // draw retained trail (only real retained observations)
  useEffect(() => {
    const m = (window as any).__gfmap; if (!m || !m.isStyleLoaded()) return;
    try { m.getLayer("trail") && m.removeLayer("trail"); m.getSource("trail") && m.removeSource("trail"); } catch {}
    if (trail?.points?.length > 1) { m.addSource("trail", { type: "geojson", data: { type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: trail.points.map((p: any) => [p.lon, p.lat]) } } }); m.addLayer({ id: "trail", type: "line", source: "trail", paint: { "line-color": "#fad1ff", "line-width": 2, "line-dasharray": [1, 1] } }); }
  }, [trail]);

  return <div className="ws" style={{ height }} data-testid="livemap">
    <div className="mapcol">
      <MapView layers={specs} visible={{}} opacity={opacity} bbox={bbox} base={base} onPick={onPick} selected={sel ? { layerId: sel.layerId, id: String(sel.props._id) } : null} rasters={nc.rasters} onRasterStatus={nc.onRasterStatus} ariaLabel="Live map" fitPadding={{ top: 30, bottom: 30, left: 30, right: 30 }} />
      <MapTools layers={specs} visible={{}} />
      <div className="maptools"><div className="seg" role="group" aria-label="Basemap"><button aria-pressed={base === "offline"} onClick={() => setBase("offline")}>Offline</button><button aria-pressed={base === "usgs"} onClick={() => setBase("usgs")}>USGS</button><button aria-pressed={base === "osm"} onClick={() => setBase("osm")}>OSM</button></div></div>
    </div>
    <aside className="panelcol" aria-label="Live layers">
      <div className="pad">
        <div className="t-label">Live layers · viewport-loaded</div>
        <div className="seg" role="group" aria-label="Layer presets" style={{ flexWrap: "wrap" }}>{Object.entries(PRESETS).filter(([, v]) => v.every(x => layers.includes(x))).map(([k, v]) => <button key={k} data-testid={`preset-${k}`} aria-pressed={layers.every(l => !!on[l] === v.includes(l))} onClick={() => setOn(Object.fromEntries(layers.map(l => [l, v.includes(l)])))}>{k}</button>)}</div>
        {layers.map(l => { const d = data[l]; return <div key={l} className="panel" data-testid={`live-${l}`} style={{ padding: 10 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}><input type="checkbox" id={`lm-${l}`} checked={!!on[l]} onChange={e => setOn(o => ({ ...o, [l]: e.target.checked }))} /><label htmlFor={`lm-${l}`} style={{ flex: 1, color: "var(--mist)" }}>{LABEL[l]}</label>
            {on[l] && <button className="btn sm icon-btn" onClick={() => fetchLayer(l)} aria-label={`Refresh ${LABEL[l]}`} disabled={busy[l]}><RefreshCw size={13} className={busy[l] ? "spin" : ""} /></button>}</div>
          {on[l] && <div style={{ marginTop: 6, display: "grid", gap: 4 }}>
            {busy[l] && !d && <div className="aibar" />}
            {d?.tooBig && <div className="t-meta">Zoom in to load this layer (cap ≈ {(MAXKM2[l] / 1000).toLocaleString()}k km² of view; protects the provider).</div>}
            {d?.error && <Banner kind="err">Unavailable: {d.error}. Missing markers do not mean nothing is there.</Banner>}
            {d?.spec && <><div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}><StateBadge s={d.state} /><span className="t-meta num">{d.count} shown · fetched {ageText(d.retrieved_at)}</span>{d.count === 0 && d.complete !== false && <span className="t-meta">· none in this view (a successful empty result, not an outage)</span>}</div>
              {d.warnings?.slice(0, 2).map((w: string, i: number) => <div key={i} className="t-meta">△ {w}</div>)}
              {d.complete === false && <div className="t-meta" style={{ color: "var(--warn)" }}>Coverage incomplete</div>}
              <div className="t-meta">{d.source.name} · {d.source.license}</div>
              <input type="range" min={0.1} max={1} step={0.05} value={opacity[l] ?? 1} onChange={e => setOpacity(o => ({ ...o, [l]: Number(e.target.value) }))} aria-label={`${LABEL[l]} opacity`} />
              <div className="legend">{d.spec.legend.map((g: any) => <span key={g.label}><i style={{ background: g.color }} />{g.label}</span>)}</div><div className="t-meta">{d.spec.note}</div></>}
            {l === "earthquakes" && <div style={{ display: "flex", gap: 6, alignItems: "center" }}><label className="t-meta">days <input type="number" min={1} max={30} value={days} onChange={e => setDays(Math.max(1, Math.min(30, Number(e.target.value) || 1)))} style={{ width: 54 }} /></label><label className="t-meta">M ≥ <input type="number" min={0} max={9} step={0.5} value={minMag} onChange={e => setMinMag(Number(e.target.value) || 0)} style={{ width: 54 }} /></label></div>}
            {l === "aircraft" && <label className="t-meta"><input type="checkbox" checked={auto} onChange={e => setAuto(e.target.checked)} /> auto-refresh every 20 s (provider-friendly)</label>}
            {l === "aircraft" && d?.spec && <fieldset data-testid="aircraft-filters" style={{ border: "1px solid var(--line)", borderRadius: 8, padding: 8, display: "grid", gap: 6, margin: 0 }}><legend className="t-label">Filters · showing {acShown?.spec.count} of {acShown?.total}</legend>
              <label className="t-meta">altitude {acFilter.min.toLocaleString()}–{acFilter.max.toLocaleString()} ft<input type="range" min={0} max={50000} step={1000} value={acFilter.min} onChange={e => setAcFilter(f => ({ ...f, min: Math.min(Number(e.target.value), f.max) }))} aria-label="Minimum altitude" /><input type="range" min={0} max={50000} step={1000} value={acFilter.max} onChange={e => setAcFilter(f => ({ ...f, max: Math.max(Number(e.target.value), f.min) }))} aria-label="Maximum altitude" /></label>
              <div className="seg" role="group" aria-label="Airborne or on ground">{(["any", "air", "ground"] as const).map(g => <button key={g} aria-pressed={acFilter.ground === g} onClick={() => setAcFilter(f => ({ ...f, ground: g }))}>{g === "any" ? "All" : g === "air" ? "Airborne" : "On ground"}</button>)}</div>
              <input placeholder="callsign, type, hex…" value={acFilter.q} onChange={e => setAcFilter(f => ({ ...f, q: e.target.value }))} aria-label="Filter aircraft by callsign, type or hex" data-testid="ac-q" /></fieldset>}
          </div>}
        </div>; })}
        <div className="panel" style={{ padding: 6 }}><NowcoastPanel nc={nc} /></div>
        {sel && <div className="panel" data-testid="live-selected" aria-live="polite"><div style={{ display: "flex" }}><span className="t-label">Selected · {LABEL[sel.layerId] || sel.layerId}</span><div className="spacer" /><button className="btn sm icon-btn ghost" onClick={() => { setSel(null); setTrail(null); }} aria-label="Clear selection"><X size={14} /></button></div>
          <dl style={{ display: "grid", gridTemplateColumns: "auto 1fr", gap: "2px 10px", margin: "8px 0", fontSize: ".8rem" }}>{Object.entries(sel.props).filter(([k, v]) => !k.startsWith("_") && v !== null && v !== "" && typeof v !== "object").slice(0, 14).map(([k, v]) => <><dt key={k + "k"} className="t-meta">{k.replace(/_/g, " ")}</dt><dd key={k + "v"} style={{ margin: 0, wordBreak: "break-word" }}>{typeof v === "number" ? fmt(v) : String(v)}</dd></>)}</dl>
          <div className="t-meta">Source {sel.props._source} · {sel.props._state} · observed {sel.props._observed_at ? ageText(sel.props._observed_at) : "n/a"}{sel.props._url && <> · <a href={sel.props._url} target="_blank" rel="noopener noreferrer">record ↗</a></>}</div>
          {sel.layerId === "aircraft" && trail && <div className="t-meta" style={{ marginTop: 4 }}>{trail.note} ({trail.n} point{trail.n === 1 ? "" : "s"})</div>}
          <button className="btn sm" style={{ marginTop: 8 }} onClick={investigate} data-testid="live-investigate"><Search size={14} />Investigate</button></div>}
        {msg && <Banner kind="err">{msg}</Banner>}
        {about && <details ref={aboutRef} className="panel" style={{ padding: 8 }} data-testid="about-panel"><summary className="t-label">About this workspace</summary><div style={{ display: "grid", gap: 6, marginTop: 6 }}>{about}</div></details>}
      </div>
    </aside>
  </div>;
}
