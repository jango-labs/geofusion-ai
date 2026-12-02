"use client";
import { useEffect, useRef, useState, useCallback } from "react";
import * as maplibregl from "maplibre-gl";
if (typeof window !== "undefined") maplibregl.setWorkerUrl("/maplibre/maplibre-gl-worker.mjs");
type MLMap = maplibregl.Map; type GeoJSONSource = maplibregl.GeoJSONSource;
import type { LayerSpec } from "@/lib/api";

export type BaseMode = "offline" | "usgs" | "osm";
export interface Picked { layerId: string; props: Record<string, any>; lngLat: [number, number]; geometryType: string }
const AQUA = "#cbfffc", PINK = "#fad1ff";

const OFFLINE_STYLE = (): maplibregl.StyleSpecification => ({
  version: 8, sources: {
    land: { type: "geojson", data: "/api/basemap/land" }, states: { type: "geojson", data: "/api/basemap/states" }, counties: { type: "geojson", data: "/api/basemap/counties" },
  }, layers: [
    { id: "bg", type: "background", paint: { "background-color": "#011d1c" } },
    { id: "land", type: "fill", source: "land", paint: { "fill-color": "#04403b" } },
    { id: "counties", type: "line", source: "counties", minzoom: 5.5, paint: { "line-color": "#ffffff", "line-opacity": 0.1, "line-width": 0.6 } },
    { id: "states", type: "line", source: "states", paint: { "line-color": "#cbfffc", "line-opacity": 0.28, "line-width": 0.9 } },
  ],
});

