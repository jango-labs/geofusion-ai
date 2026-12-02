"use client";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { Upload } from "lucide-react";
import { api } from "@/lib/api";
import { Banner, CapChips, DataTable, StateBadge } from "@/components/ui";
export default function Page() {
  const [samples, setSamples] = useState<any[]>([]); const [out, setOut] = useState<any>(null); const [err, setErr] = useState<string | null>(null); const [busy, setBusy] = useState(false); const [conf, setConf] = useState(0.35); const [cap, setCap] = useState<any>(null); const file = useRef<HTMLInputElement>(null);
  useEffect(() => { api.cvSamples().then(setSamples).catch(() => {}); }, []);
  async function upload(f: File) { setErr(null); setOut(null); setCap(null); setBusy(true); try { setOut(await api.cvDetect(f, conf)); } catch (e: any) { setErr(e.message); } finally { setBusy(false); } }
  async function sampleRun(i: number) { setErr(null); setCap(null); setBusy(true); try { const r = await fetch(`/api/cvsample/${i}`); const blob = await r.blob(); setOut(await api.cvDetect(new File([blob], `sample-${i}.jpg`, { type: "image/jpeg" }), conf)); } catch (e: any) { setErr(e.message); } finally { setBusy(false); } }
  return <div className="page"><div><div className="t-label">Domain</div><h1>Computer Vision</h1><p style={{ color: "var(--mist)", maxWidth: 820, margin: "6px 0 0" }}>Local object detection (YOLOX-s, ONNX Runtime, Apache-2.0 code, COCO classes) with annotated exports and a separate local vision-language description. Generic COCO models transfer poorly to overhead/satellite imagery; results are detections, not facts. No face detection or recognition; images are never geolocated by guessing.</p></div>
    <div className="card" style={{ display: "grid", gap: 10 }}><h3>Featured scenario</h3><CapChips items={["local computer vision", "image understanding", "reporting"]} /><div><Link className="btn primary" href="/run/computer_vision">Run scenario on sample image</Link></div></div>
    <section className="card" style={{ display: "grid", gap: 10 }} aria-label="Try your own image"><h3>Try an image</h3>
      <label className="field" style={{ maxWidth: 360 }}><span className="t-label">Confidence threshold: {conf.toFixed(2)}</span><input type="range" min={0.1} max={0.9} step={0.05} value={conf} onChange={e => setConf(Number(e.target.value))} /></label>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}><input ref={file} type="file" accept="image/jpeg,image/png" hidden onChange={e => e.target.files?.[0] && upload(e.target.files[0])} data-testid="cv-file" /><button className="btn" onClick={() => file.current?.click()} disabled={busy}><Upload size={14} />Upload JPEG/PNG (≤12 MB)</button>
        {samples.map((s, i) => <button key={i} className="btn" disabled={busy} onClick={() => sampleRun(i)} data-testid={`cv-sample-${i}`}>Sample: {s.role}</button>)}</div>
      {busy && <div className="aibar" />}{err && <Banner kind="err">{err}</Banner>}
      {out && <div style={{ display: "grid", gap: 10 }} data-testid="cv-result"><div style={{ display: "grid", gridTemplateColumns: "minmax(0,2fr) minmax(0,1fr)", gap: 14 }}>
        <img src={out.annotated_url} alt="Annotated detections" style={{ width: "100%", borderRadius: 12 }} />
        <div style={{ display: "grid", gap: 8, alignContent: "start" }}><div className="t-label">Detector output · {out.result.model} · {out.result.inference_ms} ms</div>
          {Object.entries(out.result.counts).map(([k, v]) => <div key={k}><span className="chip cap">{k}</span> × {String(v)}</div>)}{Object.keys(out.result.counts).length === 0 && <Banner kind="warn">No objects above the threshold. For overhead imagery this is expected and is not evidence of absence.</Banner>}
          <div className="t-meta">EXIF GPS: {out.metadata.gps ? `${out.metadata.gps.lat.toFixed(4)}, ${out.metadata.gps.lon.toFixed(4)} (from file)` : "none — image is not geolocated"}</div>
          <a className="btn sm" href={out.json_url} target="_blank" rel="noopener noreferrer">Download JSON</a><a className="btn sm" href={out.annotated_url} download>Download annotated image</a>
          <button className="btn sm" onClick={async () => { setCap(null); setCap(await api.cvCaption(out.annotated_url.split("/").pop())); }} data-testid="cv-caption">Describe with local VLM (separate)</button></div></div>
        {cap && (cap.available ? <div className="ai-block"><div className="tag">{cap.model} · VLM description (not detector output)</div><p style={{ margin: 0 }}>{cap.text}</p><div className="t-meta">{cap.label}</div></div> : <Banner kind="info">{cap.reason}</Banner>)}
        <DataTable cols={[{ key: "class", label: "Class" }, { key: "confidence", label: "Confidence (raw, uncalibrated)" }, { key: "box", label: "Box px" }]} rows={out.result.detections.map((d: any) => ({ class: d.class, confidence: d.confidence, box: d.bbox_xyxy.map(Math.round).join(", ") }))} />
        <ul className="t-meta" style={{ margin: 0, paddingLeft: 18 }}>{out.result.caveats.map((c: string) => <li key={c}>{c}</li>)}</ul></div>}</section></div>;
}
