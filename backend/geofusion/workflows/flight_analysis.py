"""Analyze Flight: evaluate one aircraft's RETAINED OBSERVATIONS against current NWS alert polygons with the same closed-schema deterministic tools used by the featured
workflows. Observed positions, weather products, spatial intersections and interpretation are kept apart: nothing here says an aircraft *experienced* weather."""
from __future__ import annotations
import asyncio, time
from datetime import datetime, timezone
from shapely.geometry import LineString, Point
from .. import aviation_ref as REF, live_aviation as LA
from ..models import utcnow
from .core import ExecContext, ResultBundle, Table, run_step, PlanError, BudgetExceeded
from .datasets import Feat, FeatureSet

SEV_COLOR = {"Extreme": "#f2796f", "Severe": "#e8b84a", "Moderate": "#cbfffc", "Minor": "#5fd6c7", "Unknown": "#8fa09e"}
NWS_BUDGET_S = 60.0          # first analysis in an area may need many NWS zone-geometry lookups (rate-limited, then cached on disk for 30 days)
PLAN = [{"tool": "load_dataset", "args": {"dataset": "flight_track", "as": "trk"}},
        {"tool": "load_dataset", "args": {"dataset": "nws_alerts_live", "as": "al"}},
        {"tool": "filter", "args": {"input": "al", "as": "al_f", "where": [{"field": "event", "op": "ne", "value": "Test Message"}]}},
        {"tool": "intersect_valid", "args": {"left": "trk", "right": "al_f", "as": "hits", "annotate": ["event", "severity", "onset", "ends", "headline"]}}]


def _dt(t: float) -> datetime: return datetime.fromtimestamp(t, tz=timezone.utc)


def _track_fs(hexid: str, pts: list[dict], cs: str | None) -> FeatureSet:
    feats = [Feat(f"{hexid}@{p['t']}", Point(p["lon"], p["lat"]), {"hex": hexid, "callsign": cs, "t": _dt(p["t"]).isoformat(), "alt_ft": p["alt_ft"], "gs_kt": p["gs_kt"], "track_deg": p["trk"], "on_ground": bool(p["gnd"]), "source": p["src"]},
                  _dt(p["t"]), "aircraft_observations", "live", None) for p in pts]
    return FeatureSet("flight_track", feats, "aircraft_observations", "live", utcnow(), f"{_dt(pts[0]['t']).isoformat()} → {_dt(pts[-1]['t']).isoformat()}", "ODbL 1.0 (adsb.lol data); retained locally by GeoFusion", "adsb.lol contributors (observations retained by this app)",
                      "https://api.adsb.lol/docs", ["Observed positions retained by this app; nothing interpolated."])


