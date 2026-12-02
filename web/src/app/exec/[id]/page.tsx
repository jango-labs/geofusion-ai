"use client";
import { use, useEffect, useState } from "react";
import { api, Bundle } from "@/lib/api";
import RunScreen from "@/components/RunScreen";
import { Banner } from "@/components/ui";
export default function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params); const [ex, setEx] = useState<any>(null); const [err, setErr] = useState<string | null>(null);
  useEffect(() => { api.execution(id).then(setEx).catch(e => setErr(e.message)); }, [id]);
  if (err) return <div className="page"><Banner kind="err">Execution not found: {err}</Banner></div>;
  if (!ex) return <div className="page" role="status">Loading stored execution…</div>;
  if (!ex.result) return <div className="page"><Banner kind="err">That execution did not produce a result{ex.error ? `: ${ex.error}` : ""}.</Banner></div>;
  const b: Bundle = { ...ex.result, narrative: ex.narrative };
  const fa = !!b.media?.flight_analysis;
  return <RunScreen cardKey={b.template_key || ""} initial={b} backHref={fa ? "/aviation/live" : undefined} backLabel={fa ? "Back to Live Aviation" : undefined} />;
}
