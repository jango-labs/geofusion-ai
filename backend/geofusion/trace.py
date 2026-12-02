"""AI Execution Trace: assembled ONLY from recorded execution data (planner result, validated parameters, executor tool calls, source records,
timings, narrative status). It never contains model reasoning; the only model text shown is the short routing rationale the planner returned."""
from __future__ import annotations
from typing import Any
from .workflows.templates import TEMPLATES
from .workflows.core import ResultBundle


def _defaults(key: str) -> dict[str, Any]:
    return {p["key"]: p["default"] for p in TEMPLATES[key]["params"]} if key in TEMPLATES else {}


def build_trace(b: ResultBundle, *, origin: str, prompt: str | None = None, intent: dict | None = None, template_id: str | None = None) -> dict[str, Any]:
    key = b.template_key; t = TEMPLATES.get(key or "", {}); defaults = _defaults(key or "")
    changed = {k: v for k, v in b.params.items() if k in defaults and v != defaults[k]}
    if origin == "ask" and intent:
        prop = intent.get("model_proposal")
        routing = {"decided_by": intent.get("decided_by"), "model": (prop or {}).get("model"), "route": intent.get("via"), "planner_latency_ms": intent.get("latency_ms"),
                   "model_selected_workflow": (prop or {}).get("template"), "keyword_router_workflow": intent.get("keyword_route"), "model_rationale": (prop or {}).get("rationale") or intent.get("rationale"),
                   "model_proposed_parameters": (prop or {}).get("params") if prop else None, "notes": intent.get("warnings", []),
                   "explanation": "The question was routed to one of eight approved workflows. Parameters below were proposed by the router and then validated against the workflow's schema; unknown or out-of-range values are dropped."}
    elif origin == "saved_query":
        routing = {"decided_by": "saved_definition", "explanation": "A saved query definition (workflow + parameters stored by you) was re-run. The local model was not used to choose anything."}
    elif origin == "custom_plan":
        routing = {"decided_by": "user_authored_plan", "explanation": "A tool plan authored via the plan API; every step was validated against the tool allow-list. The local model was not involved."}
    elif origin == "flight_analysis":
        routing = {"decided_by": "user_initiated_analysis", "explanation": "You pressed Analyze Flight on a selected aircraft. The workflow (retained observations × NWS alerts, time-matched) is a fixed deterministic plan; the local model did not choose the data, tools or parameters. It is used afterwards only to write the narrative."}
    else:
        routing = {"decided_by": "fixed_workflow", "explanation": "A predefined demonstration was started from a card. Its workflow, datasets and default parameters are fixed configuration; the local model did not choose them."}
    param_origin = {"model_proposed_then_validated": list((intent or {}).get("params", {}).keys()) if origin == "ask" else [], "user_modified": list(changed) if origin != "ask" else [], "defaults": [k for k in b.params if k not in changed and not (origin == "ask" and k in (intent or {}).get("params", {}))]}
    layers = [{"id": l.id, "title": l.title, "features": l.count, "state": l.state} for l in b.layers]
    trace = {
        "origin": origin, "request": {"text": prompt, "template_id": template_id},
        "routing": routing,
        "workflow": {"key": key, "title": b.title, "kind": "predefined analysis template" if key in TEMPLATES else ("Analyze Flight (fixed deterministic plan)" if origin == "flight_analysis" else "custom plan"), "fixed_steps": [s_["tool"] for s_ in t.get("plan", [])] if t else [c["tool"] for c in b.tool_calls],
                     "parameter_schema": [{"key": p["key"], "type": p["type"], "default": p["default"]} for p in t.get("params", [])]},
        "parameters": {"final_validated": b.params, "origin": param_origin},
        "geography_time": {"bbox": b.viewport.get("bbox"), "time_range": b.time_range or None, "mode": b.mode, "data_state": b.data_state,
                           "geography_label": t.get("geography"), "evaluation_note": "Alert validity is evaluated at the snapshot's retrieval time" if key == "aviation_weather" else None},
        "sources": [{"id": s.source_id, "state": s.state, "retrieved_at": s.retrieved_at, "as_of": s.as_of, "records": s.records, "pack": s.pack} for s in b.sources],
        "tools": [{"tool": c["tool"], "summary": c["summary"], "ms": c["ms"], "args": c.get("args")} for c in b.tool_calls],
        "execution": {"status": "degraded" if b.degraded else "ok", "started_at": b.started_at, "finished_at": b.finished_at, "duration_ms": b.duration_ms, "warnings": len(b.warnings), "degraded": (b.degraded or {}).get("message")},
        "results": {"layers": layers, "metrics": len(b.metrics), "tables": [{"title": x.title, "rows": len(x.rows)} for x in b.tables], "charts": len(b.charts), "evidence": len(b.evidence), "calculations": len(b.calculations)},
        "attribution": [{"source": s.source_id, "licence": s.license, "attribution": s.attribution} for s in b.sources],
        "analysis": b.media.get("flight_analysis") if isinstance(b.media, dict) else None,
        "narrative": {"status": "not_requested_yet"},
        "note": "Recorded execution events only. No model chain-of-thought is stored or shown.",
    }
    return trace


def narrative_status(n: dict | None) -> dict[str, Any]:
    if not n: return {"status": "not_requested_yet"}
    if n.get("available"): return {"status": "generated", "model": n.get("model"), "latency_ms": n.get("latency_ms"), "attempts": n.get("attempts"), "checks_passed": n.get("checks"), "validated": n.get("validated")}
    if n.get("rejected_reason"): return {"status": "withheld_failed_checks", "reason": n.get("rejected_reason")}
    return {"status": "unavailable", "reason": n.get("reason")}
