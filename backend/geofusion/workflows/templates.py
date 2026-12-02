"""The eight featured query templates + runner. A template is a stored, editable definition: prompt, geography, time window,
layers, sources, parameter schema and an approved tool plan. Running one executes the plan for real (offline fixture or live refresh)."""
from __future__ import annotations
import asyncio, time
from copy import deepcopy
from datetime import datetime, timezone
from typing import Any
from shapely.geometry import shape
from .. import packs, config
from ..models import utcnow, DataState
from . import datasets as D, presenters as P
from .core import ExecContext, ResultBundle, PlanError, BudgetExceeded, run_step, FeatureSet, Feat, _iso

AV_BBOX = (-81.0, 33.5, -72.5, 41.0)
SEV_ORDER = ["Minor", "Moderate", "Severe", "Extreme"]

def _P(key, label, type, default, **kw): return {"key": key, "label": label, "type": type, "default": default, **kw}

TEMPLATES: dict[str, dict[str, Any]] = {}

def _reg(t): TEMPLATES[t["key"]] = t; return t

_reg({
  "key": "aviation_weather", "icon": "plane", "title": "Aviation + Weather",
  "question": "Which aircraft are flying inside National Weather Service warning areas? (Cached snapshot — use Refresh live for now.)",
  "geography": "Mid-Atlantic & Southeast coast (VA, NC, MD, DE, SC, PA, NJ)", "sources": ["adsb.lol (ADS-B)", "NOAA/NWS Alerts API"],
  "capabilities": ["streaming ingestion", "spatial reasoning", "time correlation", "statistics", "reporting"],
  "ai_capabilities": ["Live ingestion", "Geospatial intersection", "Temporal filtering", "AI synthesis"],
  "outputs": ["Map with aircraft + alert polygons", "Aircraft-in-alert table", "Counts by alert type", "Sourced briefing"], "live": True,
  "pack": "hamptonroads", "presenter": P.present_aviation_weather,
  "params": [_P("min_alt_ft", "Min altitude (ft)", "number", 0, min=0, max=60000, step=500), _P("max_alt_ft", "Max altitude (ft)", "number", 60000, min=0, max=60000, step=500),
             _P("min_severity", "Minimum alert severity", "select", "Minor", options=SEV_ORDER), _P("max_pos_age_s", "Max position age (s)", "number", 300, min=5, max=3600, step=5)],
  "prompt": "Which aircraft are inside active weather warning polygons?",
  "plan": [{"tool": "load_dataset", "args": {"dataset": "aircraft_snapshot", "as": "ac"}},
           {"tool": "filter", "args": {"input": "ac", "as": "ac_f", "where": [{"field": "alt_baro_ft", "op": "gte", "value": "$min_alt_ft"}, {"field": "alt_baro_ft", "op": "lte", "value": "$max_alt_ft"}, {"field": "position_age_s", "op": "lte", "value": "$max_pos_age_s"}]}},
           {"tool": "load_dataset", "args": {"dataset": "nws_alerts_snapshot", "as": "al"}},
           {"tool": "filter", "args": {"input": "al", "as": "al_f", "where": [{"field": "severity", "op": "in", "value": "$sev_list"}, {"field": "event", "op": "ne", "value": "Test Message"}]}},
           {"tool": "valid_at", "args": {"input": "al_f", "as": "al_valid", "ref": "snapshot"}},
           {"tool": "intersect", "args": {"left": "ac_f", "right": "al_valid", "as": "hits", "annotate": ["event", "severity", "ends", "headline"]}}],
})
_reg({
  "key": "maritime_weather", "icon": "ship", "title": "Maritime + Marine Weather",
  "question": "Which vessels were reporting inside Special Marine Warning areas over the Chesapeake Bay and Virginia coast on 10 Sep 2023?",
  "geography": "Chesapeake Bay / Hampton Roads / Virginia coast", "sources": ["NOAA/BOEM MarineCadastre AIS (historical)", "NOAA NDBC", "NWS marine warnings (IEM archive)"],
  "capabilities": ["streaming ingestion", "time correlation", "spatial reasoning", "data fusion"],
  "ai_capabilities": ["Streaming data (historical replay)", "Multi-source fusion", "Spatial correlation"],
  "outputs": ["Map with warning polygons + AIS positions + traffic density", "Warnings table with vessel counts", "Buoy wind/gust time series", "Replay timeline", "Two-port comparison (Norfolk vs Los Angeles/Long Beach)"], "live": False,
  "pack": "hamptonroads", "presenter": P.present_maritime_weather,
  "params": [_P("slack_min", "Time slack around validity (min)", "number", 0, min=0, max=30, step=5), _P("port", "Port study area", "select", "norfolk", options=["norfolk", "losangeles"])],
  "prompt": "Which vessels were inside Special Marine Warnings near Norfolk?",
  "plan": [{"tool": "load_dataset", "args": {"dataset": "$warn_dataset", "as": "smw"}}, {"tool": "spacetime_join_ais", "args": {"warnings": "smw", "as": "join", "slack_min": "$slack_min", "port": "$port"}}],
})
_reg({
  "key": "wildfire_exposure", "icon": "flame", "title": "Wildfire + Population Exposure",
  "question": "How many people live near the latest satellite fire detections (24 h snapshot), and how vulnerable are they?",
  "geography": "Northern California (region auto-selected from the 24 h FIRMS snapshot)", "sources": ["NASA FIRMS VIIRS", "Census 2020 tracts", "CDC SVI 2022", "CMS hospitals"],
  "capabilities": ["spatial reasoning", "data fusion", "statistics", "reporting"],
  "ai_capabilities": ["Spatial joins", "Exposure estimation", "Uncertainty-aware briefing"], "outputs": ["Map with detections, buffers, SVI tracts", "Exposure estimate with bounds", "Nearest hospitals", "Briefing"], "live": True,
  "pack": "wildfire", "presenter": P.present_wildfire,
  "params": [_P("buffer_km", "Buffer around detections (km)", "number", 5, min=1, max=25, step=1), _P("svi_threshold", "High-vulnerability SVI ≥", "number", 0.75, min=0.5, max=0.95, step=0.05), _P("exclude_low", "Exclude low-confidence detections", "bool", True)],
  "prompt": "How many people are within 5 km of the satellite fire detections?",
  "plan": [{"tool": "load_dataset", "args": {"dataset": "firms_snapshot", "as": "fire0"}},
           {"tool": "filter", "args": {"input": "fire0", "as": "fire", "where": [{"field": "confidence", "op": "in", "value": "$conf_list"}]}},
           {"tool": "load_dataset", "args": {"dataset": "tracts_wf", "as": "tracts"}}, {"tool": "load_dataset", "args": {"dataset": "hospitals_wf", "as": "hosp0"}},
           {"tool": "buffer", "args": {"input": "fire", "as": "buf", "km": "$buffer_km", "union": True}},
           {"tool": "population", "args": {"region": "buf", "tracts": "tracts", "method": "area_weighted", "as": "pop_aw"}}, {"tool": "population", "args": {"region": "buf", "tracts": "tracts", "method": "whole_unit", "as": "pop_wu"}},
           {"tool": "intersect", "args": {"left": "tracts", "right": "buf", "as": "tr_hit", "annotate": []}},
           {"tool": "filter", "args": {"input": "tr_hit", "as": "hi_svi", "where": [{"field": "svi_rpl_themes", "op": "gte", "value": "$svi_threshold"}]}},
           {"tool": "intersect", "args": {"left": "hosp0", "right": "buf", "as": "hosp", "annotate": []}},
           {"tool": "nearest", "args": {"origin": "fire", "targets": "hosp0", "k": 1, "as": "nearest_h"}}],
})
_reg({
  "key": "quake_infrastructure", "icon": "activity", "title": "Earthquake + Infrastructure",
  "question": "Who and what was within the strongest shaking of the 2014 South Napa M6.0 earthquake?",
  "geography": "San Francisco Bay Area north (Napa / Solano / Sonoma)", "sources": ["USGS Earthquake Catalog + ShakeMap", "Census 2020 tracts", "CMS hospitals", "OurAirports"],
  "capabilities": ["spatial reasoning", "statistics", "reporting", "data fusion"],
  "ai_capabilities": ["Proximity analysis", "Buffer analysis", "Evidence-backed reporting"], "outputs": ["Map with shaking contours, tracts, hospitals", "Exposure table by MMI and distance", "Nearest hospitals", "Aftershock chart"], "live": False,
  "pack": "quake", "presenter": P.present_quake,
  "params": [_P("min_mmi", "Minimum modelled MMI", "number", 6, min=4, max=8, step=0.5), _P("ring_km", "Distance rings (km)", "multi", [10, 25, 50], options=[5, 10, 25, 50, 75])],
  "prompt": "What infrastructure and population was near the Napa earthquake?",
  "plan": [{"tool": "load_dataset", "args": {"dataset": "quake_main", "as": "main"}}, {"tool": "load_dataset", "args": {"dataset": "quake_aftershocks", "as": "aft"}}, {"tool": "load_dataset", "args": {"dataset": "shakemap_mmi", "as": "shake"}},
           {"tool": "load_dataset", "args": {"dataset": "tracts_eq", "as": "tracts"}}, {"tool": "load_dataset", "args": {"dataset": "hospitals_eq", "as": "hosp"}}, {"tool": "load_dataset", "args": {"dataset": "airports_eq", "as": "apt"}}],
})
_reg({
  "key": "population_insights", "icon": "users", "title": "Population Insights",
  "question": "How do population, density and vulnerability compare across Hampton Roads localities?",
  "geography": "Hampton Roads and neighbouring Virginia localities", "sources": ["Census 2020 tracts (P.L. 94-171)", "CDC SVI 2022 (ACS 2018–2022)"],
  "capabilities": ["statistics", "spatial reasoning", "reporting"], "ai_capabilities": ["Natural-language queries", "Statistics", "Geographic aggregation"],
  "outputs": ["Tract choropleth", "Locality comparison table", "Density and population charts"], "live": False, "pack": "population", "presenter": P.present_population,
  "params": [_P("localities", "Localities (county FIPS)", "multi", ["51710", "51810", "51740", "51550", "51650", "51700", "51800"], options=list(P.HR_LOCALITIES)), _P("compare", "Compare (two FIPS)", "multi", ["51710", "51810"], options=list(P.HR_LOCALITIES), max_items=2),
             _P("choropleth", "Map colouring", "select", "density", options=["density", "svi", "pct65"])],
  "prompt": "Compare Norfolk and Virginia Beach population density",
  "plan": [{"tool": "load_dataset", "args": {"dataset": "tracts_hr", "as": "tracts"}}],
})
_reg({
  "key": "electoral_geography", "icon": "vote", "title": "Electoral Geography",
  "question": "How do voting districts, congressional districts and counties align in Hampton Roads — and what results are available?",
  "geography": "Hampton Roads, Virginia", "sources": ["Census 2020 VTDs + P.L. 94-171", "Census cartographic boundaries (118th Congress)", "MEDSL county returns (manual import)"],
  "capabilities": ["spatial reasoning", "statistics", "reporting"], "ai_capabilities": ["Boundary alignment", "Temporal comparison (when results loaded)", "Visualization"],
  "outputs": ["VTD / district / county map", "District assignment table", "Alignment checks", "Explicit results-availability state"], "live": False, "pack": "electoral", "presenter": P.present_electoral,
  "params": [], "prompt": "How do voting districts nest within congressional districts in Hampton Roads?",
  "plan": [{"tool": "load_dataset", "args": {"dataset": "vtd_hr", "as": "vtd"}}, {"tool": "load_dataset", "args": {"dataset": "va_cd118", "as": "cd"}}, {"tool": "load_dataset", "args": {"dataset": "va_counties", "as": "counties"}}],
})
_reg({
  "key": "infrastructure_resilience", "icon": "waves", "title": "Infrastructure Resilience",
  "question": "How exposed are Norfolk and Virginia Beach residents and hospitals to FEMA-mapped flood hazard?",
  "geography": "Norfolk – Virginia Beach – Portsmouth", "sources": ["FEMA NFHL", "Census 2020 tracts", "CDC SVI 2022", "CMS hospitals", "OpenFEMA declarations"],
  "capabilities": ["spatial reasoning", "data fusion", "statistics", "reporting"], "ai_capabilities": ["Multi-layer geographic risk screening", "Two-area comparison"],
  "outputs": ["Map with flood zones, SVI tracts, hospitals", "Two-area comparison table", "Declarations chart"], "live": False, "pack": "resilience", "presenter": P.present_resilience,
  "params": [_P("areas", "Compare areas (county FIPS)", "multi", ["51710", "51810"], options=["51710", "51810", "51740", "51550"], max_items=2), _P("svi_threshold", "High-vulnerability SVI ≥", "number", 0.75, min=0.5, max=0.95, step=0.05)],
  "prompt": "Compare flood exposure in Norfolk and Virginia Beach",
  "plan": [{"tool": "load_dataset", "args": {"dataset": "nfhl_core", "as": "sf0"}}, {"tool": "filter", "args": {"input": "sf0", "as": "sfha", "where": [{"field": "sfha", "op": "eq", "value": "T"}]}},
           {"tool": "load_dataset", "args": {"dataset": "tracts_hr", "as": "tracts"}}, {"tool": "load_dataset", "args": {"dataset": "hospitals_hr", "as": "hosp"}}, {"tool": "load_dataset", "args": {"dataset": "airports_hr", "as": "apt"}}],
})
_reg({
  "key": "computer_vision", "icon": "scan", "title": "Computer Vision",
  "question": "What objects can a local detector find in a public-domain aerial or harbour image?",
  "geography": "Sample images (no georeference unless EXIF GPS exists)", "sources": ["YOLOX-s (Apache-2.0, COCO)", "Wikimedia Commons public-domain samples", "Ollama VLM (optional caption)"],
  "capabilities": ["computer vision", "local LLM tool use", "reporting"], "ai_capabilities": ["Local computer vision", "Image understanding", "Reporting"],
  "outputs": ["Annotated image", "Counts by class + JSON", "Separate VLM narrative", "Known-failure notes"], "live": False, "pack": "cv", "presenter": None,
  "params": [_P("image", "Sample image", "select", "0", options=["0", "1", "2", "3", "4", "5"]), _P("conf", "Confidence threshold", "number", 0.35, min=0.1, max=0.9, step=0.05)],
  "prompt": "Detect and count objects in the sample harbour image", "plan": [],
})