async def run_flight_analysis(hexid: str, window_min: int = 30, overlays: list[str] | None = None, question: str | None = None) -> ResultBundle:
    t0 = time.monotonic(); started = utcnow(); hexid = hexid.lower()
    if window_min not in (15, 30, 60): raise PlanError("window must be 15, 30 or 60 minutes")
    tr = LA.trail(hexid, window_min); pts = tr["points"]
    rec = LA.HUB.last_known(hexid)
    if not pts and rec:       # first sighting this poll: the single latest observation is still a genuine observation
        pts = [{"t": int(rec["t"]), "lon": rec["lon"], "lat": rec["lat"], "alt_ft": rec["alt"], "gs_kt": rec["gs"], "trk": rec["trk"], "vr_fpm": rec["vr"], "gnd": 1 if rec["gnd"] else 0, "src": rec["src"]}]
    if not pts: raise PlanError("no retained observations for this aircraft in the window — keep it on the map for a poll cycle or two and try again")
    cs = (rec or {}).get("cs"); lons = [p["lon"] for p in pts]; lats = [p["lat"] for p in pts]
    bbox = (max(-180, min(lons) - 0.6), max(-90, min(lats) - 0.6), min(180, max(lons) + 0.6), min(90, max(lats) + 0.6))
    ctx = ExecContext({"hex": hexid, "window_min": window_min, "overlays": overlays or []}, "live")
    ctx.overrides["flight_track"] = _track_fs(hexid, pts, cs)
    from ..adapters import NWSAlerts
    from ..app import nws_areas_for_bbox
    from .templates import _fc_to_fs
    try: wx = await asyncio.wait_for(NWSAlerts().fetch_bbox(bbox, areas=nws_areas_for_bbox(bbox), zone_cap=100), timeout=NWS_BUDGET_S)
    except asyncio.TimeoutError:       # degrade honestly: polygon-bearing alerts only; zone geometry fetched so far is cached, so a re-run is faster
        wx = await NWSAlerts().fetch_bbox(bbox, areas=nws_areas_for_bbox(bbox), resolve_zones=False)
        wx.warnings.append(f"Resolving NWS zone geometry exceeded {int(NWS_BUDGET_S)} s, so alerts that only reference zones (many advisories and watches) were skipped for this analysis. Run it again shortly — zone geometry is cached once fetched.")
    degraded = None
    if wx.error:
        degraded = {"component": "NWS alerts", "state": "unavailable", "message": f"NWS alerts could not be retrieved ({wx.error}). No weather comparison was made; the observed track is still shown."}
        al_fs = FeatureSet("nws_alerts_live", [], "nws_alerts", "unavailable", wx.retrieved_at, "", wx.source.license, wx.source.attribution, wx.source.url, [str(wx.error)])
    else: al_fs = _fc_to_fs("nws_alerts_live", "nws_alerts", wx, wx.state.value)
    ctx.overrides["nws_alerts_live"] = al_fs; ctx.warnings += wx.warnings
    try:
        for s in PLAN: run_step(ctx, s)
    except (PlanError, BudgetExceeded, KeyError) as e: degraded = degraded or {"component": "workflow", "state": "unavailable", "message": f"Analysis could not run: {e}"}
    trk, hits = ctx.vars.get("trk"), ctx.vars.get("hits")
    title = f"Analyze Flight · {cs or hexid.upper()}"
    if trk is None or hits is None:
        return ResultBundle(execution_id=ctx.id, template_key=None, title=title, question=question or f"How do the observed positions of {cs or hexid} relate to NWS weather alerts?", mode="live", data_state="unavailable", viewport={"bbox": list(bbox)},
                            degraded=degraded, tool_calls=ctx.tool_calls, started_at=started.isoformat(), finished_at=utcnow().isoformat(), duration_ms=int((time.monotonic() - t0) * 1000), params=ctx.params)
    spatial_only = ctx.vars.get("hits_spatial_only", 0); al = ctx.vars["al_f"]
    alt = [p["alt_ft"] for p in pts if p["alt_ft"] is not None]
    dist = 0.0              # distance only along continuous segments (no line is assumed across signal gaps)
    for seg in tr["segments"]:
        for a, b in zip(seg, seg[1:]): dist += REF.haversine_km(a[1], a[0], b[1], b[0])
    e_obs = ctx.ev(f"{len(pts)} ADS-B observation(s) of {cs or hexid} retained between {_dt(pts[0]['t']).strftime('%H:%M:%SZ')} and {_dt(pts[-1]['t']).strftime('%H:%M:%SZ')}", "aircraft_observations", kind="dataset",
                   records=[f"{hexid}@{pts[0]['t']}", f"{hexid}@{pts[-1]['t']}"], observed_at=_dt(pts[-1]["t"]), retrieved_at=utcnow(), state="live")
    e_al = ctx.ev(f"{len(al_fs)} NWS alert(s) retrieved for the track's surroundings; {len(al)} after excluding test products", "nws_alerts", kind="dataset", retrieved_at=al_fs.retrieved_at, state=al_fs.state, url="https://api.weather.gov/alerts/active")
    calc = ctx.calc("Observation-in-alert (time-matched)", "Exact point-in-polygon of each retained observation against NWS alert polygons, counting a hit only when the alert's onset/ends window contains that observation's own time. Boundary counts as inside.",
                    {"window_min": window_min, "overlays_selected": overlays or []}, {"observations": len(pts), "alerts": len(al)}, {"observations_in_alert": len(hits), "spatial_overlaps_not_in_force": spatial_only})
    e_hit = ctx.ev(f"{len(hits)} of {len(pts)} observation(s) lie inside an NWS alert polygon that was in force at the observation time", "aircraft_observations", kind="calculation", records=[f.id for f in hits.feats][:25], calc=calc, retrieved_at=utcnow(), state="live")
    ctx.metric("observations", "Observations analysed", len(pts), "", f"window {window_min} min; positions retained by this app", evidence=[e_obs])
    ctx.metric("distance", "Observed track length", round(dist), "km", "sum of continuous observed segments; gaps > 3 min are not bridged", calc=calc)
    ctx.metric("alt_range", "Observed altitude range", f"{min(alt):,.0f}–{max(alt):,.0f}" if alt else "n/a", "ft", "barometric, as reported", evidence=[e_obs])
    ctx.metric("alerts_nearby", "NWS alerts retrieved nearby", len(al), "", "alerts near the track (not all overlap it)", evidence=[e_al])
    ctx.metric("obs_in_alert", "Observations inside a valid alert polygon", len(hits), "", "time-matched; an intersection, not an experience of weather", calc=calc, evidence=[e_hit])
    by_alert: dict[str, dict] = {}
    for f in hits.feats:
        for m in f.props["_matched"]:
            d = by_alert.setdefault(m["id"], {"event": m.get("event"), "severity": m.get("severity"), "onset": (m.get("onset") or "")[:16], "ends": (m.get("ends") or "")[:16], "obs": [], "alts": []})
            d["obs"].append(f.observed_at); d["alts"].append(f.props.get("alt_ft"))
    rows = []
    for aid, d in sorted(by_alert.items(), key=lambda kv: min(kv[1]["obs"])):
        al_ = [x for x in d["alts"] if x is not None]
        rows.append({"alert": d["event"], "severity": d["severity"], "first_inside": min(d["obs"]).strftime("%H:%M:%SZ"), "last_inside": max(d["obs"]).strftime("%H:%M:%SZ"), "n_obs": len(d["obs"]),
                     "alt_ft": f"{min(al_):,.0f}–{max(al_):,.0f}" if al_ else "—", "alert_window": f"{d['onset'].replace('T', ' ')} → {d['ends'].replace('T', ' ')}", "_id": aid})
    ctx.tables.append(Table(id="hits", title="Observations inside alert polygons (time-matched)", columns=[{"key": "alert", "label": "Alert"}, {"key": "severity", "label": "Severity"}, {"key": "first_inside", "label": "First inside"}, {"key": "last_inside", "label": "Last inside"},
                            {"key": "n_obs", "label": "Obs"}, {"key": "alt_ft", "label": "Altitude (ft)"}, {"key": "alert_window", "label": "Alert in force (UTC)"}], rows=rows))
    ctx.add_layer("alerts", "NWS alert polygons (current products)", al, {"type": "fill", "colorBy": {"property": "severity", "map": SEV_COLOR, "default": "#8fa09e"}, "fillOpacity": 0.2, "lineWidth": 1.2}, opacity=0.7,
                  legend=[{"label": k, "color": v} for k, v in SEV_COLOR.items() if k != "Unknown"], drop=("headline",), note="Forecast/analysis products — not measured footprints. No vertical extent is modelled.")
    segs = [Feat(f"{hexid}_seg{i}", LineString(s), {"segment": i}, None, "aircraft_observations", "live") for i, s in enumerate(tr["segments"])]
    if segs:
        ctx.add_layer("track_line", "Observed track (continuous segments)", FeatureSet("track_line", segs, "aircraft_observations", "live", utcnow(), "", "ODbL 1.0", "adsb.lol contributors", ""), {"type": "line", "color": "#fad1ff", "lineWidth": 2.4},
                      legend=[{"label": "observed track (not bridged across gaps)", "color": "#fad1ff"}])
    hit_ids = {h.id for h in hits.feats}
    for f in trk.feats: f.props["in_alert"] = f.id in hit_ids
    ctx.add_layer("track_pts", "Observed positions", trk, {"type": "circle", "color": "#cbfffc", "radius": 3.5, "stroke": "#011d1c", "highlight": {"property": "in_alert", "value": True, "color": "#f2796f"}},
                  legend=[{"label": "observation", "color": "#cbfffc"}, {"label": "inside an in-force alert", "color": "#f2796f"}])
    ctx.limitations += ["An observation inside a warning polygon means only that the reported position was geographically inside the polygon while the alert was in force — it does NOT show the aircraft experienced hazardous conditions (many NWS products concern surface hazards and carry no altitude limits).",
                        "Positions between observations are unknown; the track is broken wherever observations are more than 3 minutes apart and the aircraft may have been inside or outside an alert in between.",
                        "NWS alerts are fetched now; each is judged against its own onset/ends times, but alerts that were cancelled early or are no longer listed cannot be evaluated.",
                        f"Weather radar/satellite overlays ({', '.join(overlays or []) or 'none selected'}) are display-only context and were not used in any calculation."]
    if len(pts) < 3: ctx.warnings.append(f"Only {len(pts)} observation(s) are retained for this aircraft in the window; the analysis is correspondingly thin.")
    if spatial_only: ctx.warnings.append(f"{spatial_only} observation/alert overlap(s) were discarded because the alert was not in force at the observation time.")
    ctx.methodology += ["Read this aircraft's retained observations for the window from the local store (no interpolation or reconstruction).", "Fetch current NWS alerts for the area around the track.",
                        "Test each observation against alert polygons using each observation's own time.", "Summarise intersections; the optional local-model narrative may only cite these results."]
    ctx.investigate = [{"type": "aircraft", "id": trk.feats[-1].id, "label": cs or hexid.upper(), "source_id": "aircraft_observations"}]
    return ResultBundle(execution_id=ctx.id, template_key=None, title=title,
                        question=question or f"How do the observed positions of {cs or hexid.upper()} over the last {window_min} minutes relate to National Weather Service alerts?", mode="live", data_state="live" if al_fs.state == "live" else al_fs.state,
                        viewport={"bbox": list(bbox)}, time_range={"start": _dt(pts[0]["t"]).isoformat(), "end": _dt(pts[-1]["t"]).isoformat()}, layers=ctx.layers, metrics=ctx.metrics, tables=ctx.tables, charts=ctx.charts, evidence=ctx.evidence,
                        calculations=ctx.calcs, sources=list(ctx.sources.values()), warnings=ctx.warnings, limitations=ctx.limitations, methodology=ctx.methodology, tool_calls=ctx.tool_calls, params=ctx.params, degraded=degraded,
                        media={"flight_analysis": {"hex": hexid, "callsign": cs, "window_min": window_min, "observations": len(pts), "first_observation": _dt(pts[0]["t"]).isoformat(), "last_observation": _dt(pts[-1]["t"]).isoformat(),
                                                   "observation_sources": sorted({p["src"] for p in pts}), "overlays_selected_display_only": overlays or [], "weather_layer": "NWS active alerts (api.weather.gov)",
                                                   "weather_state": al_fs.state, "weather_retrieved_at": al_fs.retrieved_at.isoformat() if al_fs.retrieved_at else None}},
                        started_at=started.isoformat(), finished_at=utcnow().isoformat(), duration_ms=int((time.monotonic() - t0) * 1000), investigate=ctx.investigate)
