"use client";
import { ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { Crosshair, Maximize2, RotateCcw, Search, X } from "lucide-react";
import MapView, { BaseMode, Picked } from "./MapView";
import { Banner, StateBadge } from "./ui";
import { api, LayerSpec } from "@/lib/api";

interface Measure { key: string; label: string; unit: string; stops: [number, string][]; fmt: string; note: string }
const fmtVal = (v: any, f: string) => { if (v === null || v === undefined || v === "") return "n/a"; const n = Number(v); if (!Number.isFinite(n)) return String(v); return f === "int" ? Math.round(n).toLocaleString() : f === "pct" ? `${n}%` : f === "pct01" ? `${Math.round(n * 100)}th pct` : String(v); };
const bboxOf = (g: any): number[] | null => { const xs: number[] = [], ys: number[] = []; const w = (c: any) => { if (typeof c[0] === "number") { xs.push(c[0]); ys.push(c[1]); } else c.forEach(w); }; if (g) w(g.coordinates); return xs.length ? [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)] : null; };
const union = (bs: (number[] | null | undefined)[]) => { const b = bs.filter(Boolean) as number[][]; return b.length ? [Math.min(...b.map(x => x[0])), Math.min(...b.map(x => x[1])), Math.max(...b.map(x => x[2])), Math.max(...b.map(x => x[3]))] : null; };
const PRETTY: Record<string, string> = { geoid: "GEOID", GEOID20: "GEOID (2020 VTD)", GEOID: "GEOID", pop_2020: "Population (2020)", vap_2020: "Voting-age population (18+)", vap_share: "18+ share of population (%)", density_per_km2: "Density (people/km²)", housing_units_2020: "Housing units (2020)",
  land_area_km2: "Land area (km²)", land_km2: "Land area (km²)", svi_rpl_themes: "SVI overall percentile", svi_ep_age65: "Aged 65+ (%)", svi_ep_pov150: "Below 150 % poverty (%)", svi_ep_noveh: "No vehicle (%)", svi_ep_disabl: "With a disability (%)", CD118FP: "District number", NAMELSAD: "Name",
  hospital_type: "Type", hospital_ownership: "Ownership", emergency_services: "Emergency services", hospital_overall_rating: "CMS overall rating (1–5)", citytown: "City", countyparish: "County", zip_code: "ZIP", address: "Address", matched_address: "Geocoded as", geocode_match: "Geocode match",
  facility_id: "CMS facility ID", state: "State", zone: "Flood zone", static_bfe_ft: "Base flood elevation (ft)", dfirm_id: "DFIRM", ident: "Identifier", municipality: "Municipality", iata: "IATA", type: "Type", scheduled_service: "Scheduled service", name: "Name", county: "County FIPS", _region: "Study area", value: "MMI" };
const HIDE = new Set(["_id", "_label", "facility_name", "NAME", "NAME20", "vtd_name", "COUNTYFP20", "VTDST20", "ALAND20", "_pack", "units", "color"]);