def derive_params(t: dict, params: dict[str, Any] | None) -> dict[str, Any]:
    """Validate/coerce user parameters against the template's schema; fill defaults. Raises PlanError on violation."""
    params = dict(params or {}); out = {}
    for spec in t["params"]:
        k, v = spec["key"], params.get(spec["key"], spec["default"])
        try:
            if spec["type"] == "number":
                v = float(v);
                if v != v or not (spec["min"] <= v <= spec["max"]): raise ValueError
                if float(v).is_integer() and isinstance(spec["default"], int): v = int(v)
            elif spec["type"] == "bool": v = bool(v)
            elif spec["type"] == "select":
                if str(v) not in [str(o) for o in spec["options"]]: raise ValueError
                v = str(v)
            elif spec["type"] == "multi":
                v = list(v); opts = [str(o) for o in spec["options"]]
                if not v or any(str(x) not in opts for x in v) or len(v) > spec.get("max_items", 10): raise ValueError
                v = [float(x) if isinstance(spec["default"][0], (int, float)) else str(x) for x in v]
        except (ValueError, TypeError, IndexError):
            raise PlanError(f"parameter '{k}' out of range or invalid")
        out[k] = v
    if "min_severity" in out: out["sev_list"] = SEV_ORDER[SEV_ORDER.index(out["min_severity"]):] + ["Unknown"]
    if "port" in out: out["warn_dataset"] = {"norfolk": "marine_warnings_hist", "losangeles": "marine_warnings_hist_la"}[out["port"]]
    if "exclude_low" in out: out["conf_list"] = (["nominal", "high", "n", "h"] if out["exclude_low"] else ["low", "nominal", "high", "l", "n", "h"])
    return out


