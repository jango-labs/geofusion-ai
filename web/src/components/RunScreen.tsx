"use client";
import { useEffect, useRef, useState } from "react";
import { api, Bundle, Card } from "@/lib/api";
import ResultWorkspace from "./ResultWorkspace";
import { Banner } from "./ui";

const STEPS = ["Validating parameters", "Loading dated datasets", "Running deterministic spatial analysis", "Assembling evidence & provenance"];

export default function RunScreen({ cardKey, mode = "offline", initial, backHref, backLabel }: { cardKey: string; mode?: "offline" | "live"; initial?: Bundle; backHref?: string; backLabel?: string }) {
  const [card, setCard] = useState<Card | undefined>(); const [bundle, setBundle] = useState<Bundle | null>(initial || null); const [err, setErr] = useState<string | null>(null); const [step, setStep] = useState(0); const [running, setRunning] = useState(false);
  const started = useRef(false);
  const run = async (params: any, m: "offline" | "live") => {
    setRunning(true); setErr(null); setStep(0); const tm = setInterval(() => setStep(s => Math.min(s + 1, STEPS.length - 1)), 700);
    try { setBundle(await api.runCard(cardKey, params, m)); } catch (e: any) { setErr(e.message); } finally { clearInterval(tm); setRunning(false); }
  };
  useEffect(() => { api.cards().then(cs => setCard(cs.find(c => c.key === cardKey))).catch(() => {}); if (!started.current && !initial) { started.current = true; run({}, mode); } }, [cardKey]);  // eslint-disable-line
  if (err && !bundle) return <div className="page"><Banner kind="err">This scenario could not run: {err}</Banner><div><a className="btn" href={backHref || "/"}>{backLabel || "Back to Discovery"}</a></div></div>;
  if (!bundle) return <div className="page" data-testid="loading" role="status" aria-live="polite"><h2>{card?.title || "Running scenario"}</h2><div className="aibar" /><ol style={{ margin: 0, paddingLeft: 18 }}>{STEPS.map((s, i) => <li key={s} style={{ color: i <= step ? "var(--mist)" : "var(--text-3)" }}>{s}{i === step ? " …" : i < step ? " ✓" : ""}</li>)}</ol></div>;
  return <>{err && <div style={{ padding: "8px 16px" }}><Banner kind="err">{err}</Banner></div>}<ResultWorkspace bundle={bundle} card={card} onRun={run} running={running} onBack={backHref ? () => (window.location.href = backHref) : undefined} backLabel={backLabel} /></>;
}
