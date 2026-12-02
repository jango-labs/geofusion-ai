"use client";
import { Suspense, useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import { api, Bundle, Card } from "@/lib/api";
import ResultWorkspace from "@/components/ResultWorkspace";
import { Banner } from "@/components/ui";
import Link from "next/link";

function Inner() {
  const q = useSearchParams().get("q") || ""; const [res, setRes] = useState<any>(null); const [err, setErr] = useState<string | null>(null); const [cards, setCards] = useState<Card[]>([]); const [bundle, setBundle] = useState<Bundle | null>(null); const [running, setRunning] = useState(false); const done = useRef("");
  useEffect(() => { if (done.current === q) return; done.current = q; setRes(null); setBundle(null); api.cards().then(setCards).catch(() => {}); api.ask(q).then(r => { setRes(r); if (r.result) setBundle(r.result); }).catch(e => setErr(e.message)); }, [q]);
  if (err) return <div className="page"><Banner kind="err">{err}</Banner></div>;
  if (!res) return <div className="page" role="status" aria-live="polite" data-testid="ask-loading"><h2>Planning your question…</h2><div className="aibar" /><div className="t-meta">The local model selects an approved analysis and bounded parameters; if it is unavailable a deterministic keyword router is used. Nothing it writes is executed as code.</div></div>;
  if (!res.result) return <div className="page" data-testid="ask-unsupported"><h2>That question isn’t covered</h2><Banner kind="info">{res.message}</Banner><div className="hero-grid">{res.suggestions.map((s: any) => <Link key={s.key} href={`/run/${s.key}`} className="card link"><b>{s.title}</b><div className="t-meta">{s.question}</div></Link>)}</div></div>;
  const card = cards.find(c => c.key === res.intent.template);
  return <div><div style={{ padding: "10px 16px", display: "flex", flexDirection: "column", gap: 6 }} data-testid="intent">
    <div className="t-label">Your question → approved analysis</div>
    <div><b>“{q}”</b> → <b>{card?.title || res.intent.template}</b> <span className="chip">{res.intent.via}</span> <span className="t-meta">{res.intent.rationale}</span></div>
    {Object.keys(res.intent.params).length > 0 && <div className="t-meta">Parameters chosen: <code>{JSON.stringify(res.intent.params)}</code></div>}
    {res.intent.warnings?.map((w: string, i: number) => <Banner key={i} kind="info">{w}</Banner>)}</div>
    {bundle && <ResultWorkspace bundle={bundle} card={card} running={running} onRun={async (p, m) => { setRunning(true); try { setBundle(await api.runCard(bundle.template_key!, p, m)); } finally { setRunning(false); } }} />}</div>;
}
export default function Page() { return <Suspense fallback={<div className="page">Loading…</div>}><Inner /></Suspense>; }
