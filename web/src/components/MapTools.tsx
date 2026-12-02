"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import { Search as SearchIcon, Square, Circle as CircleIcon, X, MousePointer2 } from "lucide-react";
import type { LayerSpec } from "@/lib/api";

type Mode = "off" | "box" | "radius";
interface Place { label: string; bbox: [number, number, number, number]; kind: string }
const R = 6371.0088;
const hav = (a: [number, number], b: [number, number]) => { const p = Math.PI / 180, dLat = (b[1] - a[1]) * p, dLon = (b[0] - a[0]) * p; const x = Math.sin(dLat / 2) ** 2 + Math.cos(a[1] * p) * Math.cos(b[1] * p) * Math.sin(dLon / 2) ** 2; return 2 * R * Math.asin(Math.sqrt(x)); };
function circle(c: [number, number], km: number, n = 72): GeoJSON.Feature {
  const p = Math.PI / 180, pts: [number, number][] = [];
  for (let i = 0; i <= n; i++) { const t = (i / n) * 2 * Math.PI, d = km / R; const lat = Math.asin(Math.sin(c[1] * p) * Math.cos(d) + Math.cos(c[1] * p) * Math.sin(d) * Math.cos(t)); const lon = c[0] * p + Math.atan2(Math.sin(t) * Math.sin(d) * Math.cos(c[1] * p), Math.cos(d) - Math.sin(c[1] * p) * Math.sin(lat)); pts.push([lon / p, lat / p]); }
  return { type: "Feature", properties: {}, geometry: { type: "Polygon", coordinates: [pts] } };
}
const bboxOf = (g: any): [number, number, number, number] => { let x0 = 180, y0 = 90, x1 = -180, y1 = -90; const walk = (c: any) => { if (typeof c[0] === "number") { x0 = Math.min(x0, c[0]); x1 = Math.max(x1, c[0]); y0 = Math.min(y0, c[1]); y1 = Math.max(y1, c[1]); } else c.forEach(walk); }; walk(g.coordinates); return [x0, y0, x1, y1]; };

