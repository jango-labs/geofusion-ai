"use client";
import { ReactNode } from "react";
import { Crosshair, Cpu, Plane, X } from "lucide-react";
import { Banner } from "./ui";

const NA = "Not available";
const fmtN = (v: any, d = 0) => (typeof v === "number" ? v.toLocaleString(undefined, { maximumFractionDigits: d }) : null);
const Row = ({ k, v, basis }: { k: string; v: ReactNode; basis?: string | null }) => <><dt className="t-meta">{k}</dt><dd style={{ margin: 0, wordBreak: "break-word" }} title={basis || undefined}>{v === null || v === undefined || v === "" ? <span style={{ color: "var(--text-3)" }}>{NA}</span> : v}{basis && <span className="t-meta" style={{ display: "block", fontSize: ".68rem" }}>{basis}</span>}</dd></>;
const Sect = ({ title, children, testid }: { title: string; children: ReactNode; testid?: string }) => <section className="panel" data-testid={testid} style={{ padding: 10 }} aria-label={title}><div className="t-label" style={{ marginBottom: 6 }}>{title}</div><dl style={{ display: "grid", gridTemplateColumns: "auto 1fr", gap: "3px 10px", margin: 0, fontSize: ".8rem" }}>{children}</dl></section>;
const ago = (s: number | null | undefined) => (s === null || s === undefined ? null : s < 90 ? `${Math.round(s)} s ago` : `${Math.round(s / 60)} min ago`);

export interface FlightPanelProps {
  detail: any; live: any; follow: boolean; setFollow: (b: boolean) => void; trailMin: number; setTrailMin: (n: number) => void; retention: number; onClose: () => void;
  onAnalyze: (windowMin: number) => void; analyzing: boolean; analyzeMsg: string | null; windowMin: number; setWindowMin: (n: number) => void; loading: boolean; error: string | null;
}