def card_status(key: str) -> dict[str, Any]:
    """Card badge: derived from what is really loadable, never asserted."""
    t = TEMPLATES[key]; m = packs.manifest(t["pack"]) if t["pack"] else None
    if t["pack"] and not m: return {"state": "unavailable", "label": "Data pack missing", "detail": f"run build_packs.py {t['pack']}"}
    if key == "computer_vision":
        ok = config.MODELS.joinpath("yolox_s.onnx").exists()
        return {"state": "historical" if ok else "unavailable", "label": "Local model" if ok else "Model missing", "detail": "YOLOX-s on public-domain samples"}
    states = {f["state"] for f in (m or {}).get("files", [])}
    built = (m or {}).get("built_at", "")[:10]
    if key == "aviation_weather": return {"state": "cached", "label": "Cached snapshot", "detail": f"captured {built}; Live refresh available", "live_available": True}
    if key == "wildfire_exposure": return {"state": "cached", "label": "Cached snapshot", "detail": f"FIRMS 24 h captured {built}; Live refresh available", "live_available": True}
    if key == "electoral_geography":
        stt = packs.load_json("electoral", "results_status.json")["county_presidential"]
        return {"state": "historical", "label": "Historical" if stt == "available" else "Historical · no results", "detail": "boundaries & population real; results need manual import" if stt != "available" else "boundaries + results"}
    return {"state": "historical", "label": "Historical demo", "detail": "real archived data, labeled as of its date"}


