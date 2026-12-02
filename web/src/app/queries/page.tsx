"use client";
import { Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Copy, Pencil, Play, Trash2, Lock, Plus } from "lucide-react";
import { api, Card } from "@/lib/api";
import { Banner, CapChips, Toast } from "@/components/ui";

function Inner() {
  const router = useRouter(); const sp = useSearchParams(); const [rows, setRows] = useState<any[]>([]); const [q, setQ] = useState(""); const [cards, setCards] = useState<Card[]>([]); const [edit, setEdit] = useState<any | null>(null); const [toast, setToast] = useState<{ m: string; e?: boolean } | null>(null);
  const load = () => api.queries(q).then(setRows);
  useEffect(() => { load(); }, [q]);  // eslint-disable-line
  useEffect(() => { api.cards().then(setCards); }, []);
  useEffect(() => { const r = sp.get("run"); if (r) runQuery(r); }, []);  // eslint-disable-line
  async function runQuery(id: string) { const qy = rows.find(x => x.id === id) || (await api.queries()).find(x => x.id === id); if (!qy) return; router.push(`/queries/run/${id}`); }
  const base = (r: any) => cards.find(c => c.key === (r.plan?.base || r.featured_key));
  async function save() {
    try { const body = { title: edit.title, description: edit.description, category: edit.category || "custom", prompt: edit.prompt, plan: { base: edit.base, params: edit.params } };
      if (edit.id) await api.updateQuery(edit.id, body); else await api.createQuery(body); setEdit(null); load(); setToast({ m: "Saved." }); } catch (e: any) { setToast({ m: e.message, e: true }); }
  }
  return <div className="page"><div><div className="t-label">Library</div><h1>Saved Queries</h1><p style={{ color: "var(--mist)", maxWidth: 760, margin: "6px 0 0" }}>Reusable query definitions (prompt, scenario, parameters, approved tool plan). Each run is stored separately with its own provenance. The eight featured queries are protected — duplicate one to edit it.</p></div>
    <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}><input placeholder="Search queries" value={q} onChange={e => setQ(e.target.value)} aria-label="Search queries" style={{ minWidth: 260 }} data-testid="q-search" /><div className="spacer" />
      <button className="btn primary" onClick={() => setEdit({ title: "", description: "", prompt: "", base: "wildfire_exposure", params: {} })} data-testid="q-new"><Plus size={14} />New query</button></div>
    {edit && <div className="card" data-testid="q-editor" style={{ display: "grid", gap: 10 }}><h3>{edit.id ? "Edit query" : "New query"}</h3>
      <label className="field"><span className="t-label">Title</span><input value={edit.title} onChange={e => setEdit({ ...edit, title: e.target.value })} data-testid="q-title" maxLength={140} /></label>
      <label className="field"><span className="t-label">Description</span><input value={edit.description} onChange={e => setEdit({ ...edit, description: e.target.value })} maxLength={1000} /></label>
      <label className="field"><span className="t-label">Prompt</span><input value={edit.prompt} onChange={e => setEdit({ ...edit, prompt: e.target.value })} maxLength={500} /></label>
      <label className="field"><span className="t-label">Scenario (approved base)</span><select value={edit.base} onChange={e => setEdit({ ...edit, base: e.target.value, params: {} })}>{cards.map(c => <option key={c.key} value={c.key}>{c.title}</option>)}</select></label>
      {cards.find(c => c.key === edit.base)?.params.map(p => <label key={p.key} className="field"><span className="t-label">{p.label}</span>
        {p.type === "number" && <input type="number" min={p.min} max={p.max} step={p.step} value={edit.params[p.key] ?? p.default} onChange={e => setEdit({ ...edit, params: { ...edit.params, [p.key]: Number(e.target.value) } })} />}
        {p.type === "select" && <select value={String(edit.params[p.key] ?? p.default)} onChange={e => setEdit({ ...edit, params: { ...edit.params, [p.key]: e.target.value } })}>{p.options!.map(o => <option key={String(o)}>{String(o)}</option>)}</select>}
        {p.type === "bool" && <input type="checkbox" checked={Boolean(edit.params[p.key] ?? p.default)} onChange={e => setEdit({ ...edit, params: { ...edit.params, [p.key]: e.target.checked } })} style={{ width: 20, height: 20 }} />}
        {p.type === "multi" && <span className="t-meta">default {JSON.stringify(p.default)} (edit in the scenario’s Modify Query panel)</span>}</label>)}
      <div style={{ display: "flex", gap: 8 }}><button className="btn primary" onClick={save} disabled={!edit.title.trim()} data-testid="q-save">Save</button><button className="btn" onClick={() => setEdit(null)}>Cancel</button></div></div>}
    <div style={{ display: "grid", gap: 10 }}>{rows.map(r => <article key={r.id} className="card" data-testid="q-row" style={{ display: "grid", gap: 6 }}>
      <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>{r.is_system && <Lock size={14} color="var(--aqua)" aria-label="Protected featured query" />}<h3>{r.title}</h3><span className="chip">{r.category}</span>{r.is_system && <span className="chip cap">featured · protected</span>}<div className="spacer" />
        <button className="btn sm primary" onClick={() => router.push(`/queries/run/${r.id}`)} data-testid="q-run"><Play size={14} />Run</button>
        <button className="btn sm" onClick={async () => { await api.duplicateQuery(r.id); load(); setToast({ m: "Duplicated." }); }} data-testid="q-dup"><Copy size={14} />Duplicate</button>
        {!r.is_system && <><button className="btn sm" onClick={() => setEdit({ id: r.id, title: r.title, description: r.description, prompt: r.prompt, base: r.plan.base, params: r.plan.params, category: r.category })} data-testid="q-edit"><Pencil size={14} />Edit</button>
          <button className="btn sm danger" onClick={async () => { if (confirm(`Delete “${r.title}”?`)) { await api.deleteQuery(r.id); load(); } }} data-testid="q-del"><Trash2 size={14} />Delete</button></>}</div>
      <div style={{ color: "var(--mist)" }}>{r.prompt}</div><CapChips items={r.capabilities} />
      <div className="t-meta">scenario <code>{r.plan?.base}</code> · params <code>{JSON.stringify(r.plan?.params)}</code> · {r.last_run ? `last run ${new Date(r.last_run.finished_at).toLocaleString()} (${r.last_run.status})` : "never run"}</div></article>)}
      {rows.length === 0 && <Banner kind="info">No queries match.</Banner>}</div>
    {toast && <Toast msg={toast.m} error={toast.e} onClose={() => setToast(null)} />}</div>;
}
export default function Page() { return <Suspense fallback={<div className="page">Loading…</div>}><Inner /></Suspense>; }
