"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { Search, Shuffle, RotateCcw, Play, Sparkles, Bookmark, Radar } from "lucide-react";
import { api, Card } from "@/lib/api";
import { CapChips, Skeleton, StateBadge, Toast, Banner } from "@/components/ui";
import { CARD_ICON } from "@/components/icons";
import Tour from "@/components/Tour";

const EXAMPLES: [string, string][] = [["Aircraft in weather warnings", "Which aircraft are inside weather warnings?"], ["People within 10 km of fires", "How many people live within 10 km of the fires?"], ["Flood exposure: Norfolk vs Virginia Beach", "Compare flood exposure in Norfolk and Virginia Beach"], ["What was near the Napa quake?", "What was near the Napa earthquake?"]];

export default function Discovery() {
  const router = useRouter(); const [cards, setCards] = useState<Card[] | null>(null); const [err, setErr] = useState<string | null>(null); const [q, setQ] = useState(""); const [busy, setBusy] = useState(false);
  const [recent, setRecent] = useState<any[]>([]); const [saved, setSaved] = useState<any[]>([]); const [tour, setTour] = useState(false); const [toast, setToast] = useState<string | null>(null); const input = useRef<HTMLInputElement>(null);
  const load = () => { api.cards().then(setCards).catch(e => setErr(e.message)); api.executions().then(setRecent).catch(() => {}); api.queries().then(r => setSaved(r.filter((x: any) => !x.is_system).slice(0, 5))).catch(() => {}); };
  useEffect(() => { load(); try { if (!localStorage.getItem("gf_tour_done")) setTour(true); } catch {} }, []);
  useEffect(() => { const k = (e: KeyboardEvent) => { if (e.key === "/" && document.activeElement?.tagName !== "INPUT" && document.activeElement?.tagName !== "TEXTAREA") { e.preventDefault(); input.current?.focus(); } }; window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k); }, []);
  const ask = (text: string) => { if (text.trim().length < 3) return; setBusy(true); router.push(`/ask?q=${encodeURIComponent(text.trim())}`); };
  return <div className="page dash">
    {tour && <Tour onClose={() => { setTour(false); try { localStorage.setItem("gf_tour_done", "1"); } catch {} }} />}
    <section aria-labelledby="h">
      <h1 id="h" className="compact-h1">Ask a question of the map.</h1>
      <p style={{ margin: 0, color: "var(--mist)" }} className="hero-sub">Deterministic spatial analysis over dated, sourced data; a local AI plans and explains. Free, local, no cloud AI.</p>
    </section>
    <form className="askbar" role="search" aria-label="Ask GeoFusion" onSubmit={e => { e.preventDefault(); ask(q); }}>
      <Sparkles size={20} color="var(--aqua)" aria-hidden /><label htmlFor="ask" className="visually-hidden">Ask GeoFusion</label>
      <input id="ask" ref={input} data-testid="ask-input" value={q} onChange={e => setQ(e.target.value)} placeholder='Ask GeoFusion — e.g. “How many people live within 10 km of the fires?”  (press / to focus)' maxLength={500} autoComplete="off" />
      <button className="btn primary" type="submit" disabled={busy || q.trim().length < 3} data-testid="ask-go"><Search size={14} />Ask</button>
    </form>
    <div className="example-row" role="group" aria-label="Example questions">{EXAMPLES.map(([short, full]) => <button key={short} className="chip" style={{ cursor: "pointer" }} title={full} onClick={() => { setQ(full); ask(full); }}>{short}</button>)}</div>
    {err && <Banner kind="err">Could not reach the GeoFusion API: {err}. Start it with <code>scripts/start.sh</code>.</Banner>}
    <section aria-label="Featured scenarios"><div className="section-head"><div className="t-label">Eight featured scenarios — each runs a real saved workflow</div><div className="spacer" />
        <Link href="/aviation/live" className="btn sm primary" data-testid="live-aviation-link"><Radar size={14} />Live Aviation</Link>
        <button className="btn sm" data-testid="surprise" onClick={async () => { try { const s = await api.surprise(); router.push(`/run/${s.key}`); } catch (e: any) { setToast(e.message); } }}><Shuffle size={14} />Surprise Me</button>
        <button className="btn sm" data-testid="reset-demo" onClick={async () => { try { const r = await api.reset(); setQ(""); load(); setToast(`Demo reset: ${r.cleared_executions} temporary run(s) cleared; saved queries, cases and reports kept.`); } catch (e: any) { setToast(e.message); } }}><RotateCcw size={14} />Reset Demo</button>
        <button className="btn sm" onClick={() => setTour(true)}>Quick tour</button></div>
      <div className="hero-grid">{!cards && [0, 1, 2, 3, 4, 5, 6, 7].map(i => <div key={i} className="card" style={{ minHeight: 150 }}><Skeleton h={22} w="60%" /><div style={{ height: 12 }} /><Skeleton h={14} /><div style={{ height: 8 }} /><Skeleton h={14} w="80%" /></div>)}
        {cards?.map(c => { const I = CARD_ICON[c.icon]; return <article key={c.key} className="card link demo-card compact" data-testid={`card-${c.key}`} aria-labelledby={`t-${c.key}`}>
          <h3 id={`t-${c.key}`}>{I && <I size={16} color="var(--aqua)" aria-hidden />}<span>{c.title}</span></h3>
          <div className="q clamp2" title={c.question}>{c.question}</div>
          <div className="cap-row" aria-label="AI capabilities demonstrated">{c.ai_capabilities.map(x => <span key={x} className="chip cap sm">{x}</span>)}</div>
          <div className="card-actions"><Link href={`/run/${c.key}`} className="btn primary sm" data-testid={`run-${c.key}`}><Play size={13} />Run Demo</Link><StateBadge s={c.status.state} label={c.status.label} />
            <details className="more"><summary className="t-meta">Details</summary><dl><dt>Where</dt><dd>{c.geography}</dd><dt>Sources</dt><dd>{c.sources.join(" · ")}</dd><dt>Outputs</dt><dd>{c.outputs.join(" · ")}</dd><dt>Data</dt><dd>{c.status.detail}</dd></dl></details></div>
        </article>; })}</div></section>
    <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit,minmax(320px,1fr))", gap: 14 }}>
      <section className="card" aria-label="Recently run queries"><div className="t-label" style={{ marginBottom: 8 }}>Recently run</div>
        {recent.length === 0 && <div className="t-meta">Nothing run yet — pick a scenario above.</div>}
        {recent.map(r => <Link key={r.id} href={`/exec/${r.id}`} style={{ display: "flex", gap: 8, padding: "5px 0", textDecoration: "none", alignItems: "center" }}><StateBadge s={r.data_state || "cached"} /><span style={{ flex: 1, color: "var(--mist)" }}>{r.prompt || r.title}</span><span className="t-meta">{new Date(r.finished_at).toLocaleTimeString()}</span></Link>)}</section>
      <section className="card" aria-label="Saved queries"><div style={{ display: "flex", alignItems: "center", marginBottom: 8 }}><div className="t-label">Saved queries</div><div className="spacer" /><Link href="/queries" className="t-meta">Library →</Link></div>
        {saved.length === 0 && <div className="t-meta">No custom queries yet. Run a scenario, tweak it with Modify Query, then Save As.</div>}
        {saved.map(s => <Link key={s.id} href={`/queries?run=${s.id}`} style={{ display: "flex", gap: 8, padding: "5px 0", textDecoration: "none", alignItems: "center" }}><Bookmark size={14} color="var(--aqua)" /><span style={{ flex: 1, color: "var(--mist)" }}>{s.title}</span></Link>)}</section>
    </div>
    {toast && <Toast msg={toast} onClose={() => setToast(null)} />}
  </div>;
}