def _fc_to_fs(name: str, source_id: str, fr, state: str) -> FeatureSet:
    feats = [Feat(o.external_id or f"{name}{i}", shape(o.geometry) if o.geometry else None, dict(o.props), o.observed_at, o.source_id, o.state.value, o.record_url) for i, o in enumerate(fr.observations)]
    return FeatureSet(name, feats, source_id, state, fr.retrieved_at, fr.retrieved_at.isoformat(), fr.source.license, fr.source.attribution, fr.source.url, list(fr.warnings))


async def _live_overrides(key: str, ctx: ExecContext):
    from ..adapters import AviationRouter, NWSAlerts, FIRMSActive
    if key == "aviation_weather":
        # same four ≤250 nm tiles the cached snapshot used, so live and cached cover the same region
        tiles = [(-81.0, 33.5, -76.5, 37.2), (-78.0, 36.0, -72.5, 41.0), (-81.0, 37.0, -76.5, 41.0), (-78.5, 33.5, -72.5, 37.5)]
        ac = None; seen = {}
        for tb in tiles:
            part = await AviationRouter().fetch_bbox(tb)
            if ac is None: ac = part
            if part.error: ac = part; break
            for o in part.observations: seen[o.external_id] = o
        if ac and not ac.error:
            ac.observations = [o for o in seen.values() if AV_BBOX[0] <= o.geometry["coordinates"][0] <= AV_BBOX[2] and AV_BBOX[1] <= o.geometry["coordinates"][1] <= AV_BBOX[3]]; ac.warnings = []
        al = await NWSAlerts().fetch_bbox(AV_BBOX, areas=["VA", "NC", "MD", "DE", "SC", "WV", "PA", "NJ", "AM", "AN"], zone_cap=250)
        if ac.error or al.error:
            ctx.warnings.append(f"Live refresh failed ({ac.error or al.error}); showing the cached snapshot instead. Failure of a feed is not evidence of an empty sky or no alerts.")
            return False
        ctx.overrides["aircraft_snapshot"] = _fc_to_fs("aircraft_snapshot", "adsb_lol", ac, "live"); ctx.overrides["nws_alerts_snapshot"] = _fc_to_fs("nws_alerts_snapshot", "nws_alerts", al, "live")
        ctx.warnings += ac.warnings + al.warnings
        return True
    if key == "wildfire_exposure":
        m = packs.manifest("wildfire")["region_bbox"]; fr = await FIRMSActive().fetch_bbox(tuple(m))
        if fr.error: ctx.warnings.append(f"Live refresh failed ({fr.error}); showing the cached snapshot instead."); return False
        ctx.overrides["firms_snapshot"] = _fc_to_fs("firms_snapshot", "firms_viirs", fr, "live"); return True
    return False


