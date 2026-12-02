"use client";
import Link from "next/link";
import { ReactNode, useEffect, useState } from "react";
import { Radar } from "lucide-react";
import { api, Card } from "@/lib/api";
import { CapChips } from "./ui";
import DomainWorkspace, { StatusItem } from "./DomainWorkspace";
import LiveMap from "./LiveMap";
import StaticDomainMap from "./StaticDomainMap";

/** Map-first domain page: a slim toolbar and status bar, then the map (≈ 70 % of the workspace) with a collapsible side panel.
 *  Domains with packaged geography (population, electoral, infrastructure) render that geography; domains with free live sources (aviation, maritime, weather) render the live viewport-loaded map.
 *  Descriptions, methodology, sources and AI capabilities live in the panel's collapsed "About" section. */
export default function DomainPage({ title, intro, keys, live, bbox, notes, domain }: { title: string; intro: string; keys: string[]; live?: string[]; bbox?: number[]; notes?: string[]; domain?: "population" | "electoral" | "infrastructure" }) {
  const [cards, setCards] = useState<Card[]>([]); const [status, setStatus] = useState<StatusItem[]>([]); const [tick, setTick] = useState(0);
  useEffect(() => { api.cards().then(c => setCards(keys.map(k => c.find(x => x.key === k)).filter(Boolean) as Card[])); }, [keys.join(",")]);  // eslint-disable-line
  const about: ReactNode = <>
    <p style={{ margin: 0, color: "var(--mist)" }}>{intro}</p>
    {notes?.map((n, i) => <div key={i} className="t-meta">• {n}</div>)}
    {cards.map(c => <div key={c.key} className="panel" style={{ padding: 8 }}><div className="t-label">{c.title}</div><div className="t-meta">{c.question}</div><CapChips items={c.ai_capabilities} />
      <div className="t-meta">Sources: {c.sources.join(" · ")} · {c.status.detail}</div><div className="t-meta">Outputs: {c.outputs.join(" · ")}</div></div>)}
  </>;
  return <DomainWorkspace title={title} cards={cards} status={status} onInfo={() => setTick(t => t + 1)} testid={`domain-${(domain || title).toLowerCase().replace(/\W+/g, "-")}`}
    extraActions={title === "Aviation" ? <Link className="btn sm" href="/aviation/live" data-testid="to-live-aviation-page"><Radar size={13} />Live tracking</Link> : undefined}>
    {domain ? <StaticDomainMap domain={domain} about={about} aboutTick={tick} onStatus={setStatus} />
      : live && bbox ? <LiveMap layers={live} bbox={bbox} height="100%" about={about} aboutTick={tick} onStatus={setStatus} /> : null}
  </DomainWorkspace>;
}
