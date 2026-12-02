"use client";
import { useEffect, useMemo, useRef, useState } from "react";

export const TYPE_COLOR: Record<string, string> = { aircraft: "#cbfffc", vessel: "#fad1ff", weather_alert: "#e8b84a", marine_warning: "#e8b84a", hospital: "#5fd6c7", airport: "#a8ecff", earthquake: "#f2796f", thermal_detection: "#f2796f", tract: "#8fa09e",
  voting_district: "#8fa09e", congressional_district: "#8fa09e", county: "#8fa09e", flood_zone: "#5fa8ff", buoy: "#a8ecff", region: "#8fa09e" };
const EDGE_COLOR: Record<string, string> = { derived: "#5fd6c7", observed: "#cbfffc", inferred: "#e8b84a", analyst: "#fad1ff" };

interface N { id: string; label: string; type: string; x: number; y: number; vx: number; vy: number }

/** Small force-directed graph (no dependency): repulsion + springs, deterministic seed. Nodes/edges are click targets synced with map + panels. */
export default function Graph({ entities, rels, selected, selectedEdge, onSelect, onEdge, w = 560, h = 380 }: { entities: any[]; rels: any[]; selected: string | null; selectedEdge: string | null; onSelect: (id: string) => void; onEdge: (id: string) => void; w?: number; h?: number }) {
  const [pos, setPos] = useState<Record<string, [number, number]>>({});
  const key = entities.map(e => e.id).join("|") + "#" + rels.map(r => r.id).join("|");
  useEffect(() => {
    const ns: N[] = entities.map((e, i) => { const a = (i / Math.max(entities.length, 1)) * Math.PI * 2; return { id: e.id, label: e.label, type: e.type, x: w / 2 + Math.cos(a) * 120 + (i % 3), y: h / 2 + Math.sin(a) * 90, vx: 0, vy: 0 }; });
    const idx = new Map(ns.map((n, i) => [n.id, i]));
    for (let it = 0; it < 220; it++) {
      for (let i = 0; i < ns.length; i++) for (let j = i + 1; j < ns.length; j++) { let dx = ns[i].x - ns[j].x, dy = ns[i].y - ns[j].y; const d2 = Math.max(dx * dx + dy * dy, 36), f = 2600 / d2, d = Math.sqrt(d2); dx /= d; dy /= d; ns[i].vx += dx * f; ns[i].vy += dy * f; ns[j].vx -= dx * f; ns[j].vy -= dy * f; }
      for (const r of rels) { const a = ns[idx.get(r.from_id)!], b = ns[idx.get(r.to_id)!]; if (!a || !b) continue; const dx = b.x - a.x, dy = b.y - a.y, d = Math.sqrt(dx * dx + dy * dy) || 1, f = (d - 95) * 0.03; a.vx += dx / d * f; a.vy += dy / d * f; b.vx -= dx / d * f; b.vy -= dy / d * f; }
      for (const n of ns) { n.vx += (w / 2 - n.x) * 0.004; n.vy += (h / 2 - n.y) * 0.004; n.x += Math.max(-8, Math.min(8, n.vx)); n.y += Math.max(-8, Math.min(8, n.vy)); n.vx *= 0.82; n.vy *= 0.82; n.x = Math.max(28, Math.min(w - 28, n.x)); n.y = Math.max(22, Math.min(h - 22, n.y)); }
    }
    setPos(Object.fromEntries(ns.map(n => [n.id, [n.x, n.y]])));
  }, [key, w, h]);  // eslint-disable-line
  const neigh = useMemo(() => { const s = new Set<string>(); if (selected) rels.forEach(r => { if (r.from_id === selected) s.add(r.to_id); if (r.to_id === selected) s.add(r.from_id); }); return s; }, [selected, rels]);
  return <svg viewBox={`0 0 ${w} ${h}`} role="img" aria-label={`Relationship graph with ${entities.length} entities and ${rels.length} relationships`} style={{ width: "100%", height: "auto", background: "var(--abyss-0)", borderRadius: 12, border: "1px solid var(--line)" }} data-testid="graph">
    {rels.map(r => { const a = pos[r.from_id], b = pos[r.to_id]; if (!a || !b) return null; const on = r.id === selectedEdge || r.from_id === selected || r.to_id === selected;
      return <g key={r.id} onClick={() => onEdge(r.id)} style={{ cursor: "pointer" }} data-testid="edge"><line x1={a[0]} y1={a[1]} x2={b[0]} y2={b[1]} stroke={EDGE_COLOR[r.basis] || "#8fa09e"} strokeOpacity={on ? 1 : 0.4} strokeWidth={r.id === selectedEdge ? 3 : on ? 2 : 1.2} strokeDasharray={r.basis === "analyst" ? "4 3" : undefined} />
        <line x1={a[0]} y1={a[1]} x2={b[0]} y2={b[1]} stroke="transparent" strokeWidth={12} />{on && <text x={(a[0] + b[0]) / 2} y={(a[1] + b[1]) / 2 - 3} fontSize="9" fill="#bbc7c6" textAnchor="middle">{r.relation}</text>}</g>; })}
    {entities.map(e => { const p = pos[e.id]; if (!p) return null; const on = e.id === selected, nb = neigh.has(e.id);
      return <g key={e.id} transform={`translate(${p[0]},${p[1]})`} onClick={() => onSelect(e.id)} style={{ cursor: "pointer" }} tabIndex={0} role="button" aria-label={`${e.type} ${e.label}`} onKeyDown={ev => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); onSelect(e.id); } }} data-testid="node">
        <circle r={on ? 13 : nb ? 11 : 9} fill={TYPE_COLOR[e.type] || "#8fa09e"} fillOpacity={on || nb ? 1 : 0.8} stroke={on ? "#fff" : "#011d1c"} strokeWidth={on ? 3 : 1.5} />
        <text y={24} fontSize="10" fill={on ? "#fff" : "#bbc7c6"} textAnchor="middle">{e.label.length > 18 ? e.label.slice(0, 17) + "…" : e.label}</text></g>; })}
  </svg>;
}
