"use client";
import { useEffect, useMemo, useState } from "react";
import { CloudSun } from "lucide-react";
import type { RasterOverlay } from "./MapView";
import { StateBadge } from "./ui";
import { ageText } from "@/lib/api";

interface NcLayer { id: string; title: string; group: string; note: string; time_enabled: boolean; available: boolean; latest_frame: string | null; frames: string[]; age_min: number | null; stale: boolean; problem: string | null; tile_template: string; tile_template_untimed: string }
interface NcStatus { state: string; retrieved_at: string; stale_cache_age_min: number | null; error: string | null; layers: NcLayer[]; supported_note: string; source: { license: string; docs: string } }

/** Hook + panel for NOAA nowCOAST overlays. Layers are display-only; frame times come from the service's own GetCapabilities. */
export function useNowcoast(allowed: string[]) {
  const [status, setStatus] = useState<NcStatus | null>(null); const [on, setOn] = useState<Record<string, boolean>>({}); const [opacity, setOpacity] = useState<Record<string, number>>({});
  const [frameIdx, setFrameIdx] = useState<Record<string, number>>({}); const [tileOk, setTileOk] = useState<Record<string, boolean | undefined>>({}); const [loadErr, setLoadErr] = useState<string | null>(null);
  useEffect(() => { let dead = false; fetch("/api/nowcoast/layers").then(r => r.json()).then(d => { if (!dead) setStatus(d); }).catch(e => !dead && setLoadErr(String(e))); return () => { dead = true; }; }, []);
  const layers = useMemo(() => (status?.layers || []).filter(l => allowed.includes(l.id)), [status, allowed.join(",")]);  // eslint-disable-line
  const rasters: RasterOverlay[] = layers.filter(l => on[l.id] && l.available).map(l => {
    const i = frameIdx[l.id]; const frame = l.time_enabled ? (i === undefined ? l.latest_frame : l.frames[Math.min(i, l.frames.length - 1)]) : null;
    return { id: l.id, tiles: l.time_enabled && frame ? l.tile_template_untimed + `&time=${frame}` : l.tile_template_untimed, opacity: opacity[l.id] ?? 0.65, attribution: "Weather overlay: NOAA/NOS nowCOAST (public domain)" };
  });
  return { status, layers, on, setOn, opacity, setOpacity, frameIdx, setFrameIdx, rasters, tileOk, loadErr, onRasterStatus: (id: string, ok: boolean) => setTileOk(t => (t[id] === ok ? t : { ...t, [id]: ok })) };
}

export default function NowcoastPanel({ nc, contextNote, referenceTime }: { nc: ReturnType<typeof useNowcoast>; contextNote?: string; referenceTime?: string | null }) {
  const { status, layers, on, setOn, opacity, setOpacity, frameIdx, setFrameIdx, tileOk, loadErr } = nc;
  const [open, setOpen] = useState(false);
  return <details open={open} onToggle={e => setOpen((e.target as HTMLDetailsElement).open)} data-testid="nowcoast" style={{ borderTop: "1px solid var(--line)", marginTop: 6 }}>
    <summary><CloudSun size={12} style={{ verticalAlign: -2 }} /> Weather overlays · NOAA nowCOAST <span className="chip" style={{ marginLeft: 4 }}>online</span></summary>
    {!status && !loadErr && <div className="t-meta" style={{ padding: 6 }}>Checking nowCOAST…</div>}
    {loadErr && <div className="t-meta" style={{ padding: 6, color: "var(--danger)" }}>Could not reach the local API for nowCOAST status.</div>}
    {status && <>
      <div className="t-meta" style={{ padding: "2px 6px" }}>
        {status.state === "unavailable" ? <span style={{ color: "var(--danger)" }}>∅ nowCOAST unavailable ({status.error}). Overlays are off; nothing is implied about the weather.</span>
          : status.state === "cached" ? <span style={{ color: "var(--warn)" }}>◔ NOAA unreachable — showing last known layer list from {status.stale_cache_age_min} min ago.</span>
          : <span>◉ Live service · {layers.filter(l => l.available).length}/{layers.length} layers advertised</span>}
      </div>
      {contextNote && <div className="banner info" style={{ margin: "4px 6px", padding: "6px 8px", fontSize: ".74rem" }}><div>{contextNote}</div></div>}
      {layers.map(l => { const i = frameIdx[l.id]; const frame = l.time_enabled ? (i === undefined ? l.latest_frame : l.frames[Math.min(i, l.frames.length - 1)]) : null; const age = frame ? (Date.now() - new Date(frame).getTime()) / 60000 : null;
        const mismatch = referenceTime && frame ? Math.abs(new Date(frame).getTime() - new Date(referenceTime).getTime()) / 3.6e6 : null;
        return <div key={l.id} className="layerrow" data-testid={`nc-${l.id}`}>
          <input type="checkbox" id={`nc-cb-${l.id}`} disabled={!l.available} checked={!!on[l.id] && l.available} onChange={e => setOn(o => ({ ...o, [l.id]: e.target.checked }))} />
          <label htmlFor={`nc-cb-${l.id}`} className="nm">{l.title}</label>
          {l.available ? (tileOk[l.id] === false ? <span className="state unavailable">tiles failed</span> : <StateBadge s={l.stale ? "cached" : "live"} label={l.stale ? "stale" : "live"} />) : <span className="state unavailable">n/a</span>}
          <div className="sub" style={{ gridColumn: "1 / -1" }}>
            {on[l.id] && l.available && <><span className="t-meta">opacity</span><input type="range" min={0.15} max={1} step={0.05} value={opacity[l.id] ?? 0.65} onChange={e => setOpacity(o => ({ ...o, [l.id]: Number(e.target.value) }))} aria-label={`${l.title} opacity`} style={{ width: 90 }} />
              {l.time_enabled && l.frames.length > 1 && <><span className="t-meta">frame</span><input type="range" min={0} max={l.frames.length - 1} step={1} value={i === undefined ? l.frames.length - 1 : i} onChange={e => setFrameIdx(f => ({ ...f, [l.id]: Number(e.target.value) }))} aria-label={`${l.title} frame`} style={{ width: 110 }} title="Step back through recent frames" /></>}</>}
            <span className="t-meta">{!l.available ? l.problem : l.time_enabled ? (frame ? `frame ${frame.slice(0, 16).replace("T", " ")}Z · ${ageText(frame)}${age !== null && age > 60 ? "" : ""}` : "frame time unknown") : "no frame time advertised (current polygons)"}</span>
          </div>
          {on[l.id] && l.available && l.stale && <div className="t-meta" style={{ gridColumn: "1 / -1", color: "var(--warn)" }}>△ Latest frame is {Math.round(l.age_min || 0)} min old — older than expected for this product.</div>}
          {on[l.id] && mismatch !== null && mismatch > 0.5 && <div className="t-meta" style={{ gridColumn: "1 / -1", color: "var(--warn)" }}>△ Overlay frame is {mismatch.toFixed(1)} h away from this scenario's data time — context only, not the same moment.</div>}
          {on[l.id] && l.available && <div className="t-meta" style={{ gridColumn: "1 / -1" }}>{l.note}</div>}
        </div>; })}
      <div className="t-meta" style={{ padding: "2px 6px 6px" }}>Attribution: NOAA/NOS nowCOAST — public domain. Display only; never used in any calculation. {status.supported_note}</div>
    </>}
  </details>;
}