export default function FlightPanel(p: FlightPanelProps) {
  const d = p.detail, id = d?.identity, ac = d?.aircraft, rt = d?.route, tel = p.live || d?.telemetry, pub = rt?.published, obs = rt?.observed;
  const title = id?.callsign?.value || ac?.registration?.value || (d?.hex || "").toUpperCase();
  const sig = d?.signal;
  return <aside className="panelcol" data-testid="flight-panel" aria-label="Aircraft details">
    <div className="pad">
      <div style={{ display: "flex", alignItems: "center", gap: 8 }}><Plane size={16} color="var(--aqua)" aria-hidden /><h2 className="t-h3" style={{ margin: 0 }} data-testid="flight-title">{title}</h2><div className="spacer" /><button className="btn sm icon-btn ghost" onClick={p.onClose} aria-label="Close aircraft details"><X size={14} /></button></div>
      {p.loading && !d && <div className="aibar" />}
      {p.error && <Banner kind="err">{p.error}</Banner>}
      {sig && sig.state !== "ok" && <Banner kind="warn"><span data-testid="signal-lost">{sig.state === "lost" ? `Signal lost — last observation ${ago(sig.seconds_since_last_observation)}. The last observed position stays on the map; tracking resumes automatically if the aircraft reappears.` : "No observations of this aircraft are held. Nothing is shown rather than a guess."}</span></Banner>}
      <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
        <button className={`btn sm ${p.follow ? "primary" : ""}`} aria-pressed={p.follow} onClick={() => p.setFollow(!p.follow)} data-testid="follow-btn"><Crosshair size={14} />{p.follow ? "Following" : "Follow aircraft"}</button>
        <label className="t-meta" style={{ display: "flex", alignItems: "center", gap: 4 }}>trail
          <span className="seg" role="group" aria-label="Trail duration">{[15, 30, 60].map(m => <button key={m} aria-pressed={p.trailMin === m} onClick={() => p.setTrailMin(m)}>{m} min</button>)}</span></label>
      </div>
      <Sect title="Flight identity" testid="sect-identity">
        <Row k="Callsign" v={id?.callsign?.value} basis={id?.callsign?.basis} />
        <Row k="Flight number" v={id?.flight_number?.iata ? `${id.flight_number.iata} (IATA)` : id?.flight_number?.icao} basis={id?.flight_number?.basis} />
        <Row k="Airline" v={id?.airline?.name ? `${id.airline.name}${id.airline.icao ? ` · ${id.airline.icao}${id.airline.iata ? "/" + id.airline.iata : ""}` : ""}` : null} basis={id?.airline?.basis} />
        <Row k="Registered owner" v={id?.operator?.registered_owner} basis={id?.operator?.basis ? `${id.operator.basis} — can be a lessor or out of date` : null} />
        <Row k="Airline logo" v={null} basis={id?.logo?.reason} />
        <Row k="Registration" v={ac?.registration?.value} basis={ac?.registration?.basis} />
        <Row k="ICAO24" v={ac?.icao24?.toUpperCase()} />
      </Sect>
      <Sect title="Flight route" testid="sect-route">
        <Row k="Observed departure" v={obs?.origin ? `${obs.origin.icao}${obs.origin.iata ? "/" + obs.origin.iata : ""} · ${obs.origin.name}` : null} basis={obs?.origin?.basis} />
        <Row k="Observed arrival" v={obs?.destination ? `${obs.destination.icao}${obs.destination.iata ? "/" + obs.destination.iata : ""} · ${obs.destination.name}` : null} basis={obs?.destination?.basis} />
        {pub?.available ? pub.routes.map((r: any, i: number) => <Row key={i} k="Published route" v={<><span data-testid="published-route">{r.airports.map((a: any) => a.iata || a.icao).join(" → ")}</span> <span className="chip sm" title="Schedule-style data; not confirmation for this flight">unverified</span>
          <span className="t-meta" style={{ display: "block" }}>{r.airports.map((a: any) => `${a.icao}${a.name ? " " + a.name : ""}`).join(" · ")}</span>
          <span className="t-meta" style={{ display: "block" }}>{r.position_consistent_with ? `Position and heading are consistent with the leg ${r.position_consistent_with} (a geometric check, not confirmation).` : "Current position/heading does not match a published leg."}</span></>} />)
          : <Row k="Published route" v={null} basis={pub?.reason} />}
        <Row k="Scheduled / estimated times" v={null} basis="No reliable free source is integrated" />
      </Sect>
      {rt && <div className="t-meta">{rt.verification_note}</div>}
      <Sect title="Aircraft" testid="sect-aircraft">
        <Row k="Manufacturer" v={ac?.manufacturer_model?.manufacturer} basis={ac?.manufacturer_model?.basis} />
        <Row k="Model" v={ac?.manufacturer_model?.model || (ac?.manufacturer_model?.candidates?.length > 1 ? `one of ${ac.manufacturer_model.candidates.length} variants: ${ac.manufacturer_model.candidates.slice(0, 3).map((c: any) => c.model).join("; ")}${ac.manufacturer_model.candidates.length > 3 ? "…" : ""}` : null)} basis={ac?.manufacturer_model?.note} />
        <Row k="Description" v={ac?.description?.value} basis={ac?.description?.basis} />
        <Row k="ICAO type" v={ac?.icao_type?.value} basis={ac?.icao_type?.basis} />
        <Row k="Category" v={[ac?.category?.species, ac?.category?.engines, ac?.category?.adsb_emitter ? `ADS-B ${ac.category.adsb_emitter}${ac.category.adsb_emitter_text ? " — " + ac.category.adsb_emitter_text : ""}` : null].filter(Boolean).join(" · ")} basis={ac?.category?.basis} />
        <Row k="Registration country" v={ac?.registration_country?.value} basis={ac?.registration_country?.note} />
        <Row k="Year built" v={ac?.year_built?.value} basis={ac?.year_built?.basis} />
      </Sect>
      <Sect title="Live telemetry" testid="sect-telemetry">
        <Row k="Position" v={tel ? `${tel.lat.toFixed(4)}, ${tel.lon.toFixed(4)}` : null} />
        <Row k="Altitude" v={tel ? (tel.on_ground ? "On ground" : tel.altitude_ft != null ? `${fmtN(tel.altitude_ft)} ft` : null) : null} basis="barometric, as reported" />
        <Row k="Ground speed" v={tel?.ground_speed_kt != null ? `${fmtN(tel.ground_speed_kt)} kt` : null} />
        <Row k="Heading" v={tel?.heading_deg != null ? `${Math.round(tel.heading_deg)}°` : null} basis={tel?.heading_kind} />
        <Row k="Vertical rate" v={tel?.vertical_rate_fpm != null ? `${tel.vertical_rate_fpm > 0 ? "+" : ""}${fmtN(tel.vertical_rate_fpm)} ft/min` : null} />
        <Row k="Squawk" v={tel?.squawk ? <>{tel.squawk}{tel.emergency ? <span className="chip sm"> {tel.emergency}</span> : null}</> : null} basis={tel?.squawk ? "transponder code as broadcast; no intent is inferred" : null} />
        <Row k="Last observation" v={tel ? `${ago(tel.age_s)} · ${String(tel.observed_at || "").slice(11, 19)}Z` : null} />
        <Row k="Source · freshness" v={tel ? `${({ adsb_lol: "adsb.lol", adsb_fi: "adsb.fi", opensky: "OpenSky" } as Record<string, string>)[tel.source] || tel.source} · ${tel.freshness}${tel.position_flags?.length ? " · " + tel.position_flags.join(", ") : ""}` : null} basis={tel?.position_flags?.includes("mlat") ? "position computed by multilateration, less precise than ADS-B" : null} />
      </Sect>
      <div className="t-meta">{d ? `Trail: ${d.trail.points} retained observation(s) in the last ${p.trailMin} min · retention ${p.retention} min. Reference data looked up ${String(d.looked_up_at).slice(11, 19)}Z.` : ""}</div>
      <div className="panel" style={{ padding: 10, display: "grid", gap: 6 }}>
        <div className="t-label">Analyze Flight</div>
        <div className="t-meta">Runs the deterministic spatial tools on this aircraft's retained observations against current NWS alert polygons, then the local model writes a sourced narrative. An intersection is not proof of hazardous weather.</div>
        <div style={{ display: "flex", gap: 6, alignItems: "center", flexWrap: "wrap" }}>
          <span className="seg" role="group" aria-label="Analysis window">{[15, 30, 60].map(m => <button key={m} aria-pressed={p.windowMin === m} onClick={() => p.setWindowMin(m)}>{m} min</button>)}</span>
          <button className="btn primary sm" onClick={() => p.onAnalyze(p.windowMin)} disabled={p.analyzing || !d} data-testid="analyze-flight"><Cpu size={14} />{p.analyzing ? "Analyzing…" : "Analyze Flight"}</button></div>
        {p.analyzing && <div className="t-meta" role="status">Fetching current NWS alerts and zone geometry — the first analysis in an area can take up to a minute.</div>}
        {p.analyzeMsg && <Banner kind="warn">{p.analyzeMsg}</Banner>}
      </div>
      {d && <details className="panel" style={{ padding: 8 }}><summary className="t-label" style={{ cursor: "pointer" }}>Sources &amp; attribution</summary>
        {[...(id?.sources || []), ...(ac?.sources || []), ...(rt?.sources || [])].filter((s: any, i: number, a: any[]) => a.findIndex(x => x.id === s.id) === i).map((s: any) => <div key={s.id} className="t-meta" style={{ marginTop: 4 }}><a href={s.url} target="_blank" rel="noopener noreferrer">{s.name}</a> · {s.license} · {s.attribution}{s.reference_data_built_at ? ` · local copy built ${s.reference_data_built_at.slice(0, 16).replace("T", " ")}Z` : ""}</div>)}
        <div className="t-meta" style={{ marginTop: 4 }}>Live telemetry: adsb.lol contributors (ODbL 1.0); adsb.fi open data (personal, non-commercial; <a href="https://adsb.fi" target="_blank" rel="noopener noreferrer">adsb.fi</a>) or the OpenSky Network when used as fallback.</div></details>}
    </div>
  </aside>;
}
