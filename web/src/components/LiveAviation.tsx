"use client";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import * as maplibregl from "maplibre-gl";
import { Pause, Play, RefreshCw, RotateCcw, Search, History, SlidersHorizontal, X } from "lucide-react";
import MapView, { BaseMode } from "./MapView";
import NowcoastPanel, { useNowcoast } from "./NowcoastPanel";
import FlightPanel from "./FlightPanel";
import { Banner, StateBadge } from "./ui";
import { api } from "@/lib/api";

const HOME = { center: [-76.3, 37.0] as [number, number], zoom: 6.8 };
const PRESETS: Record<string, { c: [number, number]; z: number }> = { "Mid-Atlantic": { c: [-76.3, 37.0], z: 6.8 }, "New York": { c: [-73.9, 40.7], z: 7 }, Atlanta: { c: [-84.4, 33.6], z: 7 }, Chicago: { c: [-87.9, 41.9], z: 7 }, Dallas: { c: [-97.0, 32.9], z: 7 }, "Los Angeles": { c: [-118.4, 34.0], z: 7 }, London: { c: [-0.5, 51.5], z: 7 } };
const NC_KEYS = ["radar", "goes_ir", "goes_vis", "warnings", "lightning"];
const SEV: Record<string, string> = { Extreme: "#f2796f", Severe: "#e8b84a", Moderate: "#cbfffc", Minor: "#5fd6c7" };
const EMPTY = { type: "FeatureCollection", features: [] } as any;
const POLL_MS = 4000;
const SRC: Record<string, string> = { adsb_lol: "adsb.lol", adsb_fi: "adsb.fi", opensky: "OpenSky" };

interface Trk { hex: string; cs: string | null; reg: string | null; type: string | null; own: string | null; cat: string | null; alt: number | null; gnd: boolean; gs: number | null; trk: number | null; vr: number | null; sq: string | null; src: string; t: number; age_s: number;
  from: [number, number]; to: [number, number]; hFrom: number; hTo: number; t0: number; dur: number; lost?: boolean }

const angDiff = (a: number, b: number) => ((b - a + 540) % 360) - 180;
const clientId = () => { try { let c = sessionStorage.getItem("gf_av_client"); if (!c) { c = "c" + Math.random().toString(36).slice(2, 10) + Date.now().toString(36); sessionStorage.setItem("gf_av_client", c); } return c; } catch { return "c" + Math.random().toString(36).slice(2, 10); } };
const ageTxt = (s: number | null | undefined) => (s === null || s === undefined ? "n/a" : s < 90 ? `${Math.round(s)} s` : `${Math.round(s / 60)} min`);

