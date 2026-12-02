"use client";
import { use, useEffect, useRef, useState } from "react";
import { api, Bundle, Card } from "@/lib/api";
import ResultWorkspace from "@/components/ResultWorkspace";
import { Banner } from "@/components/ui";
export default function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params); const [b, setB] = useState<Bundle | null>(null); const [card, setCard] = useState<Card>(); const [err, setErr] = useState<string | null>(null); const [running, setRunning] = useState(false); const once = useRef(false);
  useEffect(() => { if (once.current) return; once.current = true; Promise.all([api.queries(), api.cards()]).then(async ([qs, cs]) => { const q = qs.find(x => x.id === id); if (!q) throw new Error("query not found"); setCard(cs.find(c => c.key === q.plan.base)); setB(await api.runQuery(id)); }).catch(e => setErr(e.message)); }, [id]);
  if (err) return <div className="page"><Banner kind="err">{err}</Banner></div>;
  if (!b) return <div className="page" role="status"><h2>Re-running saved query…</h2><div className="aibar" /></div>;
  return <ResultWorkspace bundle={b} card={card} running={running} onBack={() => (window.location.href = "/queries")} backLabel="Back to Saved Queries" onRun={async (p, m) => { setRunning(true); try { setB(await api.runQuery(id, p, m)); } finally { setRunning(false); } }} />;
}
