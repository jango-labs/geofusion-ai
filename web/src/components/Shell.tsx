"use client";
import { AiuLogo } from "./AiuLogo";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { Compass, Map as MapIcon, Plane, Ship, CloudLightning, Users, Vote, Waves, ScanEye, Network, Bookmark, FileText, Activity, Settings, Globe2, Radar } from "lucide-react";
import { api } from "@/lib/api";

const GROUPS = [
  ["Explore", [["/", "Discovery", Compass], ["/map", "Live Map", MapIcon], ["/aviation/live", "Live Aviation", Radar]]],
  ["Domains", [["/aviation", "Aviation", Plane], ["/maritime", "Maritime", Ship], ["/weather", "Weather & Hazards", CloudLightning], ["/population", "Population", Users], ["/electoral", "Electoral Geography", Vote], ["/infrastructure", "Infrastructure", Waves], ["/vision", "Computer Vision", ScanEye]]],
  ["Work", [["/investigations", "Investigations", Network], ["/queries", "Saved Queries", Bookmark], ["/reports", "Reports", FileText]]],
  ["System", [["/sources", "Sources / Health", Activity], ["/settings", "Settings", Settings]]],
] as const;

export default function Shell({ children }: { children: React.ReactNode }) {
  const path = usePathname() || "/"; const [sys, setSys] = useState<any>(null); const [src, setSrc] = useState<any>(null);
  useEffect(() => { api.system().then(setSys).catch(() => setSys({ error: true })); api.sources().then(setSrc).catch(() => {}); }, []);
  const packsOk = src ? new Set(src.pack_files.map((p: any) => p.pack)).size : null;
  const recentOk = src ? src.adapters.filter((a: any) => a.last_ok_at && Date.now() - new Date(a.last_ok_at).getTime() < 86400000).length : 0;
  const active = (h: string) => h === "/" ? path === "/" : h === "/aviation" ? path === "/aviation" : path.startsWith(h);
  return <div className="shell">
    <a href="#main" className="skip">Skip to content</a>
    <aside className="side" aria-label="Primary">
      <Link href="/" className="brand uni-brand" aria-label="GeoFusion AI home"><AiuLogo size={26} /><span>GeoFusion <span style={{ color: "var(--aqua)" }}>AI</span></span></Link>
      <nav className="nav" aria-label="Sections">{GROUPS.map(([g, items]) => <div key={g} role="group" aria-label={g}><div className="nav-group" aria-hidden>{g}</div>{items.map(([h, l, I]) => <Link key={h} href={h} aria-current={active(h) ? "page" : undefined}><I size={15} aria-hidden />{l}</Link>)}</div>)}</nav>
      <div style={{ flex: 1 }} />
      <div className="t-meta" style={{ padding: "8px 10px" }}>Local only · 127.0.0.1<br />No paid services</div>
    </aside>
    <div className="main">
      <header className="topbar" role="banner">
        <span className="chip cap" data-testid="mode-badge" title="Scenarios run on bundled, dated fixtures; 'Refresh live' is optional where a free provider exists"><Globe2 size={12} />Offline fixtures mode</span>
        <span className="chip" data-testid="feed-health" title="Data packs present / live providers verified in the last 24 h"><span className={`state ${packsOk ? "live" : "unavailable"}`} style={{ padding: 0, background: "none" }} aria-hidden />{packsOk ?? "…"} offline packs · {recentOk} live feed{recentOk === 1 ? "" : "s"} in 24 h</span>
        <span className="chip" data-testid="llm-health" title="Local Ollama model for planning and narratives">{sys?.ollama?.up ? `Local AI: ${sys.ollama.model}${sys.ollama.model_present ? "" : " (missing)"}` : sys ? "Local AI: offline (results still work)" : "Local AI: …"}</span>
        <div className="spacer" /><span className="t-meta">Free · local · no cloud AI</span>
      </header>
      <main id="main" tabIndex={-1}>{children}</main>
    </div>
  </div>;
}