function rasterBase(mode: BaseMode): maplibregl.StyleSpecification | null {
  if (mode === "usgs") return { version: 8, sources: { r: { type: "raster", tiles: ["https://basemap.nationalmap.gov/arcgis/rest/services/USGSTopo/MapServer/tile/{z}/{y}/{x}"], tileSize: 256, maxzoom: 15,
    attribution: "Tiles courtesy of the <a href='https://usgs.gov/'>U.S. Geological Survey</a> (public domain)" } }, layers: [{ id: "r", type: "raster", source: "r", paint: { "raster-opacity": 0.55, "raster-saturation": -0.6 } }] };
  if (mode === "osm") return { version: 8, sources: { r: { type: "raster", tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"], tileSize: 256, maxzoom: 19, attribution: "© <a href='https://www.openstreetmap.org/copyright'>OpenStreetMap</a> contributors (ODbL)" } },
    layers: [{ id: "r", type: "raster", source: "r", paint: { "raster-opacity": 0.5, "raster-saturation": -0.7 } }] };
  return null;
}

function icon(kind: "arrow" | "hospital", color: string): ImageData {
  const s = 40, c = document.createElement("canvas"); c.width = c.height = s; const g = c.getContext("2d")!;
  if (kind === "arrow") { g.fillStyle = color; g.strokeStyle = "#011d1c"; g.lineWidth = 2.5; g.beginPath(); g.moveTo(20, 3); g.lineTo(31, 34); g.lineTo(20, 27); g.lineTo(9, 34); g.closePath(); g.fill(); g.stroke(); }
  else { g.fillStyle = color; g.strokeStyle = "#011d1c"; g.lineWidth = 2; g.beginPath(); g.roundRect(5, 5, 30, 30, 8); g.fill(); g.stroke(); g.fillStyle = "#011d1c"; g.fillRect(17, 11, 6, 18); g.fillRect(11, 17, 18, 6); }
  return g.getImageData(0, 0, s, s);
}

function colorExpr(st: any, fallback = AQUA): any {
  const cb = st.colorBy;
  if (cb?.map) { const a: any[] = ["match", ["get", cb.property]]; for (const [k, v] of Object.entries(cb.map)) a.push(k, v); a.push(cb.default || fallback); return a; }
  if (cb?.stops) { const stops = cb.stops as [number, string][]; return ["case", ["==", ["typeof", ["get", cb.property]], "number"], ["interpolate", ["linear"], ["get", cb.property], ...stops.flat()], cb.default || fallback]; }
  if (st.colorFromProperty) return ["coalesce", ["get", st.colorFromProperty], fallback];
  return st.color || fallback;
}

export function layerIds(l: LayerSpec): string[] { return [`gf-${l.id}-fill`, `gf-${l.id}-line`, `gf-${l.id}-pt`, `gf-${l.id}-sym`, `gf-${l.id}-cl`, `gf-${l.id}-hl`]; }

export function addBundleLayer(map: MLMap, l: LayerSpec, visible: boolean, opacity: number) {
  const src = `gf-${l.id}`, st = l.style, vis = visible ? "visible" : "none";
  if (map.getSource(src)) { layerIds(l).forEach(i => map.getLayer(i) && map.removeLayer(i)); map.removeSource(src); }
  const cluster = (st.type === "aircraft" && l.count > 250 && !st.noCluster) || !!st.cluster;
  map.addSource(src, { type: "geojson", data: l.geojson, cluster, clusterRadius: 38, clusterMaxZoom: 7, generateId: true } as any);
  const op = (base: number) => Math.min(1, base * opacity);
  if (st.type === "fill") {
    map.addLayer({ id: `gf-${l.id}-fill`, type: "fill", source: src, filter: ["any", ["==", ["geometry-type"], "Polygon"], ["==", ["geometry-type"], "MultiPolygon"]], layout: { visibility: vis }, paint: { "fill-color": colorExpr(st), "fill-opacity": op(st.fillOpacity ?? 0.3) } });
    map.addLayer({ id: `gf-${l.id}-line`, type: "line", source: src, filter: ["any", ["==", ["geometry-type"], "Polygon"], ["==", ["geometry-type"], "MultiPolygon"]], layout: { visibility: vis }, paint: { "line-color": st.colorBy?.stops ? "#ffffff" : colorExpr(st), "line-opacity": st.colorBy?.stops ? op(0.25) : op(0.9), "line-width": st.lineWidth ?? 1, ...(st.dash ? { "line-dasharray": [2, 2] } : {}) } });
  } else if (st.type === "line") {
    map.addLayer({ id: `gf-${l.id}-line`, type: "line", source: src, layout: { visibility: vis }, paint: { "line-color": colorExpr(st), "line-opacity": op(0.95), "line-width": st.lineWidth ?? 2 } });
  } else if (st.type === "aircraft") {
    const hl = st.highlight;
    map.addLayer({ id: `gf-${l.id}-cl`, type: "circle", source: src, filter: ["has", "point_count"], layout: { visibility: vis }, paint: { "circle-color": "#00827c", "circle-opacity": op(0.8), "circle-stroke-color": AQUA, "circle-stroke-width": 1.2, "circle-radius": ["step", ["get", "point_count"], 9, 10, 13, 50, 18, 150, 24] } });
    map.addLayer({ id: `gf-${l.id}-sym`, type: "symbol", source: src, filter: ["!", ["has", "point_count"]], layout: { visibility: vis, "icon-image": hl ? ["case", ["==", ["get", hl.property], hl.value], "gf-arrow-pink", "gf-arrow-aqua"] : "gf-arrow-aqua", "icon-size": ["interpolate", ["linear"], ["zoom"], 4, 0.32, 9, 0.6, 12, 0.85],
      "icon-rotate": ["to-number", ["coalesce", ["get", st.headingProperty || "track_deg"], 0], 0], "icon-rotation-alignment": "map", "icon-allow-overlap": true, "icon-ignore-placement": true }, paint: { "icon-opacity": ["case", ["==", ["get", "position_age_s"], null], op(1), ["all", [">", ["to-number", ["get", "position_age_s"], 0], 120]], op(0.45), op(1)] } });
  } else if (st.type === "symbol") {
    if (st.cluster) map.addLayer({ id: `gf-${l.id}-cl`, type: "circle", source: src, filter: ["has", "point_count"], layout: { visibility: vis }, paint: { "circle-color": "#00827c", "circle-opacity": 0.85, "circle-stroke-color": AQUA, "circle-stroke-width": 1.2, "circle-radius": ["step", ["get", "point_count"], 10, 10, 14, 50, 19] } });
    map.addLayer({ id: `gf-${l.id}-sym`, type: "symbol", source: src, ...(st.cluster ? { filter: ["!", ["has", "point_count"]] as any } : {}), layout: { visibility: vis, "icon-image": "gf-hospital", "icon-size": ["interpolate", ["linear"], ["zoom"], 5, 0.5, 11, 0.8], "icon-allow-overlap": true }, paint: { "icon-opacity": op(1) } });
  } else {
    const rb = st.radiusBy, base = st.type === "star" ? 11 : (st.radius ?? 4);
    const radius: any = rb ? ["interpolate", ["linear"], ["to-number", ["get", rb.property], 0], rb.property === "frp_mw" ? 0 : 0, rb.min, rb.property === "frp_mw" ? 80 : 8, rb.max] : ["interpolate", ["linear"], ["zoom"], 4, base * 0.6, 12, base * 1.4];
    if (st.cluster) map.addLayer({ id: `gf-${l.id}-cl`, type: "circle", source: src, filter: ["has", "point_count"], layout: { visibility: vis }, paint: { "circle-color": "#00827c", "circle-opacity": 0.85, "circle-stroke-color": AQUA, "circle-stroke-width": 1.2, "circle-radius": ["step", ["get", "point_count"], 10, 10, 14, 50, 19] } });
    map.addLayer({ id: `gf-${l.id}-pt`, type: "circle", source: src, filter: st.cluster ? ["all", ["==", ["geometry-type"], "Point"], ["!", ["has", "point_count"]]] : ["any", ["==", ["geometry-type"], "Point"], ["==", ["geometry-type"], "MultiPoint"]], layout: { visibility: vis }, paint: { "circle-color": colorExpr(st), "circle-radius": radius, "circle-opacity": op(0.9), "circle-stroke-color": st.stroke || "#011d1c", "circle-stroke-width": st.strokeWidth ?? (st.type === "star" ? 2.5 : 0.8) } });
  }
}

export interface RasterOverlay { id: string; tiles: string; opacity: number; attribution: string }
export interface MapApi { fit: (bbox: number[]) => void; setFilterTime: (t: number | null) => void; map: MLMap | null }

export default function MapView({ layers, visible, opacity, bbox, base = "offline", onPick, selected, extraSources, className, overlays, ariaLabel, fitPadding, rasters, onRasterStatus }: {
  layers: LayerSpec[]; visible: Record<string, boolean>; opacity: Record<string, number>; bbox?: number[] | null; base?: BaseMode; onPick?: (p: Picked) => void; selected?: { layerId: string; id: string } | null;
  extraSources?: (map: MLMap) => void; className?: string; overlays?: { radar: boolean }; ariaLabel?: string; fitPadding?: { top: number; bottom: number; left: number; right: number }; rasters?: RasterOverlay[]; onRasterStatus?: (id: string, ok: boolean) => void;
}) {
  const el = useRef<HTMLDivElement>(null); const mapRef = useRef<MLMap | null>(null); const [ready, setReady] = useState(false);
  const pickRef = useRef(onPick); pickRef.current = onPick;
  const layersRef = useRef(layers); layersRef.current = layers;
  const rsRef = useRef(onRasterStatus); rsRef.current = onRasterStatus;

  // create map once
  useEffect(() => {
    if (!el.current) return;
    const map = new maplibregl.Map({ container: el.current, style: OFFLINE_STYLE(), center: [-76.3, 37.0], zoom: 6, attributionControl: false, dragRotate: false, pitchWithRotate: false, fadeDuration: 0 });
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "bottom-right");
    map.addControl(new maplibregl.ScaleControl({ unit: "metric" }), "bottom-left");
    map.addControl(new maplibregl.AttributionControl({ compact: true, customAttribution: "Basemap: Natural Earth &amp; U.S. Census Bureau (public domain)" }), "bottom-right");
    map.on("load", () => {
      map.addImage("gf-arrow-aqua", icon("arrow", AQUA)); map.addImage("gf-arrow-pink", icon("arrow", PINK)); map.addImage("gf-hospital", icon("hospital", "#5fd6c7"));
      map.addSource("gf-hover", { type: "geojson", data: { type: "FeatureCollection", features: [] } }); map.addLayer({ id: "gf-hover-line", type: "line", source: "gf-hover", paint: { "line-color": "#ffffff", "line-width": 2.2, "line-opacity": 0.95 } });
      mapRef.current = map; (window as any).__gfmap = map; setReady(true);
    });
    map.on("click", (e) => {
      const cl = map.queryRenderedFeatures(e.point).find(x => x.layer.id.endsWith("-cl"));
      if (cl) { const src = map.getSource((cl.layer as any).source) as GeoJSONSource; src.getClusterExpansionZoom(Number(cl.properties?.cluster_id)).then(z => map.easeTo({ center: (cl.geometry as any).coordinates, zoom: Math.min(z + 0.5, 12) })).catch(() => {}); return; }
      const ids = layersRef.current.flatMap(l => layerIds(l)).filter(i => map.getLayer(i) && !i.endsWith("-cl"));
      const feats = map.queryRenderedFeatures(e.point, { layers: ids });
      if (!feats.length) return;
      const f = feats.find(x => x.geometry.type === "Point" || x.geometry.type === "MultiPoint") || feats[0];
      const layerId = f.layer.id.replace(/^gf-/, "").replace(/-(fill|line|pt|sym|cl|hl)$/, "");
      pickRef.current?.({ layerId, props: f.properties as any, lngLat: [e.lngLat.lng, e.lngLat.lat], geometryType: f.geometry.type });
    });
    map.on("error", (e: any) => { const sid = e?.sourceId as string | undefined; if (sid?.startsWith("nc-")) rsRef.current?.(sid.slice(3), false); });
    map.on("sourcedata", (e: any) => { if (typeof e.sourceId === "string" && e.sourceId.startsWith("nc-") && e.tile && e.isSourceLoaded) rsRef.current?.(e.sourceId.slice(3), true); });
    const tipPopup = new maplibregl.Popup({ closeButton: false, closeOnClick: false, offset: 12, className: "gf-tip", maxWidth: "300px" });
    const fmtV = (v: any, f: string) => { if (v === null || v === undefined || v === "") return "n/a"; const n = Number(v); if (f === "int") return Number.isFinite(n) ? Math.round(n).toLocaleString() : String(v); if (f === "pct") return Number.isFinite(n) ? `${n}%` : String(v); if (f === "pct01") return Number.isFinite(n) ? `${Math.round(n * 100)}th percentile` : String(v); return String(v); };
    map.on("mousemove", (e) => {
      const ids = layersRef.current.flatMap(l => layerIds(l)).filter(i => map.getLayer(i));
      const hit = ids.length ? map.queryRenderedFeatures(e.point, { layers: ids }) : [];
      map.getCanvas().style.cursor = hit.length ? "pointer" : "";
      const f = hit.find(x => !x.layer.id.endsWith("-cl")); const lid = f && f.layer.id.replace(/^gf-/, "").replace(/-(fill|line|pt|sym|cl|hl)$/, ""); const spec = lid ? layersRef.current.find(l => l.id === lid) : undefined; const tt = spec?.style?.tooltip;
      const hs = map.getSource("gf-hover") as GeoJSONSource | undefined;
      if (!f || !tt) { tipPopup.remove(); hs?.setData({ type: "FeatureCollection", features: [] }); return; }
      const box = document.createElement("div"); const t = document.createElement("div"); t.style.cssText = "font-weight:600;color:#fff;margin-bottom:3px"; t.textContent = String(f.properties?.[tt.title] ?? spec!.title); box.appendChild(t);
      for (const fl of tt.fields || []) { const r = document.createElement("div"); r.style.cssText = "display:flex;justify-content:space-between;gap:12px;font-size:12px"; const a = document.createElement("span"); a.style.color = "#8fa09e"; a.textContent = fl.label; const b = document.createElement("span"); b.textContent = fmtV(f.properties?.[fl.k], fl.fmt || "text"); r.append(a, b); box.appendChild(r); }
      const src = document.createElement("div"); src.style.cssText = "margin-top:3px;font-size:11px;color:#8fa09e"; src.textContent = `${spec!.title} · ${spec!.state}`; box.appendChild(src);
      tipPopup.setLngLat(e.lngLat).setDOMContent(box).addTo(map);
      if (hs) hs.setData(f.geometry.type === "Point" ? { type: "FeatureCollection", features: [] } : { type: "Feature", properties: {}, geometry: f.geometry } as any);
    });
    map.on("mouseout", () => { tipPopup.remove(); (map.getSource("gf-hover") as GeoJSONSource | undefined)?.setData({ type: "FeatureCollection", features: [] }); });
    // cluster count labels as DOM markers (no glyph server is available offline)
    const pool = new Map<string, maplibregl.Marker>();
    const labels = () => {
      const seen = new Set<string>(); const st = map.getStyle(); if (!st) return;        // map may already be torn down (navigation)
      (st.layers || []).filter(l => l.id.endsWith("-cl")).forEach(l => {
        const src = (l as any).source as string; if (!map.getSource(src)) return;
        const feats = map.queryRenderedFeatures({ layers: [l.id] });
        feats.slice(0, 120).forEach(f => { const id = `${src}:${f.properties?.cluster_id}`; if (seen.has(id)) return; seen.add(id);
          if (!pool.has(id)) { const d = document.createElement("div"); d.textContent = String(f.properties?.point_count); d.style.cssText = "color:#011d1c;font:500 11px Inter Variable,system-ui;pointer-events:none;background:#cbfffc;border-radius:9px;padding:0 5px;line-height:16px"; d.setAttribute("aria-hidden", "true");
            pool.set(id, new maplibregl.Marker({ element: d }).setLngLat((f.geometry as any).coordinates).addTo(map)); } });
      });
      pool.forEach((m, id) => { if (!seen.has(id)) { m.remove(); pool.delete(id); } });
    };
    map.on("idle", labels); map.on("moveend", labels);
    const ro = new ResizeObserver(() => map.resize()); ro.observe(el.current);
    return () => { ro.disconnect(); pool.forEach(m => m.remove()); map.remove(); mapRef.current = null; setReady(false); };
  }, []);

  // optional online base raster (inserted beneath data, above background)
  useEffect(() => {
    const map = mapRef.current; if (!map || !ready) return;
    if (map.getLayer("online-base")) map.removeLayer("online-base"); if (map.getSource("online-base")) map.removeSource("online-base");
    const r = rasterBase(base);
    if (r) { map.addSource("online-base", { ...(r.sources.r as any) }); map.addLayer({ id: "online-base", type: "raster", source: "online-base", paint: (r.layers[0] as any).paint }, "land"); }
    map.setPaintProperty("land", "fill-opacity", r ? 0.0 : 1);
  }, [base, ready]);

  // NOAA NCEP radar overlay (online)
  useEffect(() => {
    const map = mapRef.current; if (!map || !ready) return;
    const id = "radar";
    if (map.getLayer(id)) map.removeLayer(id); if (map.getSource(id)) map.removeSource(id);
    if (overlays?.radar) {
      map.addSource(id, { type: "raster", tileSize: 256, tiles: ["https://opengeo.ncep.noaa.gov/geoserver/conus/conus_bref_qcd/ows?service=WMS&version=1.1.1&request=GetMap&layers=conus_bref_qcd&styles=&format=image/png&transparent=true&srs=EPSG:3857&width=256&height=256&bbox={bbox-epsg-3857}"], attribution: "Radar: NOAA/NWS NCEP (public domain)" });
      map.addLayer({ id, type: "raster", source: id, paint: { "raster-opacity": 0.65 } });
    }
  }, [overlays?.radar, ready]);

  // NOAA nowCOAST (and other WMS) raster overlays: inserted beneath data layers, above the basemap
  useEffect(() => {
    const map = mapRef.current; if (!map || !ready) return;
    const want = new Map((rasters || []).map(r => [`nc-${r.id}`, r]));
    (map.getStyle()?.layers || []).forEach(ly => { if (ly.id.startsWith("nc-") && !want.has(ly.id)) { map.removeLayer(ly.id); } });
    Object.keys(map.getStyle()?.sources || {}).forEach(sid => { if (sid.startsWith("nc-") && !want.has(sid)) map.removeSource(sid); });
    const before = (map.getStyle()?.layers || []).find(l => (l.id.startsWith("gf-") && !l.id.startsWith("gf-hover")) || l.id.startsWith("av-"))?.id;
    want.forEach((r, id) => {
      const src = map.getSource(id) as any;
      if (src && src._gfTiles !== r.tiles) { map.removeLayer(id); map.removeSource(id); }
      if (!map.getSource(id)) { map.addSource(id, { type: "raster", tiles: [r.tiles], tileSize: 256, attribution: r.attribution, maxzoom: 12 }); (map.getSource(id) as any)._gfTiles = r.tiles; }
      if (!map.getLayer(id)) map.addLayer({ id, type: "raster", source: id, paint: { "raster-opacity": r.opacity, "raster-fade-duration": 0 } }, before);
      else map.setPaintProperty(id, "raster-opacity", r.opacity);
    });
  }, [JSON.stringify(rasters), ready, layers]);  // eslint-disable-line react-hooks/exhaustive-deps

  // data layers
  useEffect(() => {
    const map = mapRef.current; if (!map || !ready) return;
    const want = new Set(layers.map(l => l.id)); if (!map.getStyle()) return;
    (map.getStyle().layers || []).forEach(ly => { if (ly.id.startsWith("gf-") && !ly.id.startsWith("gf-hover")) { const id = ly.id.replace(/^gf-/, "").replace(/-(fill|line|pt|sym|cl|hl)$/, ""); if (!want.has(id)) map.removeLayer(ly.id); } });
    Object.keys(map.getStyle().sources || {}).forEach(s => { if (s.startsWith("gf-") && s !== "gf-hover" && !want.has(s.slice(3))) map.removeSource(s); });
    layers.forEach(l => addBundleLayer(map, l, visible[l.id] ?? l.default_visible, opacity[l.id] ?? 1));
    extraSources?.(map); try { map.moveLayer("gf-hover-line"); } catch {}
    const nudge = () => { try { map.triggerRepaint(); } catch {} };      // some embedded/occluded browsers skip the first frame
    requestAnimationFrame(nudge); setTimeout(nudge, 500); setTimeout(nudge, 1500);
  }, [layers, ready]);  // eslint-disable-line react-hooks/exhaustive-deps

  // visibility + opacity without rebuilding
  useEffect(() => {
    const map = mapRef.current; if (!map || !ready) return;
    layers.forEach(l => layerIds(l).forEach(i => {
      if (!map.getLayer(i)) return;
      map.setLayoutProperty(i, "visibility", (visible[l.id] ?? l.default_visible) ? "visible" : "none");
      const o = opacity[l.id] ?? 1, t = (map.getLayer(i) as any).type;
      const k = t === "fill" ? "fill-opacity" : t === "line" ? "line-opacity" : t === "circle" ? "circle-opacity" : t === "symbol" ? "icon-opacity" : null;
      if (k && l.style.type !== "aircraft") map.setPaintProperty(i, k, Math.min(1, (t === "fill" ? (l.style.fillOpacity ?? 0.3) : t === "line" ? (l.style.colorBy?.stops ? 0.25 : 0.9) : 0.9) * o));
    }));
  }, [visible, opacity, layers, ready]);

  // selection highlight ring
  useEffect(() => {
    const map = mapRef.current; if (!map || !ready) return;
    ["sel-ring", "sel-fill"].forEach(i => map.getLayer(i) && map.removeLayer(i)); if (map.getSource("sel")) map.removeSource("sel");
    if (!selected) return;
    const l = layers.find(x => x.id === selected.layerId); const f = l?.geojson.features.find(x => String(x.properties?._id) === selected.id);
    if (!f) return;
    map.addSource("sel", { type: "geojson", data: f as any });
    if (f.geometry.type === "Point") map.addLayer({ id: "sel-ring", type: "circle", source: "sel", paint: { "circle-radius": 14, "circle-color": "rgba(0,0,0,0)", "circle-stroke-color": "#ffffff", "circle-stroke-width": 2.5 } });
    else { map.addLayer({ id: "sel-fill", type: "fill", source: "sel", paint: { "fill-color": "#ffffff", "fill-opacity": 0.12 } }); map.addLayer({ id: "sel-ring", type: "line", source: "sel", paint: { "line-color": "#ffffff", "line-width": 2.5 } }); }
  }, [selected, layers, ready]);

  // fit
  useEffect(() => {
    const map = mapRef.current; if (!map || !ready || !bbox) return;
    map.fitBounds([[bbox[0], bbox[1]], [bbox[2], bbox[3]]], { padding: fitPadding || { top: 50, bottom: 50, left: 300, right: 40 }, duration: 600, maxZoom: 11 });
  }, [bbox?.join(","), ready]);  // eslint-disable-line react-hooks/exhaustive-deps

  return <div className={className || "mapbox"} ref={el} role="application" aria-label={ariaLabel || "Interactive map"} />;
}

export function flyTo(lng: number, lat: number, zoom = 9) { const m: MLMap | undefined = (window as any).__gfmap; m?.flyTo({ center: [lng, lat], zoom, duration: 600 }); }