export default function StaticDomainMap({ domain, about, aboutTick, onStatus }: { domain: "population" | "electoral" | "infrastructure"; about: ReactNode; aboutTick: number; onStatus?: (s: { label: string; state: string; detail?: string }[]) => void }) {
  const [data, setData] = useState<any>(null); const [err, setErr] = useState<string | null>(null);
  const [on, setOn] = useState<Record<string, boolean>>({}); const [opacity, setOpacity] = useState<Record<string, number>>({}); const [measure, setMeasure] = useState<string>(""); const [base, setBase] = useState<BaseMode>("offline");
  const [sel, setSel] = useState<{ layerId: string; id: string; props: Record<string, any> } | null>(null); const [q, setQ] = useState(""); const [hospType, setHospType] = useState("all"); const [er, setEr] = useState("any"); const [minRating, setMinRating] = useState(0);
  const aboutRef = useRef<HTMLDetailsElement>(null); const home = useRef<number[] | null>(null);
  useEffect(() => { let dead = false; api.domainMap(domain).then(d => { if (dead) return; setData(d); setOn(Object.fromEntries(d.layers.map((l: LayerSpec) => [l.id, l.default_visible]))); setMeasure(d.default_measure || ""); home.current = d.home_bbox || d.bbox; }).catch(e => !dead && setErr(e.message)); return () => { dead = true; }; }, [domain]);
  useEffect(() => { if (aboutTick > 0 && aboutRef.current) { aboutRef.current.open = true; aboutRef.current.scrollIntoView({ block: "nearest" }); } }, [aboutTick]);

  useEffect(() => { if (data) onStatus?.(data.layers.filter((l: LayerSpec) => on[l.id]).map((l: LayerSpec) => ({ label: `${l.title.split(" — ")[0].split(" (")[0]}: ${l.count.toLocaleString()}`, state: l.state, detail: `${l.resolution}${l.as_of ? ` · as of ${l.as_of}` : ""} · ${l.source_id}` }))); }, [data, JSON.stringify(on)]);  // eslint-disable-line
  const measures: Measure[] = data?.measures || []; const m = measures.find(x => x.key === measure);
  const layers: LayerSpec[] = useMemo(() => {
    if (!data) return [];
    return data.layers.map((l: LayerSpec) => {
      let spec: LayerSpec = l;
      if (m && l.id === data.measure_layer) spec = { ...l, style: { ...l.style, colorBy: { property: m.key, stops: m.stops, default: "#4a5a58" } } };
      if (l.id === "hospitals" && domain === "infrastructure") {
        const feats = l.geojson.features.filter((f: any) => (hospType === "all" || f.properties.hospital_type === hospType) && (er === "any" || f.properties.emergency_services === er) && (minRating === 0 || Number(f.properties.hospital_overall_rating) >= minRating));
        spec = { ...l, geojson: { ...l.geojson, features: feats }, count: feats.length };
      }
      return spec;
    });
  }, [data, m, hospType, er, minRating, domain]);
  const visible = layers.filter(l => on[l.id]); const groups = useMemo(() => { const g: Record<string, LayerSpec[]> = {}; layers.forEach(l => { (g[l.group || "Layers"] ||= []).push(l); }); return g; }, [layers]);

  const mapRef = () => (window as any).__gfmap;
  const fit = (b: number[] | null | undefined, maxZoom = 11) => { const mm = mapRef(); if (mm && b) mm.fitBounds([[b[0], b[1]], [b[2], b[3]]], { padding: { top: 40, bottom: 40, left: 40, right: 40 }, duration: 500, maxZoom }); };
  const results = useMemo(() => { const t = q.trim().toLowerCase(); if (t.length < 2) return []; const out: { layer: LayerSpec; f: any }[] = [];
    for (const l of visible) { for (const f of l.geojson.features as any[]) { if (out.length >= 12) break; const lab = String(f.properties._label || ""); if (lab.toLowerCase().includes(t) || String(f.properties.citytown || f.properties.municipality || "").toLowerCase().includes(t) || String(f.properties._id || "").includes(t)) out.push({ layer: l, f }); } } return out; }, [q, visible.map(l => l.id).join(",")]);  // eslint-disable-line
  const choose = (layer: LayerSpec, f: any, zoom = true) => { setSel({ layerId: layer.id, id: String(f.properties._id), props: f.properties }); if (zoom) { const b = bboxOf(f.geometry); if (b) fit(b, f.geometry.type === "Point" ? 12 : 11); } };
  const onPick = (p: Picked) => setSel({ layerId: p.layerId, id: String(p.props._id), props: p.props });
  const selLayer = sel ? layers.find(l => l.id === sel.layerId) : undefined;
  const hospTypes = useMemo(() => { const l = data?.layers.find((x: LayerSpec) => x.id === "hospitals"); return l && domain === "infrastructure" ? Array.from(new Set(l.geojson.features.map((f: any) => f.properties.hospital_type).filter(Boolean))) as string[] : []; }, [data, domain]);
  const nulls = (l: LayerSpec) => (m && l.id === data?.measure_layer ? l.geojson.features.filter((f: any) => typeof f.properties[m.key] !== "number").length : 0);

  if (err) return <div className="page"><Banner kind="err">Could not load the map data: {err}</Banner></div>;
  return <div className="ws" data-testid={`domain-map-${domain}`}>
    <div className="mapcol">
      <MapView layers={visible} visible={Object.fromEntries(visible.map(l => [l.id, true]))} opacity={opacity} bbox={data?.bbox ? (data.home_bbox || data.bbox) : null} base={base} onPick={onPick} selected={sel ? { layerId: sel.layerId, id: sel.id } : null} ariaLabel={`${domain} map`} fitPadding={{ top: 40, bottom: 40, left: 40, right: 40 }} />
      <div className="maptools">
        <button className="btn sm" onClick={() => fit(union(visible.map(l => l.bbox)), 9)} data-testid="zoom-data" title="Zoom to the visible layers"><Maximize2 size={13} />Zoom to data</button>
        <button className="btn sm" onClick={() => { fit(home.current, 9); setSel(null); }} data-testid="reset-view"><RotateCcw size={13} />Reset view</button>
        <div className="seg" role="group" aria-label="Basemap"><button aria-pressed={base === "offline"} onClick={() => setBase("offline")}>Offline</button><button aria-pressed={base === "usgs"} onClick={() => setBase("usgs")}>USGS</button><button aria-pressed={base === "osm"} onClick={() => setBase("osm")}>OSM</button></div>
      </div>
      {!data && <div style={{ position: "absolute", left: 14, top: 14 }} className="aibar" role="status" />}
      {data && visible.length === 0 && <div style={{ position: "absolute", left: 14, bottom: 14 }}><Banner kind="info">All layers are hidden — turn one on in the panel.</Banner></div>}
    </div>
    <aside className="panelcol" aria-label="Layers, legend and details" data-testid="dw-panel"><div className="pad">
      {m && <label className="t-meta" style={{ display: "grid", gap: 4 }}><span className="t-label">Colour by</span>
        <select value={measure} onChange={e => setMeasure(e.target.value)} aria-label="Thematic measure" data-testid="measure-select">{measures.map((x: Measure) => <option key={x.key} value={x.key}>{x.label}</option>)}</select>
        <span>{m.unit} — {m.note}</span></label>}
      <section aria-label="Layers" data-testid="layer-list"><div className="t-label">Layers</div>
        {Object.entries(groups).map(([g, ls]) => <div key={g} style={{ display: "grid", gap: 6, marginTop: 6 }}><div className="t-meta" style={{ textTransform: "uppercase", letterSpacing: ".08em", fontSize: ".66rem" }}>{g}</div>
          {ls.map(l => <div key={l.id} className="panel" style={{ padding: 8 }} data-testid={`layer-${l.id}`}>
            <label style={{ display: "flex", gap: 8, alignItems: "center", color: "var(--mist)" }}><input type="checkbox" checked={!!on[l.id]} onChange={e => setOn(o => ({ ...o, [l.id]: e.target.checked }))} data-testid={`toggle-${l.id}`} /> <span style={{ flex: 1 }}>{l.title}</span><span className="t-meta num" data-testid={`count-${l.id}`}>{l.count.toLocaleString()}</span></label>
            <div className="t-meta" style={{ marginTop: 2 }}>{l.resolution} · <StateBadge s={l.state as any} /> {l.as_of && `as of ${l.as_of}`}</div>
            {on[l.id] && <>
              {l.style.type === "fill" && <input type="range" min={0.1} max={1} step={0.05} value={opacity[l.id] ?? 1} onChange={e => setOpacity(o => ({ ...o, [l.id]: Number(e.target.value) }))} aria-label={`${l.title} opacity`} />}
              <div data-testid={`legend-${l.id}`} style={{ display: "grid", gap: 2, marginTop: 4 }}>
                {m && l.id === data.measure_layer ? <>{m.stops.map((s, i) => <div key={i} className="legend-bin"><i style={{ background: s[1] }} />{i < m.stops.length - 1 ? `${fmtVal(s[0], m.fmt)} – ${fmtVal(m.stops[i + 1][0], m.fmt)}` : `≥ ${fmtVal(s[0], m.fmt)}`}</div>)}
                  {nulls(l) > 0 && <div className="legend-bin"><i style={{ background: "#4a5a58" }} />no data ({nulls(l)} {l.count === nulls(l) ? "areas" : "areas, e.g. water-only or unreported"})</div>}</>
                  : l.legend.map(g => <div key={g.label} className="legend-bin"><i style={{ background: g.color }} />{g.label}</div>)}
              </div>
              {l.note && <div className="t-meta" style={{ marginTop: 4 }}>{l.note}</div>}
              <details style={{ marginTop: 4 }}><summary className="t-meta">Source &amp; licence</summary><div className="t-meta">{l.attribution} · {l.license}{l.source_url && <> · <a href={l.source_url} target="_blank" rel="noopener noreferrer">source ↗</a></>}{l.retrieved_at && ` · packaged ${String(l.retrieved_at).slice(0, 10)}`}</div></details></>}
          </div>)}</div>)}
      </section>
      {domain === "infrastructure" && data && <section aria-label="Facility filters" data-testid="infra-filters" className="panel" style={{ padding: 8, display: "grid", gap: 6 }}><div className="t-label">Hospital filters</div>
        <label className="t-meta">Type <select value={hospType} onChange={e => setHospType(e.target.value)} aria-label="Hospital type"><option value="all">All</option>{hospTypes.map(t => <option key={t} value={t}>{t}</option>)}</select></label>
        <label className="t-meta">Emergency services <select value={er} onChange={e => setEr(e.target.value)} aria-label="Emergency services"><option value="any">Any</option><option value="Yes">Yes</option><option value="No">No</option></select></label>
        <label className="t-meta">Minimum CMS rating {minRating || "any"} <input type="range" min={0} max={5} step={1} value={minRating} onChange={e => setMinRating(Number(e.target.value))} aria-label="Minimum CMS rating" /></label>
        <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }} aria-label="Study areas">{Object.entries(data.regions as Record<string, number[]>).map(([k, b]) => <button key={k} className="chip sm" style={{ cursor: "pointer" }} onClick={() => fit(b, 10)} data-testid={`region-${k.split(",")[0].replace(/\W+/g, "-")}`}>{k}</button>)}</div></section>}
      <section aria-label="Search" className="panel" style={{ padding: 8, display: "grid", gap: 6 }}><label className="t-meta" style={{ position: "relative", display: "block" }}><span className="visually-hidden">Search visible layers</span>
        <input value={q} onChange={e => setQ(e.target.value)} placeholder="Search tract, district, hospital, city…" aria-label="Geographic search in the visible layers" data-testid="geo-search" style={{ width: "100%", paddingLeft: 26 }} /><Search size={13} style={{ position: "absolute", left: 8, top: 9, color: "var(--text-3)" }} aria-hidden /></label>
        {q.trim().length >= 2 && <div role="listbox" aria-label="Search results" data-testid="geo-results" style={{ display: "grid", gap: 2, maxHeight: 170, overflowY: "auto" }}>{results.length === 0 ? <div className="t-meta">No match in the visible layers.</div> : results.map((r, i) => <button key={i} role="option" className="btn sm ghost" style={{ justifyContent: "flex-start", textAlign: "left" }} onClick={() => { choose(r.layer, r.f); setQ(""); }} data-testid="geo-hit"><b>{r.f.properties._label}</b>&nbsp;<span className="t-meta">{r.layer.title.split(" — ")[0]}</span></button>)}</div>}</section>
      <section aria-label="Selected feature" data-testid="selected-feature" aria-live="polite">{sel && selLayer ? <div className="panel" style={{ padding: 10 }}>
        <div style={{ display: "flex", gap: 6, alignItems: "center" }}><span className="t-label">Selected · {selLayer.title.split(" — ")[0]}</span><div className="spacer" /><button className="btn sm icon-btn ghost" onClick={() => setSel(null)} aria-label="Clear selection"><X size={14} /></button></div>
        <div style={{ color: "#fff", fontWeight: 600, margin: "4px 0" }} data-testid="selected-title">{sel.props._label}</div>
        <dl style={{ display: "grid", gridTemplateColumns: "auto 1fr", gap: "2px 10px", margin: 0, fontSize: ".78rem" }}>{Object.entries(sel.props).filter(([k, v]) => !HIDE.has(k) && !k.startsWith("_") || k === "_region").filter(([, v]) => v !== null && v !== "" && typeof v !== "object").map(([k, v]) => <><dt key={k + "k"} className="t-meta">{PRETTY[k] || k.replace(/_/g, " ")}</dt><dd key={k + "v"} style={{ margin: 0, wordBreak: "break-word" }}>{typeof v === "number" ? (k.includes("share") || k.startsWith("svi_ep") ? `${v}` : v.toLocaleString(undefined, { maximumFractionDigits: 2 })) : String(v)}</dd></>)}</dl>
        <div className="t-meta" style={{ marginTop: 6 }} data-testid="selected-source"><StateBadge s={selLayer.state as any} /> {selLayer.resolution} · {selLayer.attribution} · {selLayer.license}{selLayer.as_of && ` · as of ${selLayer.as_of}`}</div>
        <button className="btn sm" style={{ marginTop: 6 }} onClick={() => { const f = selLayer.geojson.features.find((x: any) => String(x.properties._id) === sel.id); const b = f && bboxOf(f.geometry); if (b) fit(b, f.geometry.type === "Point" ? 12 : 11); }}><Crosshair size={13} />Zoom to feature</button></div>
        : <div className="t-meta">Hover for a quick summary; click a feature for its attributes and source.</div>}</section>
      {data?.summary && <section aria-label="Feature counts" className="t-meta" data-testid="summary">{Object.entries(data.summary).map(([k, v]) => <div key={k}>{k.replace(/_/g, " ")}: <b>{typeof v === "object" ? Object.entries(v as any).map(([a, b]) => `${a} ${b}`).join(" · ") : (v as number).toLocaleString()}</b></div>)}</section>}
      {data?.unavailable?.length > 0 && <section aria-label="Unavailable data" data-testid="unavailable" className="panel" style={{ padding: 8 }}><div className="t-label">Not available (and why)</div>{data.unavailable.map((u: any) => <div key={u.category} className="t-meta" style={{ marginTop: 4 }}><StateBadge s="unavailable" /> <b>{u.category}</b> — {u.reason}{u.how && u.how !== "—" ? ` To enable: ${u.how}.` : ""}</div>)}</section>}
      <details ref={aboutRef} className="panel" style={{ padding: 8 }} data-testid="about-panel"><summary className="t-label">About this workspace</summary><div style={{ display: "grid", gap: 6, marginTop: 6 }}>{about}</div></details>
    </div></aside>
  </div>;
}