async def run_template(key: str, params: dict[str, Any] | None = None, mode: str = "offline") -> ResultBundle:
    if key not in TEMPLATES: raise PlanError(f"unknown template {key}")
    t = TEMPLATES[key]; t0 = time.monotonic(); started = utcnow()
    if key == "computer_vision":
        from .cv_card import run_cv_card
        try:
            return await run_cv_card(t, params or {}, started)
        except FileNotFoundError as e:
            return ResultBundle(execution_id="ex_" + __import__("uuid").uuid4().hex[:12], template_key=key, title=t["title"], question=t["question"], mode="offline", data_state="unavailable", viewport={"bbox": None, "no_map": True},
                                degraded={"component": "object-detection model", "state": "unavailable", "message": "The local detection model is not installed (run `python scripts/build_packs.py cv`). No detections are shown; nothing is guessed."},
                                limitations=["Model unavailable — no computer-vision output was produced."], started_at=started.isoformat(), finished_at=utcnow().isoformat(), duration_ms=int((time.monotonic() - t0) * 1000))
    p = derive_params(t, params)
    ctx = ExecContext(p, mode)
    live_ok = False
    if mode == "live" and t.get("live"):
        live_ok = await _live_overrides(key, ctx)
    elif mode == "live": ctx.warnings.append("This scenario has no live source; showing archived data (labeled historical).")
    degraded = None
    try:
        for step in deepcopy(t["plan"]): run_step(ctx, step)
        extra = t["presenter"](ctx) or {}
    except (PlanError, BudgetExceeded, FileNotFoundError, KeyError) as e:
        degraded = {"component": "workflow", "state": "unavailable", "message": f"This scenario could not run: {e}. Nothing is shown rather than something misleading."}
        extra = {}
    fin = utcnow()
    states = {s.state for s in ctx.sources.values()}
    data_state = "live" if live_ok else ("cached" if "cached" in states else ("historical" if states else "unavailable"))
    return ResultBundle(
        execution_id=ctx.id, template_key=key, title=t["title"], question=t["question"], mode=("live" if live_ok else "offline"), data_state=data_state,
        viewport={"bbox": extra.get("bbox") or list(AV_BBOX)}, time_range=extra.get("time", {}), layers=ctx.layers, metrics=ctx.metrics, tables=ctx.tables, charts=ctx.charts, evidence=ctx.evidence,
        calculations=ctx.calcs, sources=list(ctx.sources.values()), warnings=ctx.warnings, limitations=ctx.limitations, methodology=ctx.methodology, tool_calls=ctx.tool_calls, params={k: v for k, v in p.items() if k not in ("sev_list", "conf_list", "warn_dataset")},
        degraded=degraded or ctx.degraded, media=extra.get("media", {}), started_at=started.isoformat(), finished_at=fin.isoformat(), duration_ms=int((time.monotonic() - t0) * 1000), investigate=ctx.investigate)