/** Region search (local gazetteer built from the bundled Census boundaries — no external geocoder) and box/radius area selection with per-layer counts. */
export default function MapTools({ layers, visible, onArea }: { layers: LayerSpec[]; visible: Record<string, boolean>; onArea?: (a: { bbox: number[] } | null) => void }) {
  const [places, setPlaces] = useState<Place[]>([]); const [q, setQ] = useState(""); const [open, setOpen] = useState(false);
  const [mode, setMode] = useState<Mode>("off"); const [km, setKm] = useState(25); const [area, setArea] = useState<{ kind: "box" | "radius"; bbox: [number, number, number, number]; center?: [number, number]; km?: number } | null>(null);
  const drag = useRef<{ a: [number, number] } | null>(null);

  useEffect(() => { let dead = false; Promise.all(["states", "counties"].map(n => fetch(`/api/basemap/${n}`).then(r => r.json()))).then(([s, c]) => { if (dead) return;
    const out: Place[] = [];
    s.features.forEach((f: any) => out.push({ label: `${f.properties.NAME} (state)`, bbox: bboxOf(f.geometry), kind: "state" }));
    c.features.forEach((f: any) => out.push({ label: `${f.properties.NAME}, ${f.properties.STUSPS || f.properties.STATE_NAME || ""}`, bbox: bboxOf(f.geometry), kind: "county" }));
    setPlaces(out); }).catch(() => {}); return () => { dead = true; }; }, []);
  const hits = useMemo(() => { const t = q.trim().toLowerCase(); if (t.length < 2) return []; return places.filter(p => p.label.toLowerCase().includes(t)).sort((a, b) => (a.kind === "state" ? -1 : 1) - (b.kind === "state" ? -1 : 1) || a.label.length - b.label.length).slice(0, 8); }, [q, places]);
  const go = (p: Place) => { const m = (window as any).__gfmap; m?.fitBounds([[p.bbox[0], p.bbox[1]], [p.bbox[2], p.bbox[3]]], { padding: 40, duration: 700, maxZoom: 11 }); setOpen(false); setQ(p.label); };

  // area selection interaction
  useEffect(() => {
    const m = (window as any).__gfmap; if (!m || mode === "off") return;
    const canvas = m.getCanvas(); canvas.style.cursor = "crosshair"; if (mode === "box") m.dragPan.disable();
    const draw = (f: GeoJSON.Feature | null) => { if (!m.getSource("area")) { m.addSource("area", { type: "geojson", data: { type: "FeatureCollection", features: [] } }); m.addLayer({ id: "area-fill", type: "fill", source: "area", paint: { "fill-color": "#cbfffc", "fill-opacity": 0.08 } }); m.addLayer({ id: "area-line", type: "line", source: "area", paint: { "line-color": "#cbfffc", "line-width": 2, "line-dasharray": [2, 1] } }); } (m.getSource("area") as any).setData({ type: "FeatureCollection", features: f ? [f] : [] }); };
    const rect = (a: [number, number], b: [number, number]) => ({ type: "Feature", properties: {}, geometry: { type: "Polygon", coordinates: [[[a[0], a[1]], [b[0], a[1]], [b[0], b[1]], [a[0], b[1]], [a[0], a[1]]]] } } as GeoJSON.Feature);
    const down = (e: any) => { const p: [number, number] = [e.lngLat.lng, e.lngLat.lat]; if (mode === "box") drag.current = { a: p }; else { const a = { kind: "radius" as const, center: p, km, bbox: bboxOf(circle(p, km).geometry) }; setArea(a); draw(circle(p, km)); onArea?.({ bbox: a.bbox }); setMode("off"); } };
    const move = (e: any) => { if (mode === "box" && drag.current) draw(rect(drag.current.a, [e.lngLat.lng, e.lngLat.lat])); };
    const up = (e: any) => { if (mode === "box" && drag.current) { const a = drag.current.a, b: [number, number] = [e.lngLat.lng, e.lngLat.lat]; drag.current = null; const bb: [number, number, number, number] = [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[0], b[0]), Math.max(a[1], b[1])]; if (bb[2] - bb[0] > 0.005) { setArea({ kind: "box", bbox: bb }); draw(rect([bb[0], bb[1]], [bb[2], bb[3]])); onArea?.({ bbox: bb }); } setMode("off"); } };
    m.on("mousedown", down); m.on("mousemove", move); m.on("mouseup", up);
    return () => { m.off("mousedown", down); m.off("mousemove", move); m.off("mouseup", up); m.dragPan.enable(); canvas.style.cursor = ""; };
  }, [mode, km]);  // eslint-disable-line
  const clear = () => { setArea(null); onArea?.(null); const m = (window as any).__gfmap; try { m?.getSource("area") && (m.getSource("area") as any).setData({ type: "FeatureCollection", features: [] }); } catch {} };

  const counts = useMemo(() => {
    if (!area) return [];
    const inside = (g: any): boolean => {
      if (!g) return false; if (g.type === "Point") { const c = g.coordinates as [number, number]; return area.kind === "box" ? c[0] >= area.bbox[0] && c[0] <= area.bbox[2] && c[1] >= area.bbox[1] && c[1] <= area.bbox[3] : hav(area.center!, c) <= area.km!; }
      const b = bboxOf(g); return !(b[2] < area.bbox[0] || b[0] > area.bbox[2] || b[3] < area.bbox[1] || b[1] > area.bbox[3]);
    };
    return layers.filter(l => visible[l.id] ?? l.default_visible).map(l => ({ id: l.id, title: l.title, n: l.geojson.features.filter(f => inside(f.geometry)).length, poly: l.geometry_type === "polygon" || l.style.type === "fill" })).filter(x => x.n > 0 || true);
  }, [area, layers, visible]);

  return <>
    <div style={{ position: "absolute", top: 10, left: 10, zIndex: 6, width: 270 }}>
      <div className="askbar" style={{ padding: "0 8px", borderRadius: 10 }}><SearchIcon size={14} color="var(--text-3)" aria-hidden /><label className="visually-hidden" htmlFor="region-search">Search for a state or county</label>
        <input id="region-search" data-testid="region-search" value={q} placeholder="Find a state or county…" onChange={e => { setQ(e.target.value); setOpen(true); }} onFocus={() => setOpen(true)} onKeyDown={e => { if (e.key === "Enter" && hits[0]) go(hits[0]); if (e.key === "Escape") setOpen(false); }} style={{ minHeight: 32, fontSize: ".85rem" }} autoComplete="off" />
        {q && <button className="btn sm icon-btn ghost" onClick={() => { setQ(""); setOpen(false); }} aria-label="Clear search"><X size={13} /></button>}</div>
      {open && hits.length > 0 && <ul role="listbox" aria-label="Matching places" style={{ listStyle: "none", margin: "4px 0 0", padding: 4, background: "var(--kelp)", border: "1px solid var(--line)", borderRadius: 10 }}>{hits.map(h => <li key={h.label} role="option" aria-selected={false}><button className="btn ghost sm" style={{ width: "100%", justifyContent: "flex-start" }} onClick={() => go(h)}>{h.label}</button></li>)}</ul>}
    </div>
    <div style={{ position: "absolute", bottom: 40, right: 10, zIndex: 6, display: "flex", flexDirection: "column", gap: 6, alignItems: "flex-end" }}>
      <div className="seg" role="group" aria-label="Area selection"><button aria-pressed={mode === "box"} onClick={() => setMode(mode === "box" ? "off" : "box")} title="Drag a rectangle on the map" data-testid="area-box"><Square size={12} style={{ verticalAlign: -1 }} /> Box</button>
        <button aria-pressed={mode === "radius"} onClick={() => setMode(mode === "radius" ? "off" : "radius")} title="Click a centre point" data-testid="area-radius"><CircleIcon size={12} style={{ verticalAlign: -1 }} /> Radius</button></div>
      {mode === "radius" && <label className="t-meta" style={{ background: "rgba(1,29,28,.92)", padding: "4px 8px", borderRadius: 8 }}>radius {km} km <input type="range" min={1} max={200} value={km} onChange={e => setKm(Number(e.target.value))} aria-label="Selection radius in km" /></label>}
      {mode !== "off" && <div className="t-meta" style={{ background: "rgba(1,29,28,.92)", padding: "4px 8px", borderRadius: 8 }}><MousePointer2 size={12} style={{ verticalAlign: -2 }} /> {mode === "box" ? "Drag on the map" : "Click the centre"}</div>}
      {area && <div className="panel" data-testid="area-result" style={{ width: 260, background: "rgba(1,29,28,.94)" }} aria-live="polite"><div style={{ display: "flex", alignItems: "center" }}><span className="t-label">{area.kind === "box" ? "Box" : `Radius ${area.km} km`} selection</span><div className="spacer" /><button className="btn sm icon-btn ghost" onClick={clear} aria-label="Clear area selection"><X size={13} /></button></div>
        {counts.map(c => <div key={c.id} className="t-meta" style={{ display: "flex", justifyContent: "space-between" }}><span>{c.title.slice(0, 30)}</span><b className="num">{c.n}</b></div>)}
        <div className="t-meta" style={{ marginTop: 4 }}>Points are tested exactly; polygons count when their bounding box meets the area (screening). Counts cover only visible layers.</div></div>}
    </div></>;
}
