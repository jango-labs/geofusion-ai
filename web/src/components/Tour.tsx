"use client";
import { useEffect, useRef, useState } from "react";
const STEPS = [
  ["Ask or click", "Type a question into Ask GeoFusion, or press Run Demo on any card. Each card runs a real saved workflow — not a canned answer."],
  ["Read the badge", "Every layer and result is labelled Live, Cached or Historical with its timestamp. Nothing old is ever shown as live."],
  ["Check the evidence", "Click a metric’s E1/C1 tags to see the source records and the calculation behind the number. The AI explanation is separate and validated against them."],
  ["Investigate", "Select any map feature or table row, then Investigate to open a case with a sourced relationship graph, timeline and report."],
];
export default function Tour({ onClose }: { onClose: () => void }) {
  const [i, setI] = useState(0); const ref = useRef<HTMLButtonElement>(null); const dlg = useRef<HTMLDialogElement>(null); const ignore = useRef(false);
  /* native modal dialog: focus is contained, Esc closes, and focus returns to the opener. The ignore flag keeps StrictMode's cleanup close() from reading as the user closing it. */
  useEffect(() => { const d = dlg.current!; const opener = document.activeElement as HTMLElement | null; if (!d.open) d.showModal(); ref.current?.focus(); return () => { if (d.open) { ignore.current = true; d.close(); } if (opener?.isConnected) opener.focus(); }; }, []);
  return <dialog ref={dlg} className="tour" aria-labelledby="tour-h" data-testid="tour" onClose={() => { if (ignore.current) { ignore.current = false; return; } onClose(); }}><div className="box">
    <div className="t-label">Quick tour · {i + 1} / {STEPS.length} · about 30 seconds</div><h2 id="tour-h">{STEPS[i][0]}</h2><p style={{ margin: 0, color: "var(--mist)" }}>{STEPS[i][1]}</p>
    <div style={{ display: "flex", gap: 8, justifyContent: "flex-end" }}><button className="btn" onClick={onClose}>Skip</button>
      {i < STEPS.length - 1 ? <button ref={ref} className="btn primary" onClick={() => setI(i + 1)}>Next</button> : <button ref={ref} className="btn primary" onClick={onClose}>Start exploring</button>}</div></div></dialog>;
}