# ------------------------------------------------------------------ generic, user-authored tool plans (advanced API)
async def run_custom_plan(steps: list[dict], show: list[dict] | None = None, title: str = "Custom analysis", mode: str = "offline") -> ResultBundle:
    """Execute a validated plan made only of allow-listed tools. `show` lists variables to present: [{"var": name, "title": str}].
    Feature-set variables become count metrics; list/dict variables become tables. Nothing outside the tool allow-list can run."""
    from .core import TOOLS, Table, Metric
    if not (1 <= len(steps) <= 12): raise PlanError("a plan needs 1-12 steps")
    t0 = time.monotonic(); started = utcnow(); ctx = ExecContext({}, mode)
    for st in steps:
        if not isinstance(st, dict) or set(st) - {"tool", "args"}: raise PlanError("each step must be {tool, args}")
        run_step(ctx, st)
    for sh in (show or [])[:8]:
        name = sh.get("var"); v = ctx.vars.get(name); ttl = str(sh.get("title") or name)[:80]
        if isinstance(v, FeatureSet):
            ctx.metric(f"n_{name}", f"{ttl}", len(v), "features", f"{v.state} data, source {v.source_id}", evidence=[ctx.ev(f"{len(v)} feature(s) in '{name}' ({v.source_id}, {v.state})", v.source_id, kind="dataset", retrieved_at=v.retrieved_at, state=v.state)])
            ctx.tables.append(Table(id=f"t_{name}", title=ttl, columns=[{"key": "id", "label": "ID"}, {"key": "label", "label": "Label"}], rows=[{"id": f.id, "label": str(f.props.get("name") or f.props.get("facility_name") or f.props.get("title") or f.id)[:60], "_id": f.id} for f in v.feats[:200]]))
        elif isinstance(v, dict):
            ctx.tables.append(Table(id=f"t_{name}", title=ttl, columns=[{"key": "k", "label": "Group"}, {"key": "v", "label": "Value"}], rows=[{"k": k, "v": round(x, 3) if isinstance(x, float) else x} for k, x in v.items()]))
        elif isinstance(v, list):
            keys = [k for k in (v[0].keys() if v and isinstance(v[0], dict) else []) if not k.startswith("_")][:8]
            ctx.tables.append(Table(id=f"t_{name}", title=ttl, columns=[{"key": k, "label": k.replace("_", " ")} for k in keys], rows=[{k: r.get(k) for k in keys} for r in v[:200]]))
        elif hasattr(v, "estimate"):
            ctx.metric(f"pop_{name}", ttl, v.estimate, "people", v.caveats[1], bounds=(v.lower, v.upper), calc=ctx.calc("Population aggregate", v.caveats[1], {"method": v.method}, {"tracts": v.units_intersected}, {"estimate": v.estimate}))
        else: raise PlanError(f"variable '{name}' is not available to show")
    ctx.limitations.append("Custom plan: results are exactly what the listed allow-listed tools computed over the named datasets; no narrative interpretation was added.")
    ctx.methodology += [f"{c['tool']}: {c['summary']}" for c in ctx.tool_calls]
    bb = None
    for l in ctx.layers:
        pts = [f["geometry"] for f in l.geojson["features"] if f.get("geometry")]
        if pts:
            from shapely.geometry import shape as _s
            from ..spatial.engine import bbox_of
            bb = bbox_of([_s(g) for g in pts]); break
    fin = utcnow(); states = {s.state for s in ctx.sources.values()}
    bundle = ResultBundle(execution_id=ctx.id, template_key=None, title=title[:120], question="User-authored tool plan", mode="offline", data_state="cached" if "cached" in states else ("historical" if states else "unavailable"),
        viewport={"bbox": list(bb) if bb else list(AV_BBOX)}, layers=ctx.layers, metrics=ctx.metrics, tables=ctx.tables, evidence=ctx.evidence, calculations=ctx.calcs, sources=list(ctx.sources.values()), warnings=ctx.warnings,
        limitations=ctx.limitations, methodology=ctx.methodology, tool_calls=ctx.tool_calls, params={}, started_at=started.isoformat(), finished_at=fin.isoformat(), duration_ms=int((time.monotonic() - t0) * 1000),
        media={"report_requested": ctx.vars["__report__"]} if ctx.vars.get("__report__") else {})
    return bundle
