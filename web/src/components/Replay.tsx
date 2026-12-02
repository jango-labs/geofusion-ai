"use client";
import { useEffect, useRef, useState } from "react";
import { Play, Pause, SkipBack } from "lucide-react";

/** Historical replay of REAL retained observations only: each vessel is drawn at its last reported position (no interpolation). */
export default function Replay({ replay, timeRange }: { replay: { vessels: string[]; points: number[][]; day: string; note: string }; timeRange: { start?: string; end?: string } }) {
  const t0 = new Date(timeRange.start!).getTime() / 1000, t1 = new Date(timeRange.end!).getTime() / 1000;
  const [t, setT] = useState(t0); const [play, setPlay] = useState(false); const [speed, setSpeed] = useState(300);
  const byV = useRef<Map<number, number[][]>>(new Map());
  useEffect(() => { const m = new Map<number, number[][]>(); for (const p of replay.points) { if (!m.has(p[0])) m.set(p[0], []); m.get(p[0])!.push(p); } byV.current = m; }, [replay]);
  useEffect(() => { if (!play) return; let last = performance.now(); let raf = 0;
    const tick = (now: number) => { const dt = (now - last) / 1000; last = now; setT(v => { const n = v + dt * speed; if (n >= t1) { setPlay(false); return t1; } return n; }); raf = requestAnimationFrame(tick); };
    raf = requestAnimationFrame(tick); return () => cancelAnimationFrame(raf); }, [play, speed, t1]);
  useEffect(() => {
    const map = (window as any).__gfmap; if (!map || !map.isStyleLoaded()) return;
    const pts: any[] = [], trails: any[] = [];
    byV.current.forEach((arr, vi) => {
      let k = -1; for (let i = 0; i < arr.length; i++) { if (arr[i][1] <= t) k = i; else break; }
      if (k < 0 || t - arr[k][1] > 900) return;                         // hide if the last report is >15 min old (stale), never extrapolate
      const p = arr[k]; pts.push({ type: "Feature", geometry: { type: "Point", coordinates: [p[2], p[3]] }, properties: { mmsi: replay.vessels[vi], sog_kt: p[4], age_s: Math.round(t - p[1]), _id: `${replay.vessels[vi]}@replay` } });
      const tr = arr.slice(Math.max(0, k - 8), k + 1).map(q => [q[2], q[3]]); if (tr.length > 1) trails.push({ type: "Feature", geometry: { type: "LineString", coordinates: tr }, properties: {} });
    });
    const set = (id: string, feats: any[], layer: any) => { const fc = { type: "FeatureCollection", features: feats }; if (map.getSource(id)) map.getSource(id).setData(fc); else { map.addSource(id, { type: "geojson", data: fc }); map.addLayer(layer); } };
    set("rp-trail", trails, { id: "rp-trail", type: "line", source: "rp-trail", paint: { "line-color": "#cbfffc", "line-opacity": 0.45, "line-width": 1.2 } });
    set("rp-pts", pts, { id: "rp-pts", type: "circle", source: "rp-pts", paint: { "circle-color": "#fad1ff", "circle-radius": 4.5, "circle-stroke-color": "#011d1c", "circle-stroke-width": 1 } });
  }, [t, replay]);
  useEffect(() => () => { const map = (window as any).__gfmap; ["rp-pts", "rp-trail"].forEach(i => { try { map?.getLayer(i) && map.removeLayer(i); map?.getSource(i) && map.removeSource(i); } catch {} }); }, []);
  const clock = new Date(t * 1000).toISOString().slice(11, 16) + "Z";
  return <div style={{ display: "flex", alignItems: "center", gap: 12, width: "100%", flexWrap: "wrap" }} data-testid="replay">
    <button className="btn sm icon-btn" onClick={() => { setT(t0); setPlay(false); }} aria-label="Restart replay"><SkipBack size={14} /></button>
    <button className="btn sm primary" onClick={() => setPlay(p => !p)} aria-label={play ? "Pause replay" : "Play replay"}>{play ? <Pause size={14} /> : <Play size={14} />}{play ? "Pause" : "Play"}</button>
    <input type="range" min={t0} max={t1} step={60} value={t} onChange={e => { setT(Number(e.target.value)); setPlay(false); }} aria-label="Replay time" style={{ flex: 1, minWidth: 160 }} />
    <span className="num" style={{ color: "#fff", minWidth: 120 }}>{replay.day} {clock}</span>
    <div className="seg" role="group" aria-label="Replay speed">{[60, 300, 1200].map(s => <button key={s} aria-pressed={speed === s} onClick={() => setSpeed(s)}>{s === 60 ? "1 min/s" : s === 300 ? "5 min/s" : "20 min/s"}</button>)}</div>
    <span className="t-meta" style={{ flexBasis: "100%" }}>Historical AIS (<span className="state historical">Historical</span>) — real reports, drawn at the last reported position; vessels with no report in 15 min disappear. {replay.note}</span>
  </div>;
}
