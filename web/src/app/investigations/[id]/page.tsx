"use client";
import { use, useCallback, useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowLeft, FileText, Trash2, Sparkles, Bookmark, Link2 } from "lucide-react";
import MapView, { Picked, flyTo } from "@/components/MapView";
import Graph, { TYPE_COLOR } from "@/components/Graph";
import { Banner, StateBadge, Toast, DataTable } from "@/components/ui";
import { api, LayerSpec } from "@/lib/api";

export default function CasePage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params); const router = useRouter();
  const [c, setC] = useState<any>(null); const [err, setErr] = useState<string | null>(null); const [sel, setSel] = useState<string | null>(null); const [selEdge, setSelEdge] = useState<string | null>(null); const [tab, setTab] = useState("relationships");
  const [notes, setNotes] = useState(""); const [toast, setToast] = useState<{ m: string; e?: boolean } | null>(null); const [busy, setBusy] = useState(false); const [linkFrom, setLinkFrom] = useState(""); const [linkTo, setLinkTo] = useState(""); const [linkRel, setLinkRel] = useState(""); const [linkNote, setLinkNote] = useState("");
  const load = useCallback(() => api.case(id).then(x => { setC(x); setNotes(x.notes || ""); }).catch(e => setErr(e.message)), [id]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { if (!toast) return; const t = setTimeout(() => setToast(null), 5000); return () => clearTimeout(t); }, [toast]);

  const layer: LayerSpec | null = useMemo(() => !c ? null : ({ id: "entities", title: "Case entities", count: c.entities.length, state: "cached", source_id: "case", attribution: "", observed_range: "", note: "", legend: [], default_visible: true, opacity: 1, geometry_type: "mixed",
    style: { type: "circle", colorBy: { property: "type", map: TYPE_COLOR, default: "#8fa09e" }, radius: 7, stroke: "#ffffff" },
    geojson: { type: "FeatureCollection", features: c.entities.filter((e: any) => e.geometry).map((e: any) => ({ type: "Feature", geometry: e.geometry, properties: { _id: e.id, type: e.type, label: e.label } })) } }), [c]);
  const polys: LayerSpec | null = useMemo(() => layer ? { ...layer, id: "entpoly", style: { type: "fill", colorBy: { property: "type", map: TYPE_COLOR, default: "#8fa09e" }, fillOpacity: 0.18, lineWidth: 1.5 }, geojson: { type: "FeatureCollection", features: layer.geojson.features.filter(f => f.geometry.type !== "Point") } } : null, [layer]);
  const pts: LayerSpec | null = useMemo(() => layer ? { ...layer, geojson: { type: "FeatureCollection", features: layer.geojson.features.filter(f => f.geometry.type === "Point") } } : null, [layer]);
  const ent = c?.entities.find((e: any) => e.id === sel);
  const select = (eid: string, pan = true) => { setSel(eid); setSelEdge(null); const e = c?.entities.find((x: any) => x.id === eid); if (pan && e?.geometry) { const g = e.geometry; const coords = g.type === "Point" ? g.coordinates : (() => { const n = JSON.stringify(g.coordinates).match(/-?\d+\.?\d*/g)!.map(Number); let sx = 0, sy = 0, k = 0; for (let i = 0; i + 1 < n.length; i += 2) { sx += n[i]; sy += n[i + 1]; k++; } return [sx / k, sy / k]; })(); flyTo(coords[0], coords[1], g.type === "Point" ? 10 : 8); } };
  const onPick = (p: Picked) => { const eid = p.props._id; if (eid) { setSel(String(eid)); setSelEdge(null); } };
  const act = async (fn: () => Promise<any>, okMsg?: string) => { setBusy(true); try { const r = await fn(); if (r && r.entities) setC(r); okMsg && setToast({ m: okMsg }); return r; } catch (e: any) { setToast({ m: e.message, e: true }); } finally { setBusy(false); } };
  if (err) return <div className="page"><Banner kind="err">{err}</Banner></div>;
  if (!c) return <div className="page" role="status">Loading investigation…</div>;
  const rel = c.relationships.find((r: any) => r.id === selEdge); const nameOf = (eid: string) => c.entities.find((e: any) => e.id === eid)?.label || eid;
  const bookmarked = (eid: string) => c.bookmarks.some((b: any) => b.entity === eid);
  const tl = c.timeline; const t0 = tl.length ? Math.min(...tl.map((t: any) => +new Date(t.start))) : 0; const t1 = tl.length ? Math.max(...tl.map((t: any) => +new Date(t.end || t.start))) : 1; const span = Math.max(t1 - t0, 60000);
  const bbox = c.map_state?.bbox;

  return <div className="page" style={{ maxWidth: 1600 }} data-testid="case-page">
    <div style={{ display: "flex", gap: 10, alignItems: "center", flexWrap: "wrap" }}><button className="btn sm" onClick={() => router.push("/investigations")}><ArrowLeft size={14} />Investigations</button>
      <input value={c.title} onChange={e => setC({ ...c, title: e.target.value })} onBlur={() => act(() => api.updateCase(id, { title: c.title }), "Title saved")} aria-label="Case title" style={{ flex: 1, minWidth: 240, fontSize: "1.2rem", fontWeight: 500 }} />
      <button className="btn sm" onClick={() => act(async () => { const r = await api.caseReport(id); window.open(r.url, "_blank", "noopener"); return null; }, "Report created (Print → Save as PDF)")} data-testid="case-report"><FileText size={14} />Export report</button>
      <button className="btn sm danger" onClick={async () => { if (confirm("Delete this investigation?")) { await api.deleteCase(id); router.push("/investigations"); } }}><Trash2 size={14} />Delete</button></div>
    <div className="t-meta">{c.summary} · {c.entities.length} entities · {c.relationships.length} relationships · created {new Date(c.created_at).toLocaleString()}</div>
    <Banner kind="info">Every edge below is computed by a stated rule from the originating run’s data, or asserted by you (dashed pink). AI hypotheses are kept separate and never become edges.</Banner>
    <div className="graph-wrap">
      <div className="panel" style={{ padding: 0, overflow: "hidden", position: "relative", minHeight: 420 }}>
        <div style={{ position: "absolute", inset: 0 }}>{layer && <MapView layers={[polys!, pts!].filter(Boolean)} visible={{}} opacity={{}} bbox={bbox} onPick={onPick} selected={sel ? { layerId: ent && ent.geometry?.type !== "Point" ? "entpoly" : "entities", id: sel } : null} ariaLabel="Case map" />}</div></div>
      <div><Graph entities={c.entities} rels={c.relationships} selected={sel} selectedEdge={selEdge} onSelect={eid => select(eid)} onEdge={rid => { setSelEdge(rid); setTab("relationships"); }} />
        <div className="legend" style={{ marginTop: 6 }}>{Array.from(new Set(c.entities.map((e: any) => e.type))).map((t: any) => <span key={t}><i style={{ background: TYPE_COLOR[t] || "#8fa09e" }} />{t.replace(/_/g, " ")}</span>)}<span style={{ color: "#5fd6c7" }}>— derived</span><span style={{ color: "#fad1ff" }}>- - analyst</span></div></div>
    </div>
    {ent && <section className="card" data-testid="entity-detail" aria-live="polite"><div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}><h3>{ent.label}</h3><span className="chip">{ent.type.replace(/_/g, " ")}</span><StateBadge s={ent.state || "cached"} />
      <span className="t-meta">source {ent.source_id} · observed {ent.observed_at ? new Date(ent.observed_at).toISOString().slice(0, 19).replace("T", " ") + "Z" : "n/a"}{ent.record_url && <> · <a href={ent.record_url} target="_blank" rel="noopener noreferrer">record ↗</a></>}</span><div className="spacer" />
      <button className="btn sm" onClick={() => act(() => api.updateCase(id, { bookmarks: bookmarked(ent.id) ? c.bookmarks.filter((b: any) => b.entity !== ent.id) : [...c.bookmarks, { entity: ent.id, label: ent.label }] }), "Bookmark updated")}><Bookmark size={14} fill={bookmarked(ent.id) ? "currentColor" : "none"} />{bookmarked(ent.id) ? "Bookmarked" : "Bookmark"}</button>
      <button className="btn sm danger" onClick={() => act(() => api.delEntity(id, ent.id), "Entity removed with its edges")}><Trash2 size={14} />Remove</button></div>
      <dl style={{ display: "grid", gridTemplateColumns: "auto 1fr auto 1fr", gap: "2px 14px", fontSize: ".8rem", margin: "8px 0 0" }}>{Object.entries(ent.props).filter(([k, v]) => !k.startsWith("_") && v !== null && v !== "" && typeof v !== "object").slice(0, 12).map(([k, v]) => <><dt key={k + "a"} className="t-meta">{k.replace(/_/g, " ")}</dt><dd key={k + "b"} style={{ margin: 0 }}>{String(v)}</dd></>)}</dl></section>}
    <div role="tablist" className="tabs" style={{ position: "static", borderRadius: 12 }}>
      {[["relationships", `Relationships (${c.relationships.length})`], ["timeline", "Evidence timeline"], ["evidence", `Evidence (${c.evidence.length})`], ["notes", "Notes & bookmarks"], ["ai", `AI hypotheses (${c.hypotheses.length})`]].map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)} data-testid={`ctab-${k}`}>{l}</button>)}</div>
    {tab === "relationships" && <div style={{ display: "grid", gap: 12 }}>
      {rel && <div className="card" data-testid="edge-detail"><h3>{nameOf(rel.from_id)} —{rel.relation}→ {nameOf(rel.to_id)}</h3><div className="t-meta">basis <b>{rel.basis}</b> · status {rel.status}</div><p style={{ margin: "6px 0", color: "var(--mist)" }}>Method: {rel.method}</p>
        <code style={{ display: "block", whiteSpace: "pre-wrap" }}>params {JSON.stringify(rel.params)}{"\n"}result {JSON.stringify(rel.result)}</code><div className="t-meta" style={{ marginTop: 4 }}>Evidence: {rel.evidence_ids.join(", ")}</div>
        <button className="btn sm danger" style={{ marginTop: 6 }} onClick={() => act(() => api.delEdge(id, rel.id), "Edge removed")}>Remove edge</button></div>}
      <DataTable cols={[{ key: "f", label: "From" }, { key: "rel", label: "Relation" }, { key: "t", label: "To" }, { key: "basis", label: "Basis" }, { key: "res", label: "Result" }]} rows={c.relationships.map((r: any) => ({ _id: r.id, f: nameOf(r.from_id), rel: r.relation, t: nameOf(r.to_id), basis: r.basis, res: Object.entries(r.result).map(([k, v]) => `${k}: ${typeof v === "object" ? "…" : v}`).join(", ").slice(0, 80) }))} onRow={r => { setSelEdge(r._id); const e = c.relationships.find((x: any) => x.id === r._id); setSel(e.from_id); }} selected={selEdge} max={200} />
      <div className="panel"><div className="t-label" style={{ marginBottom: 6 }}>Add an analyst relationship (labelled “analyst”, not computed)</div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}><select value={linkFrom} onChange={e => setLinkFrom(e.target.value)} aria-label="From entity"><option value="">From…</option>{c.entities.map((e: any) => <option key={e.id} value={e.id}>{e.label}</option>)}</select>
          <input placeholder="relation (e.g. may-be-related)" value={linkRel} onChange={e => setLinkRel(e.target.value)} maxLength={40} /><select value={linkTo} onChange={e => setLinkTo(e.target.value)} aria-label="To entity"><option value="">To…</option>{c.entities.map((e: any) => <option key={e.id} value={e.id}>{e.label}</option>)}</select>
          <input placeholder="why (note)" value={linkNote} onChange={e => setLinkNote(e.target.value)} style={{ flex: 1, minWidth: 160 }} maxLength={500} />
          <button className="btn sm" disabled={!linkFrom || !linkTo || linkFrom === linkTo || busy} onClick={() => act(() => api.caseEdge(id, { from_id: linkFrom, to_id: linkTo, relation: linkRel || "related-to", note: linkNote }), "Analyst edge added")}><Link2 size={14} />Add</button></div></div></div>}
    {tab === "timeline" && <div className="card" data-testid="timeline-panel">{tl.length === 0 && <div className="t-meta">No timestamped entities.</div>}
      {tl.map((t: any) => <div key={t.entity_id} className="tl-row" style={{ cursor: "pointer", background: t.entity_id === sel ? "rgba(203,255,252,.08)" : undefined }} onClick={() => select(t.entity_id)}><div title={t.label}>{t.label.slice(0, 22)}<div className="t-meta">{t.type.replace(/_/g, " ")}</div></div>
        <div style={{ position: "relative", height: 16 }}><div className="tl-bar" style={{ position: "absolute", left: `${((+new Date(t.start) - t0) / span) * 100}%`, width: `${Math.max(0.8, (((+new Date(t.end || t.start)) - +new Date(t.start)) / span) * 100)}%`, background: TYPE_COLOR[t.type] || "#00827c" }} /></div></div>)}
      <div className="t-meta" style={{ marginTop: 8 }}>{tl.length ? `${new Date(t0).toISOString().slice(0, 16).replace("T", " ")}Z → ${new Date(t1).toISOString().slice(0, 16).replace("T", " ")}Z. Bars are observation instants or validity windows from source records.` : ""}</div></div>}
    {tab === "evidence" && <DataTable cols={[{ key: "ent", label: "Entity" }, { key: "src", label: "Source" }, { key: "obs", label: "Observed" }, { key: "ret", label: "Retrieved" }, { key: "ex", label: "Excerpt" }]} rows={c.evidence.map((v: any) => ({ _id: v.id, ent: nameOf(v.entity_id), src: v.source_id, obs: v.observed_at?.slice(0, 19), ret: v.retrieved_at?.slice(0, 19), ex: v.excerpt }))} max={200} />}
    {tab === "notes" && <div className="card" style={{ display: "grid", gap: 8 }}><label className="field"><span className="t-label">Analyst notes (yours — not evidence)</span><textarea rows={6} value={notes} onChange={e => setNotes(e.target.value)} data-testid="notes" maxLength={20000} /></label>
      <div style={{ display: "flex", gap: 8 }}><button className="btn primary sm" onClick={() => act(() => api.updateCase(id, { notes }), "Notes saved")} data-testid="save-notes">Save notes</button><input placeholder="tags, comma separated" defaultValue={c.tags.join(", ")} onBlur={e => act(() => api.updateCase(id, { tags: e.target.value.split(",").map(s => s.trim()).filter(Boolean) }))} style={{ flex: 1 }} aria-label="Tags" /></div>
      <div className="t-label">Bookmarks</div>{c.bookmarks.length === 0 ? <div className="t-meta">None — bookmark an entity from its detail card.</div> : c.bookmarks.map((b: any) => <div key={b.entity}><button className="chip" onClick={() => select(b.entity)}>{b.label}</button></div>)}</div>}
    {tab === "ai" && <div className="card" style={{ display: "grid", gap: 8 }}><Banner kind="warn">AI hypotheses are unverified suggestions from a local model that saw only the facts in this case. They are not evidence and cannot create relationships.</Banner>
      <div><button className="btn sm" disabled={busy} onClick={() => act(async () => { const r = await api.hypotheses(id); if (!r.available) setToast({ m: r.reason, e: true }); return r.case; }, "Hypotheses proposed")} data-testid="gen-hyp"><Sparkles size={14} />Propose hypotheses</button></div>
      {c.hypotheses.map((h: any) => <div key={h.id} className="panel" style={{ display: "flex", gap: 8, alignItems: "center" }}><span className="chip">{h.status}</span><span style={{ flex: 1, color: "var(--mist)" }}>{h.text}</span><span className="t-meta">{h.model}</span>
        <button className="btn sm" onClick={() => act(() => api.setHyp(id, h.id, "analyst-noted").then(() => api.case(id)), "Noted")}>Note it</button><button className="btn sm ghost" onClick={() => act(() => api.setHyp(id, h.id, "dismissed").then(() => api.case(id)))}>Dismiss</button></div>)}</div>}
    {toast && <Toast msg={toast.m} error={toast.e} onClose={() => setToast(null)} />}
  </div>;
}
