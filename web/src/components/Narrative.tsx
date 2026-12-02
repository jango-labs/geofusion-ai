"use client";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { Banner } from "./ui";

export default function Narrative({ executionId, existing, onStatus }: { executionId: string; existing?: any; onStatus?: (n: any, busy: boolean) => void }) {
  const [n, setN] = useState<any>(existing || null); const [busy, setBusy] = useState(false);
  useEffect(() => { setN(existing || null); }, [executionId, existing]);
  useEffect(() => { onStatus?.(n, busy); }, [n, busy]);  // eslint-disable-line
  async function go() { setBusy(true); try { setN(await api.narrative(executionId)); } catch (e: any) { setN({ available: false, reason: e.message }); } finally { setBusy(false); } }
  useEffect(() => { if (!existing) go(); /* eslint-disable-next-line */ }, [executionId]);
  return <section aria-label="AI explanation" data-testid="narrative">
    <div className="t-label" style={{ marginBottom: 6 }}>AI explanation · local model, separate from the computed results</div>
    {busy && <><div className="aibar" /><div className="t-meta" style={{ marginTop: 6 }}>Local model is writing a sourced summary…</div></>}
    {!busy && n?.available && <div className="ai-block"><div className="tag"><span>{n.model}</span><span>· {n.latency_ms ? (n.latency_ms / 1000).toFixed(1) + " s" : ""}</span><span>· checks: numbers traceable, citations valid</span></div>
      <p style={{ margin: 0 }}>{n.text}</p><div className="t-meta" style={{ marginTop: 6 }}>{n.label}</div></div>}
    {!busy && n && !n.available && <Banner kind="info">{n.reason || "No AI narrative."} <button className="btn sm" onClick={go} style={{ marginLeft: 8 }}>Retry</button></Banner>}
    {!busy && !n && <button className="btn sm" onClick={go}>Generate AI explanation</button>}
  </section>;
}