export default function LiveAviation() {
  const router = useRouter(); const cid = useRef<string>(""); if (!cid.current) cid.current = clientId();
  const store = useRef<Map<string, Trk>>(new Map()); const mapRef = useRef<any>(null); const raf = useRef<number>(0); const lastFrame = useRef(0);
  const [base, setBase] = useState<BaseMode>("offline"); const [paused, setPaused] = useState(false); const [replay, setReplay] = useState<{ frames: any[]; i: number; playing: boolean; note: string } | null>(null);
  const [snap, setSnap] = useState<any>(null); const [err, setErr] = useState<string | null>(null); const [count, setCount] = useState(0); const [now, setNow] = useState(Date.now());
  const [sel, setSel] = useState<string | null>(null); const selRef = useRef<string | null>(null); selRef.current = sel;
  const [detail, setDetail] = useState<any>(null); const [liveTel, setLiveTel] = useState<any>(null); const [dErr, setDErr] = useState<string | null>(null); const [dLoad, setDLoad] = useState(false);
  const [follow, setFollow] = useState(false); const followRef = useRef(false); followRef.current = follow; const [trailMin, setTrailMin] = useState(30); const [windowMin, setWindowMin] = useState(30);
  const [analyzing, setAnalyzing] = useState(false); const [aMsg, setAMsg] = useState<string | null>(null); const [retention, setRetention] = useState(120);
  const [showLayers, setShowLayers] = useState(false); const [showAlerts, setShowAlerts] = useState(false); const [alertInfo, setAlertInfo] = useState<any>(null); const [showTrails, setShowTrails] = useState(true);
  const [f, setF] = useState({ altMin: 0, altMax: 60000, gsMin: 0, gsMax: 700, ground: true, cat: "all", fresh: 0, q: "" }); const fRef = useRef(f); fRef.current = f;
  const [q, setQ] = useState(""); const [hits, setHits] = useState<any[] | null>(null); const [searchMsg, setSearchMsg] = useState<string | null>(null);
  const nc = useNowcoast(NC_KEYS); const sinceRef = useRef<string | undefined>(undefined); const pausedRef = useRef(false); pausedRef.current = paused || !!replay;
  const obsLog = useRef<Map<string, [number, number, number][]>>(new Map()); const markers = useRef<maplibregl.Marker[]>([]); const [ready, setReady] = useState(false);

  // ---------------- map plumbing (own sources, drawn above the nowCOAST rasters)
  useEffect(() => {
    const iv = setInterval(() => {
      const m = (window as any).__gfmap; if (!m || !m.isStyleLoaded() || m.getSource("av-ac")) { if (m?.getSource("av-ac")) clearInterval(iv); return; }
      mapRef.current = m; (window as any).__gfav = { store: store.current, log: obsLog.current, frameMs: [] as number[], polls: 0 };
      m.addSource("av-alerts", { type: "geojson", data: EMPTY });
      m.addLayer({ id: "av-alerts-fill", type: "fill", source: "av-alerts", layout: { visibility: "none" }, paint: { "fill-color": ["match", ["get", "severity"], "Extreme", SEV.Extreme, "Severe", SEV.Severe, "Moderate", SEV.Moderate, "Minor", SEV.Minor, "#8fa09e"], "fill-opacity": 0.2 } });
      m.addLayer({ id: "av-alerts-line", type: "line", source: "av-alerts", layout: { visibility: "none" }, paint: { "line-color": ["match", ["get", "severity"], "Extreme", SEV.Extreme, "Severe", SEV.Severe, "Moderate", SEV.Moderate, "Minor", SEV.Minor, "#8fa09e"], "line-width": 1.1, "line-opacity": 0.8 } });
      m.addSource("av-trail", { type: "geojson", data: EMPTY }); m.addSource("av-route", { type: "geojson", data: EMPTY });
      m.addLayer({ id: "av-route-line", type: "line", source: "av-route", paint: { "line-color": "#cbfffc", "line-width": 1.4, "line-opacity": 0.55, "line-dasharray": [2, 2] } });
      m.addLayer({ id: "av-trail-line", type: "line", source: "av-trail", paint: { "line-color": "#fad1ff", "line-width": 2.6, "line-opacity": 0.95 } });
      m.addSource("av-ac", { type: "geojson", data: EMPTY });
      m.addSource("av-ac-c", { type: "geojson", data: EMPTY, cluster: true, clusterRadius: 42, clusterMaxZoom: 8 } as any);
      m.addLayer({ id: "av-ac-cl", type: "circle", source: "av-ac-c", filter: ["has", "point_count"], layout: { visibility: "none" }, paint: { "circle-color": "#00827c", "circle-opacity": 0.85, "circle-stroke-color": "#cbfffc", "circle-stroke-width": 1.2, "circle-radius": ["step", ["get", "point_count"], 10, 10, 14, 50, 19, 150, 25] } });
      m.addLayer({ id: "av-ac-cl1", type: "symbol", source: "av-ac-c", filter: ["!", ["has", "point_count"]], layout: { visibility: "none", "icon-image": "gf-arrow-aqua", "icon-size": 0.4, "icon-rotate": ["to-number", ["coalesce", ["get", "trk"], 0], 0], "icon-rotation-alignment": "map", "icon-allow-overlap": true } });
      m.addLayer({ id: "av-sel-ring", type: "circle", source: "av-ac", filter: ["==", ["get", "sel"], true], paint: { "circle-radius": 16, "circle-color": "rgba(0,0,0,0)", "circle-stroke-color": "#ffffff", "circle-stroke-width": 2.2 } });
      m.addLayer({ id: "av-ac-sym", type: "symbol", source: "av-ac", layout: { "icon-image": ["case", ["==", ["get", "sel"], true], "gf-arrow-pink", "gf-arrow-aqua"], "icon-size": ["interpolate", ["linear"], ["zoom"], 4, 0.34, 8, 0.55, 12, 0.85], "icon-rotate": ["to-number", ["coalesce", ["get", "trk"], 0], 0], "icon-rotation-alignment": "map", "icon-allow-overlap": true, "icon-ignore-placement": true },
        paint: { "icon-opacity": ["case", ["==", ["get", "lost"], true], 0.3, ["==", ["get", "gnd"], true], 0.55, [">", ["get", "age_s"], 120], 0.45, 1] } });
      m.on("click", (e: any) => {
        const r = 10; const fs = m.queryRenderedFeatures([[e.point.x - r, e.point.y - r], [e.point.x + r, e.point.y + r]], { layers: ["av-ac-sym", "av-ac-cl1"] });
        if (fs.length) { fs.sort((a: any, b: any) => Math.hypot(a.geometry.coordinates[0] - e.lngLat.lng, a.geometry.coordinates[1] - e.lngLat.lat) - Math.hypot(b.geometry.coordinates[0] - e.lngLat.lng, b.geometry.coordinates[1] - e.lngLat.lat)); choose(fs[0].properties.hex); }
      });
      m.on("mousemove", (e: any) => { const r = 8; m.getCanvas().style.cursor = m.queryRenderedFeatures([[e.point.x - r, e.point.y - r], [e.point.x + r, e.point.y + r]], { layers: ["av-ac-sym", "av-ac-cl1"] }).length ? "pointer" : ""; });
      ["mousedown", "touchstart", "wheel", "dblclick"].forEach(ev => m.on(ev, (e: any) => { if (e.originalEvent && followRef.current) setFollow(false); }));      // the user taking the map over ends following
      m.on("zoomend", renderNow); m.setCenter(HOME.center); m.setZoom(HOME.zoom);
      setReady(true); clearInterval(iv);
    }, 300);
    return () => { clearInterval(iv); markers.current.forEach(x => x.remove()); cancelAnimationFrame(raf.current); };
  }, []);  // eslint-disable-line react-hooks/exhaustive-deps

  // ---------------- filters + rendering (positions are tweened between OBSERVED positions only)
  const passes = (a: Trk) => { const x = fRef.current;
    if (a.hex === selRef.current) return true;
    if (a.gnd) { if (!x.ground) return false; } else if (a.alt != null && (a.alt < x.altMin || a.alt > x.altMax)) return false;
    if (a.gs != null && (a.gs < x.gsMin || a.gs > x.gsMax)) return false;
    if (x.fresh && a.age_s > x.fresh) return false;
    if (x.cat !== "all") { const c = a.cat || ""; if (x.cat === "heavy" && !["A4", "A5"].includes(c)) return false; if (x.cat === "large" && c !== "A3") return false; if (x.cat === "small" && !["A1", "A2"].includes(c)) return false; if (x.cat === "rotor" && c !== "A7") return false; if (x.cat === "other" && (["A1", "A2", "A3", "A4", "A5", "A7"].includes(c))) return false; }
    const t = x.q.trim().toLowerCase(); if (t && !`${a.cs || ""} ${a.reg || ""} ${a.hex} ${a.type || ""} ${a.own || ""}`.toLowerCase().includes(t)) return false;
    return true; };
  const frame = useCallback((tm: number) => {
    const m = mapRef.current; if (!m || !m.getSource("av-ac")) return; const ft0 = performance.now(); const feats: any[] = []; const cl: any[] = []; let n = 0;
    store.current.forEach(a => { if (!passes(a)) return; n++;
      const k = a.dur > 0 ? Math.min(1, Math.max(0, (tm - a.t0) / a.dur)) : 1; const e = k * k * (3 - 2 * k);
      const lon = a.from[0] + (a.to[0] - a.from[0]) * e, lat = a.from[1] + (a.to[1] - a.from[1]) * e, h = (a.hFrom + angDiff(a.hFrom, a.hTo) * e + 360) % 360;
      feats.push({ type: "Feature", id: undefined, geometry: { type: "Point", coordinates: [lon, lat] }, properties: { hex: a.hex, trk: h, gnd: a.gnd, age_s: a.age_s + (tm - a.t0) / 1000, sel: a.hex === selRef.current, lost: !!a.lost } });
      if (cl.length < 5000) cl.push({ type: "Feature", geometry: { type: "Point", coordinates: a.to }, properties: { hex: a.hex, trk: a.hTo } });
      if (a.hex === selRef.current && followRef.current) m.easeTo({ center: [lon, lat], duration: 250, essential: true });
    });
    (m.getSource("av-ac") as any).setData({ type: "FeatureCollection", features: feats }); setCount(n);
    const clustered = n > 400 && m.getZoom() < 6.5;
    ["av-ac-sym", "av-sel-ring"].forEach(l => m.setLayoutProperty(l, "visibility", clustered ? "none" : "visible")); ["av-ac-cl", "av-ac-cl1"].forEach(l => m.setLayoutProperty(l, "visibility", clustered ? "visible" : "none"));
    if (clustered && (frame as any)._cn !== cl.length) { (frame as any)._cn = cl.length; (m.getSource("av-ac-c") as any).setData({ type: "FeatureCollection", features: cl }); }
    const fm = (window as any).__gfav?.frameMs; if (fm) { fm.push(performance.now() - ft0); if (fm.length > 240) fm.shift(); }
  }, []);  // eslint-disable-line react-hooks/exhaustive-deps
  const renderNow = useCallback(() => frame(performance.now()), [frame]);
  useEffect(() => { // animation loop: ~8 fps, only while visible and not paused
    if (!ready) return; let stop = false;
    const loop = (tm: number) => { if (stop) return; if (tm - lastFrame.current > 125 && !document.hidden) { lastFrame.current = tm; frame(tm); } raf.current = requestAnimationFrame(loop); };
    raf.current = requestAnimationFrame(loop); return () => { stop = true; cancelAnimationFrame(raf.current); };
  }, [ready, frame]);
  useEffect(() => { renderNow(); }, [f, sel, renderNow]);
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(t); }, []);

  // ---------------- polling the shared backend hub
  const ingest = useCallback((items: any[]) => {
    const tm = performance.now(); const seen = new Set<string>();
    for (const a of items) {
      seen.add(a.hex); { const L = obsLog.current.get(a.hex) || []; if (!L.length || L[L.length - 1][0] !== a.t) { L.push([a.t, a.lon, a.lat]); if (L.length > 400) L.shift(); obsLog.current.set(a.hex, L); } } const o = store.current.get(a.hex); const to: [number, number] = [a.lon, a.lat]; const h = a.trk ?? o?.hTo ?? 0;
      if (!o) { store.current.set(a.hex, { ...a, from: to, to, hFrom: h, hTo: h, t0: tm, dur: 0 }); continue; }
      if (a.t !== o.t || o.to[0] !== to[0] || o.to[1] !== to[1]) {
        const k = o.dur > 0 ? Math.min(1, (tm - o.t0) / o.dur) : 1; const e = k * k * (3 - 2 * k);
        const cur: [number, number] = [o.from[0] + (o.to[0] - o.from[0]) * e, o.from[1] + (o.to[1] - o.from[1]) * e]; const gap = a.t - o.t;
        Object.assign(o, a, { from: gap > 120 ? to : cur, to, hFrom: (o.hFrom + angDiff(o.hFrom, o.hTo) * e + 360) % 360, hTo: h, t0: tm, dur: gap > 120 ? 0 : Math.min(12000, Math.max(1500, gap * 1000)), lost: false });
      } else Object.assign(o, a, { lost: false });
    }
    store.current.forEach((o, hx) => { if (!seen.has(hx)) { if (hx === selRef.current) { o.lost = true; } else store.current.delete(hx); } });
  }, []);

  const pollOnce = useCallback(async (force = false) => {
    const m = mapRef.current; if (!m) return; const b = m.getBounds();
    try {
      if ((window as any).__gfav) (window as any).__gfav.polls++;
      const r = await api.av.live([b.getWest(), b.getSouth(), b.getEast(), b.getNorth()], cid.current, force ? undefined : sinceRef.current, force);
      setSnap((s: any) => ({ ...(s || {}), ...r, aircraft: undefined, rx: Date.now() })); setErr(null); sinceRef.current = r.token;
      if (!r.unchanged && r.aircraft && r.last_success_at) { ingest(r.aircraft); renderNow(); }      // a region that has never had data must not wipe the aircraft already shown
    } catch (e: any) { setErr(e.message); }
  }, [ingest, renderNow]);
  useEffect(() => { if (!ready) return; let dead = false, timer: any;
    const tick = async () => { if (!dead && !pausedRef.current && !document.hidden) await pollOnce(); if (!dead) timer = setTimeout(tick, POLL_MS); };
    tick(); const onMove = () => { if (followRef.current) return; sinceRef.current = undefined; if (!pausedRef.current) pollOnce(); }; const m = mapRef.current; let deb: any; const h = () => { clearTimeout(deb); deb = setTimeout(onMove, 500); }; m.on("moveend", h);
    return () => { dead = true; clearTimeout(timer); clearTimeout(deb); m.off("moveend", h); };
  }, [ready, pollOnce]);
  useEffect(() => { fetch("/api/aviation/status").then(r => r.json()).then(s => setRetention(s.retention_min)).catch(() => {}); fetch("/api/aviation/reference/warm", { method: "POST" }).catch(() => {}); }, []);

  // ---------------- NWS alert overlay (existing live layer; display only)
  useEffect(() => {
    const m = mapRef.current; if (!ready || !m) return; ["av-alerts-fill", "av-alerts-line"].forEach(l => m.setLayoutProperty(l, "visibility", showAlerts ? "visible" : "none"));
    if (!showAlerts) return; let dead = false;
    let busy = false, deb: any;
    const load = async () => { if (busy) return; busy = true; const b = m.getBounds(); try { const r = await api.live("alerts", [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()]); if (dead) return; (m.getSource("av-alerts") as any).setData(r.spec.geojson); setAlertInfo({ count: r.count, state: r.state, at: r.retrieved_at, err: r.error }); } catch (e: any) { if (!dead) setAlertInfo({ err: e.message }); } finally { busy = false; } };
    const onMove = () => { if (followRef.current) return; clearTimeout(deb); deb = setTimeout(load, 1500); };           // one request at a time, debounced, never while the map is being driven by Follow
    load(); const t = setInterval(load, 120000); m.on("moveend", onMove); return () => { dead = true; clearInterval(t); clearTimeout(deb); m.off("moveend", onMove); };
  }, [showAlerts, ready]);

  // ---------------- selection, detail, trail, route markers
  const choose = useCallback((hex: string) => { setSel(hex); setDetail(null); setLiveTel(null); setAMsg(null); setDErr(null); }, []);
  const loadDetail = useCallback(async (hex: string) => {
    setDLoad(true); try { const d = await api.av.aircraft(hex, trailMin); if (selRef.current === hex) { setDetail(d); setDErr(null); } } catch (e: any) { setDErr(e.message); } finally { setDLoad(false); }
  }, [trailMin]);
  useEffect(() => { if (!sel) return; loadDetail(sel); const t = setInterval(() => loadDetail(sel), 30000); return () => clearInterval(t); }, [sel, loadDetail]);
  useEffect(() => { if (!sel || replay) return; let dead = false; const t = setInterval(async () => { try { const p = await api.av.position(sel); if (!dead) { setLiveTel(p.telemetry); setDetail((d: any) => (d ? { ...d, signal: p.signal } : d)); } } catch {} }, 4000); return () => { dead = true; clearInterval(t); }; }, [sel, replay]);
  const drawTrail = useCallback(async () => {
    const m = mapRef.current; if (!m || !ready) return;
    if (!sel || !showTrails) { (m.getSource("av-trail") as any)?.setData(EMPTY); return; }
    try { const t = await api.av.trail(sel, trailMin); if (selRef.current !== sel) return;
      (m.getSource("av-trail") as any).setData({ type: "FeatureCollection", features: t.segments.map((s: any) => ({ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: s } })) }); } catch {}
  }, [sel, trailMin, ready, showTrails]);
  useEffect(() => { drawTrail(); if (!sel) return; const t = setInterval(drawTrail, 8000); return () => clearInterval(t); }, [drawTrail, sel]);
  useEffect(() => { // origin / destination / published-route markers: DOM labels (no glyph server offline)
    const m = mapRef.current; markers.current.forEach(x => x.remove()); markers.current = []; if (!m || !detail) { (m?.getSource("av-route") as any)?.setData(EMPTY); return; }
    const mk = (a: any, kind: string, color: string) => { if (!a?.lat) return; const el = document.createElement("div"); el.setAttribute("data-testid", `marker-${kind}`); el.title = `${kind}: ${a.name || a.icao}`; el.textContent = a.iata || a.icao;
      el.style.cssText = `background:${color};color:#011d1c;font:600 10px Inter Variable,system-ui;border-radius:6px;padding:1px 5px;border:1px solid #011d1c;pointer-events:none`; markers.current.push(new maplibregl.Marker({ element: el }).setLngLat([a.lon, a.lat]).addTo(m)); };
    const o = detail.route?.observed; mk(o?.origin, "observed-origin", "#fad1ff"); mk(o?.destination, "observed-destination", "#fad1ff");
    const lines: any[] = []; const pr = detail.route?.published; if (pr?.available) pr.routes.forEach((r: any) => { const pts = r.airports.filter((a: any) => a.lat != null); if (pts.length > 1) lines.push({ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: pts.map((a: any) => [a.lon, a.lat]) } });
      r.airports.forEach((a: any, i: number) => { if (a.lat != null && !(o?.origin?.icao === a.icao) && !(o?.destination?.icao === a.icao)) mk(a, `published-${i === 0 ? "start" : i === r.airports.length - 1 ? "end" : "stop"}`, "#cbfffc"); }); });
    (m.getSource("av-route") as any)?.setData({ type: "FeatureCollection", features: lines });
  }, [detail]);

  // ---------------- controls
  async function doSearch(text: string) {
    if (text.trim().length < 2) { setHits(null); return; } try { const r = await api.av.search(text.trim()); setHits(r.results); setSearchMsg(r.results.length ? null : (r.note || "No match")); } catch (e: any) { setSearchMsg(e.message); setHits([]); }
  }
  useEffect(() => { const t = setTimeout(() => doSearch(q), 350); return () => clearTimeout(t); }, [q]);
  const pick = (h: any) => { const m = mapRef.current; setHits(null); setQ(""); const tm = performance.now(); const to: [number, number] = [h.lon, h.lat];
    if (!store.current.has(h.hex)) store.current.set(h.hex, { hex: h.hex, cs: h.cs, reg: h.reg, type: h.type, own: h.own, cat: null, alt: h.alt, gnd: h.alt === 0, gs: h.gs, trk: h.trk, vr: null, sq: null, src: "adsb_lol", t: h.t, age_s: 0, from: to, to, hFrom: h.trk || 0, hTo: h.trk || 0, t0: tm, dur: 0 });
    choose(h.hex); m?.flyTo({ center: to, zoom: Math.max(m.getZoom(), 8.5), duration: 700 }); };
  async function analyze(w: number) {
    if (!sel) return; setAnalyzing(true); setAMsg(null);
    try { const r = await api.av.analyze(sel, w, nc.layers.filter(l => nc.on[l.id]).map(l => l.id)); router.push(`/exec/${r.execution_id}`); } catch (e: any) { setAMsg(e.message); } finally { setAnalyzing(false); }
  }
  async function startReplay() {
    const m = mapRef.current; const b = m.getBounds(); try { const r = await api.av.replay([b.getWest(), b.getSouth(), b.getEast(), b.getNorth()], 15); if (!r.frames.length) { setErr(r.note); return; } setReplay({ frames: r.frames, i: 0, playing: true, note: r.note }); } catch (e: any) { setErr(e.message); }
  }
  useEffect(() => { if (!replay) return; const fr = replay.frames[replay.i]; if (!fr) return; const tm = performance.now();
    store.current.clear(); fr.aircraft.forEach((a: any) => { const to: [number, number] = [a.lon, a.lat]; store.current.set(a.hex, { hex: a.hex, cs: null, reg: null, type: null, own: null, cat: null, alt: a.alt_ft, gnd: !!a.gnd, gs: a.gs_kt, trk: a.trk, vr: null, sq: null, src: "adsb_lol", t: a.t, age_s: fr.t - a.t, from: to, to, hFrom: a.trk || 0, hTo: a.trk || 0, t0: tm, dur: 0 }); });
    renderNow(); if (!replay.playing) return; const t = setTimeout(() => setReplay(r => r && (r.i + 1 < r.frames.length ? { ...r, i: r.i + 1 } : { ...r, playing: false })), 450); return () => clearTimeout(t);
  }, [replay?.i, replay?.playing]);  // eslint-disable-line react-hooks/exhaustive-deps
  const resetView = () => { const m = mapRef.current; m?.flyTo({ center: HOME.center, zoom: HOME.zoom, duration: 600 }); setFollow(false); };
  const skew = snap?.server_time ? snap.rx - snap.server_time * 1000 : 0;      // browser clock − server clock, so remote (Tailscale) browsers with skewed clocks stay correct
  const sinceOk = snap?.last_success_at ? Math.max(0, (now - skew - new Date(snap.last_success_at).getTime()) / 1000) : null;
  const derived = !snap ? "OFFLINE" : (err || sinceOk === null) && (sinceOk === null || sinceOk > 600) ? "OFFLINE" : ((err && (sinceOk ?? 0) > 20) || (sinceOk !== null && sinceOk > 45)) && snap.status === "LIVE" ? "STALE" : snap.status;
  const status = replay ? "REPLAY" : paused ? "PAUSED" : derived;
  const badge = { LIVE: ["live", "LIVE"], STALE: ["cached", "STALE"], OFFLINE: ["unavailable", "OFFLINE"], REPLAY: ["historical", "REPLAY"], PAUSED: ["cached", "PAUSED"] }[status as string] || ["unavailable", "OFFLINE"];
  const catCounts = useMemo(() => null, []);

  return <div className="ws" data-testid="live-aviation">
    <div className="mapcol">
      <MapView layers={[]} visible={{}} opacity={{}} base={base} rasters={nc.rasters} onRasterStatus={nc.onRasterStatus} ariaLabel="Live aviation map" bbox={null} />
      <div className="maptools" style={{ right: 10, flexWrap: "wrap", justifyContent: "flex-end", maxWidth: "70%" }}>
        <div className="seg" role="group" aria-label="Basemap"><button aria-pressed={base === "offline"} onClick={() => setBase("offline")}>Offline</button><button aria-pressed={base === "usgs"} onClick={() => setBase("usgs")}>USGS</button><button aria-pressed={base === "osm"} onClick={() => setBase("osm")}>OSM</button></div>
      </div>
      <div className="layerbox" style={{ width: 330, maxHeight: "calc(100% - 20px)", top: 10 }} aria-label="Live aviation controls">
        <div style={{ padding: "6px 6px 0" }}><div className="seg" role="group" aria-label="Aviation mode"><button aria-pressed="true" data-testid="mode-live">Live Tracking</button><button onClick={() => router.push("/run/aviation_weather")} data-testid="mode-analytical">Analytical demo</button></div></div>
        <div data-testid="av-status" style={{ display: "grid", gap: 6, padding: 6 }}>
          <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}><span data-testid="av-state"><StateBadge s={badge[0]} label={badge[1]} /></span>
            <span className="t-meta num" data-testid="av-count">{count} aircraft</span>
            <span className="t-meta" data-testid="av-source" title={snap?.attribution || undefined}>{snap?.source ? `${SRC[snap.source] || snap.source}${snap.source === "adsb_lol" ? "" : " (fallback)"}` : "no source yet"}</span></div>
          <div className="t-meta" data-testid="av-updated">{replay ? `Replaying retained observations — ${new Date(replay.frames[replay.i].t * 1000).toISOString().slice(11, 19)}Z` : snap?.last_success_at ? `Updated ${ageTxt(sinceOk)} ago (${snap.last_success_at.slice(11, 19)}Z) · data age ≈ ${ageTxt(snap.age_s)} · polls every ${snap.poll_interval_s}s` : "Waiting for first update…"}{snap?.shared_clients > 1 ? ` · ${snap.shared_clients} sessions share this poll` : ""}</div>
          {snap?.attribution && snap.source !== "adsb_lol" && <div className="t-meta" data-testid="av-attribution">{snap.attribution}</div>}
          {snap?.warnings?.slice(0, 2).map((w: string, i: number) => <div key={i} className="t-meta" style={{ color: "var(--warn)" }}>△ {w}</div>)}
          {(err || snap?.error) && status !== "LIVE" && <div className="t-meta" style={{ color: "var(--warn)" }} data-testid="av-error">{err ? `Backend unreachable or refused the request: ${err}. Showing the last data received.` : snap.error}</div>}
          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
            <button className="btn sm" onClick={() => { setReplay(null); setPaused(p => !p); }} data-testid="av-pause" aria-pressed={paused}>{paused ? <><Play size={13} />Resume</> : <><Pause size={13} />Pause</>}</button>
            <button className="btn sm" onClick={() => pollOnce(true)} data-testid="av-refresh" disabled={!!replay}><RefreshCw size={13} />Refresh</button>
            <button className="btn sm" onClick={resetView} data-testid="av-reset"><RotateCcw size={13} />Reset view</button>
            <button className="btn sm" onClick={() => (replay ? (setReplay(null), sinceRef.current = undefined, store.current.clear(), pollOnce(true)) : startReplay())} data-testid="av-replay" aria-pressed={!!replay}><History size={13} />{replay ? "Exit replay" : "Replay 15 min"}</button>
          </div>
          {replay && <div style={{ display: "grid", gap: 4 }}><input type="range" min={0} max={replay.frames.length - 1} value={replay.i} onChange={e => setReplay(r => r && { ...r, i: Number(e.target.value), playing: false })} aria-label="Replay position" />
            <div style={{ display: "flex", gap: 6 }}><button className="btn sm" onClick={() => setReplay(r => r && { ...r, playing: !r.playing })}>{replay.playing ? "Pause replay" : "Play replay"}</button></div><div className="t-meta">{replay.note}</div></div>}
        </div>
        <div style={{ padding: "0 6px 6px", display: "grid", gap: 6 }}>
          <label className="t-meta" style={{ position: "relative", display: "block" }}><span className="visually-hidden">Search aircraft</span>
            <input value={q} onChange={e => setQ(e.target.value)} placeholder="Search callsign, tail, ICAO24, airline…" aria-label="Search aircraft by callsign, registration, ICAO24 or airline" data-testid="av-search" style={{ width: "100%", paddingLeft: 26 }} />
            <Search size={13} style={{ position: "absolute", left: 8, top: 9, color: "var(--text-3)" }} aria-hidden /></label>
          {hits && <div role="listbox" aria-label="Search results" data-testid="av-hits" className="panel" style={{ padding: 4, maxHeight: 180, overflowY: "auto" }}>
            {hits.length === 0 && <div className="t-meta" style={{ padding: 6 }}>{searchMsg || "No match"}</div>}
            {hits.map(h => <button key={h.hex} role="option" className="btn sm ghost" style={{ width: "100%", justifyContent: "flex-start", textAlign: "left" }} onClick={() => pick(h)} data-testid="av-hit"><b>{h.cs || h.reg || h.hex.toUpperCase()}</b>&nbsp;<span className="t-meta">{[h.reg, h.type, h.airline || h.own].filter(Boolean).join(" · ")}</span></button>)}
          </div>}
          <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }} aria-label="Area presets">{Object.entries(PRESETS).map(([k, v]) => <button key={k} className="chip sm" style={{ cursor: "pointer" }} onClick={() => mapRef.current?.flyTo({ center: v.c, zoom: v.z, duration: 700 })}>{k}</button>)}</div>
          <details open={showLayers} onToggle={e => setShowLayers((e.target as HTMLDetailsElement).open)} data-testid="av-filters"><summary className="t-label" style={{ cursor: "pointer" }}><SlidersHorizontal size={12} /> Filters</summary>
            <div style={{ display: "grid", gap: 6, marginTop: 6 }}>
              <label className="t-meta">altitude {f.altMin.toLocaleString()}–{f.altMax.toLocaleString()} ft
                <input type="range" min={0} max={60000} step={1000} value={f.altMin} onChange={e => setF(x => ({ ...x, altMin: Math.min(Number(e.target.value), x.altMax) }))} aria-label="Minimum altitude" /><input type="range" min={0} max={60000} step={1000} value={f.altMax} onChange={e => setF(x => ({ ...x, altMax: Math.max(Number(e.target.value), x.altMin) }))} aria-label="Maximum altitude" /></label>
              <label className="t-meta">ground speed {f.gsMin}–{f.gsMax} kt
                <input type="range" min={0} max={700} step={10} value={f.gsMin} onChange={e => setF(x => ({ ...x, gsMin: Math.min(Number(e.target.value), x.gsMax) }))} aria-label="Minimum ground speed" /><input type="range" min={0} max={700} step={10} value={f.gsMax} onChange={e => setF(x => ({ ...x, gsMax: Math.max(Number(e.target.value), x.gsMin) }))} aria-label="Maximum ground speed" /></label>
              <label className="t-meta">aircraft category <select value={f.cat} onChange={e => setF(x => ({ ...x, cat: e.target.value }))} aria-label="Aircraft category"><option value="all">All</option><option value="small">Light / small (A1–A2)</option><option value="large">Large (A3)</option><option value="heavy">Heavy / high-vortex (A4–A5)</option><option value="rotor">Rotorcraft (A7)</option><option value="other">Other / unreported</option></select></label>
              <label className="t-meta">data freshness <select value={f.fresh} onChange={e => setF(x => ({ ...x, fresh: Number(e.target.value) }))} aria-label="Maximum position age"><option value={0}>Any age</option><option value={30}>≤ 30 s</option><option value={120}>≤ 2 min</option><option value={300}>≤ 5 min</option></select></label>
              <label className="t-meta"><input type="checkbox" checked={f.ground} onChange={e => setF(x => ({ ...x, ground: e.target.checked }))} /> include aircraft on the ground</label>
              <input placeholder="filter by callsign, type, tail…" value={f.q} onChange={e => setF(x => ({ ...x, q: e.target.value }))} aria-label="Filter visible aircraft" data-testid="av-filter-q" />
              <button className="btn sm ghost" onClick={() => setF({ altMin: 0, altMax: 60000, gsMin: 0, gsMax: 700, ground: true, cat: "all", fresh: 0, q: "" })}>Clear filters</button>
              <div className="t-meta">Area: the current map view, adapted automatically (provider cap 250 nm radius — zoom in if asked).</div></div></details>
          <details data-testid="av-layers"><summary className="t-label" style={{ cursor: "pointer" }}>Layers &amp; weather</summary>
            <div style={{ display: "grid", gap: 6, marginTop: 6 }}>
              <label className="t-meta"><input type="checkbox" checked={showTrails} onChange={e => setShowTrails(e.target.checked)} /> observed trail of selected aircraft</label>
              <label className="t-meta"><input type="checkbox" checked={showAlerts} onChange={e => setShowAlerts(e.target.checked)} data-testid="av-alerts-toggle" /> NWS alerts &amp; advisories (forecast products)</label>
              {showAlerts && alertInfo && <div className="t-meta" data-testid="av-alerts-info">{alertInfo.err ? `Unavailable: ${alertInfo.err}` : `${alertInfo.count} alert polygon(s) · ${alertInfo.state} · ${String(alertInfo.at).slice(11, 19)}Z`}</div>}
              <NowcoastPanel nc={nc} contextNote="Weather imagery is current NOAA data for context. It is display-only and is not used in any calculation." />
              <label className="t-meta">server retention (min) <input type="number" min={15} max={1440} step={15} value={retention} aria-label="Observation retention in minutes" style={{ width: 70 }} onChange={e => setRetention(Number(e.target.value))} onBlur={() => api.av.config(Math.max(15, Math.min(1440, retention || 120))).then(r => setRetention(r.retention_min)).catch(() => {})} /></label></div></details>
        </div>
      </div>
      {err && !snap && <div style={{ position: "absolute", bottom: 14, left: 14, right: 14 }}><Banner kind="err">{err}</Banner></div>}
      <div className="t-meta" style={{ position: "absolute", bottom: 6, left: 56, background: "rgba(1,29,28,.8)", padding: "2px 8px", borderRadius: 8 }}>Positions are last-reported observations; movement between them is animated, never extrapolated. Absence of an aircraft is not evidence it is not flying.</div>
    </div>
    {sel ? <FlightPanel detail={detail} live={liveTel} follow={follow} setFollow={setFollow} trailMin={trailMin} setTrailMin={setTrailMin} retention={retention} onClose={() => { setSel(null); setFollow(false); setDetail(null); }} onAnalyze={analyze} analyzing={analyzing} analyzeMsg={aMsg} windowMin={windowMin} setWindowMin={setWindowMin} loading={dLoad} error={dErr} />
      : <aside className="panelcol" aria-label="Aircraft details"><div className="pad"><div className="t-label">Aircraft details</div>
          <div className="t-meta">Click an aircraft on the map, or search above, to see its flight identity, route information, aircraft type and live telemetry. Anything that cannot be established from a free, reliable source is shown as “Not available”.</div>
          <div className="panel" style={{ padding: 10 }}><div className="t-label">How this works</div><ul className="t-meta" style={{ margin: "4px 0 0 16px", padding: 0 }}><li>One shared server-side poll feeds every browser session (provider-friendly cadence).</li><li>Observed trails come only from observations this app retained.</li><li>Routes are shown as <i>published</i> (unverified) unless observed on the ground by this app.</li></ul></div></div></aside>}
  </div>;
}
