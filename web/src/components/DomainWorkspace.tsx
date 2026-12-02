"use client";
import Link from "next/link";
import { ReactNode, useEffect, useState } from "react";
import { Info, PanelRightClose, PanelRightOpen, Play, Radio } from "lucide-react";
import { Card } from "@/lib/api";
import { StateBadge } from "./ui";

export interface StatusItem { label: string; state: string; detail?: string }

/** Map-first chrome shared by every domain page: slim toolbar (title · scenario selector · Run / Live refresh · info · panel toggle), a one-line status bar, then the map workspace.
 *  The right-hand panel (rendered by the child map) collapses via the `collapsed` class so the map can take the full width; MapView's ResizeObserver resizes the canvas. */
export default function DomainWorkspace({ title, cards, status, extraActions, onInfo, children, testid }: { title: string; cards: Card[]; status: StatusItem[]; extraActions?: ReactNode; onInfo?: () => void; children: ReactNode; testid?: string }) {
  const [collapsed, setCollapsed] = useState(false); const [sel, setSel] = useState(0);
  useEffect(() => { try { setCollapsed(localStorage.getItem("gf_dw_collapsed") === "1"); } catch {} }, []);
  const toggle = () => setCollapsed(c => { try { localStorage.setItem("gf_dw_collapsed", c ? "0" : "1"); } catch {} return !c; });
  const c = cards[Math.min(sel, Math.max(0, cards.length - 1))];
  return <div className={`dw${collapsed ? " collapsed" : ""}`} data-testid={testid || "domain-workspace"}>
    <div className="dw-bar" role="toolbar" aria-label={`${title} workspace`}>
      <h1>{title}</h1>
      {cards.length > 1 && <div className="seg" role="group" aria-label="Scenario">{cards.map((k, i) => <button key={k.key} aria-pressed={i === sel} onClick={() => setSel(i)} data-testid={`scn-${k.key}`}>{k.title}</button>)}</div>}
      {c && <>{cards.length === 1 && <span className="t-meta" title={c.question}>{c.title}</span>}<StateBadge s={c.status.state} label={c.status.label} />
        <Link className="btn primary sm" href={`/run/${c.key}`} data-testid={`dcard-${c.key}`}><Play size={13} />Run scenario</Link>{c.live && <Link className="btn sm" href={`/run/${c.key}?mode=live`}><Radio size={13} />Live refresh</Link>}</>}
      {extraActions}
      <div className="spacer" />
      <button className="btn sm" onClick={() => { if (collapsed) toggle(); onInfo?.(); }} aria-label="About this domain" data-testid="dw-info"><Info size={13} />About</button>
      <button className="btn sm" onClick={toggle} title={collapsed ? "Show the analysis panel" : "Hide the analysis panel"} data-testid="dw-collapse">{collapsed ? <PanelRightOpen size={14} /> : <PanelRightClose size={14} />}{collapsed ? "Panel" : "Hide panel"}</button>
    </div>
    <div className="dw-status" role="region" aria-label="Data freshness and sources" aria-live="polite" tabIndex={0} data-testid="dw-status">{status.map((s, i) => <span key={i} className="item"><StateBadge s={s.state} /><b>{s.label}</b>{s.detail && <span style={{ color: "var(--text-3)" }}>{s.detail}</span>}</span>)}{status.length === 0 && <span className="t-meta">Loading data status…</span>}</div>
    <div className="dw-body">{children}</div>
  </div>;
}
