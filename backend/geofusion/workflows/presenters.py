"""Presenters turn executed-plan variables into metrics/tables/charts/layers with explicit evidence and limitations.
Each one states what the numbers are NOT (e.g. detections are not fire perimeters)."""
from __future__ import annotations
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any
from shapely import contains_xy
from shapely.geometry import Point, shape, mapping, box
from shapely.ops import unary_union, polygonize
from ..spatial import engine as E
from ..adapters.base import parse_ts
from .. import packs
from . import datasets as D
from .core import (ExecContext, Table, Chart, Feat, FeatureSet, PlanError, _derive, _get, Metric)

# Oracle palette (see DESIGN_SYSTEM_ALIGNMENT.md)
AQUA, TEAL, PINK, OK, WARN, DANGER, MIST, TEXT3 = "#cbfffc", "#00827c", "#fad1ff", "#5fd6c7", "#e8b84a", "#f2796f", "#edfffe", "#8fa09e"
SEV_COLOR = {"Extreme": "#f2796f", "Severe": "#e8b84a", "Moderate": "#cbfffc", "Minor": "#5fd6c7", "Unknown": "#8fa09e"}


def _fmt_time(v):
    return v.isoformat() if isinstance(v, datetime) else v


def _bounds_of(fs: FeatureSet):
    return E.bbox_of([f.geom for f in fs.feats if f.geom is not None])


def ais_type_name(code):
    if code is None: return "Unknown"
    c = int(code)
    if 70 <= c <= 79: return "Cargo"
    if 80 <= c <= 89: return "Tanker"
    if 60 <= c <= 69: return "Passenger"
    if c == 30: return "Fishing"
    if c in (31, 32, 52): return "Towing/tug"
    if c == 36: return "Sailing"
    if c == 37: return "Pleasure craft"
    if c in (35,): return "Military"
    if c in (50, 51, 53, 54, 55, 57, 58, 59): return "Special craft/pilot/SAR"
    if 40 <= c <= 49: return "High-speed craft"
    return "Other/unspecified"


# =============================================================== 1. aviation + weather
def present_aviation_weather(ctx: ExecContext):
    ac, acf, al, alf, alv, hits = (ctx.vars[k] for k in ("ac", "ac_f", "al", "al_f", "al_valid", "hits"))
    excluded = ctx.vars.get("al_valid_excluded", 0); ref = ctx.vars.get("al_valid_ref")
    nogeo = sum(1 for f in alf.feats if f.geom is None)
    hit_ids = {f.id for f in hits.feats}
    calc = ctx.calc("Aircraft-in-warning point-in-polygon", "Exact point-in-polygon of last-reported ADS-B positions against NWS alert polygons valid at the evaluation time; boundary counts as inside.",
                    {"altitude_ft": [ctx.params["min_alt_ft"], ctx.params["max_alt_ft"]], "min_severity": ctx.params["min_severity"], "evaluated_at": ref}, {"aircraft": len(acf), "alerts_valid": len(alv)}, {"aircraft_in_alerts": len(hits)})
    e_ac = ctx.ev(f"{len(ac)} ADS-B aircraft positions in the region snapshot (adsb.lol)", "adsb_lol", kind="dataset", retrieved_at=ac.retrieved_at, state=ac.state, url="https://api.adsb.lol/docs")
    e_al = ctx.ev(f"{len(al)} NWS alerts retrieved for the region; {len(alv)} valid at {_fmt_time(ref)}", "nws_alerts", kind="dataset", retrieved_at=al.retrieved_at, state=al.state, url="https://api.weather.gov/alerts/active")
    e_hit = ctx.ev(f"{len(hits)} aircraft position(s) fall inside a valid NWS alert polygon", "adsb_lol", kind="calculation", records=sorted(hit_ids), calc=calc, retrieved_at=ac.retrieved_at)
    ctx.metric("aircraft_total", "Aircraft positions in snapshot", len(ac), "", "Last reported ADS-B positions; coverage depends on volunteer receivers", evidence=[e_ac])
    ctx.metric("aircraft_after_filters", "After altitude/age filters", len(acf), "", f"{ctx.params['min_alt_ft']}–{ctx.params['max_alt_ft']} ft", calc=calc)
    ctx.metric("alerts_valid", "NWS alerts valid at evaluation time", len(alv), "", f"{excluded} expired/not yet effective excluded; {nogeo} without usable geometry", evidence=[e_al])
    ctx.metric("aircraft_in_alerts", "Aircraft inside a warning polygon", len(hits), "", "Position-in-polygon at snapshot time", calc=calc, evidence=[e_hit])
    low = [f for f in hits.feats if (f.props.get("alt_baro_ft") or 0) < 10000]
    ctx.metric("low_alt_hits", "…below 10,000 ft (most relevant to surface weather)", len(low), "", "Cruise-altitude aircraft above a marine/surface warning are not meaningfully affected by it", calc=calc)
    ctx.metric("share", "Share of filtered aircraft", round(100 * len(hits) / len(acf), 1) if len(acf) else None, "%", calc=calc)
    rows = []; by_event = Counter()
    for f in sorted(hits.feats, key=lambda x: (x.props.get("alt_baro_ft") or 0)):      # lowest altitude first
        m = f.props["_matched"]; ev = sorted({x["event"] for x in m if x.get("event")})
        for e in ev: by_event[e] += 1
        rows.append({"callsign": f.props.get("callsign") or "—", "hex": f.props.get("hex"), "type": f.props.get("type") or "—", "alt_ft": f.props.get("alt_baro_ft"), "gs_kt": f.props.get("ground_speed_kt"),
                     "alert": "; ".join(ev), "severity": ", ".join(sorted({x.get("severity") or "?" for x in m})), "alert_ends": (m[0].get("ends") or "")[:16].replace("T", " "), "position_age_s": f.props.get("position_age_s"), "_id": f.id})
    ctx.tables.append(Table(id="hits", title="Aircraft inside valid weather alert polygons", columns=[{"key": "callsign", "label": "Callsign"}, {"key": "hex", "label": "ICAO hex"}, {"key": "type", "label": "Type"}, {"key": "alt_ft", "label": "Alt (ft)"},
                            {"key": "gs_kt", "label": "GS (kt)"}, {"key": "alert", "label": "Alert"}, {"key": "severity", "label": "Severity"}, {"key": "alert_ends", "label": "Alert ends (UTC)"}, {"key": "position_age_s", "label": "Pos. age (s)"}],
                            rows=rows, row_geometry_layer="aircraft_hits"))
    if by_event:
        ev_items = by_event.most_common(10)
        ctx.charts.append(Chart(id="by_event", title="Aircraft inside alerts, by alert type", type="hbar", categories=[k for k, _ in ev_items], series=[{"name": "aircraft", "data": [v for _, v in ev_items]}], y_label="aircraft"))
    for f in acf.feats: f.props["in_alert"] = f.id in hit_ids
    ctx.add_layer("alerts", "NWS alert polygons (valid)", alv, {"type": "fill", "colorBy": {"property": "severity", "map": SEV_COLOR, "default": TEXT3}, "fillOpacity": 0.22, "lineWidth": 1.2}, opacity=0.7,
                  legend=[{"label": k, "color": v} for k, v in SEV_COLOR.items() if k != "Unknown"], drop=("headline",))
    ctx.add_layer("aircraft", "Aircraft (last reported positions)", acf, {"type": "aircraft", "noCluster": True, "color": AQUA, "highlight": {"property": "in_alert", "value": True, "color": PINK}, "headingProperty": "track_deg"},
                  legend=[{"label": "aircraft", "color": AQUA}, {"label": "inside alert", "color": PINK}], note="Symbols are rotated to reported track; positions are NOT interpolated.")
    ctx.add_layer("aircraft_hits", "Aircraft inside alerts (rings)", hits, {"type": "circle", "color": "rgba(250,209,255,0)", "radius": 8, "stroke": PINK, "strokeWidth": 1.8}, visible=True)
    ctx.limitations += ["NWS warnings/advisories are forecast/analysis products for areas, not measured footprints; an aircraft inside a polygon is not necessarily affected (many alerts concern surface hazards).",
                        "ADS-B positions are last reported, may be minutes old, and exclude aircraft without transponders/ADS-B or outside receiver coverage.",
                        "Alerts without polygon geometry are resolved to NWS zone geometry when possible; unresolved alerts are excluded and counted."]
    if nogeo: ctx.warnings.append(f"{nogeo} valid alert(s) had no usable geometry and were excluded from the spatial test.")
    ctx.methodology += ["Load the cached ADS-B snapshot and NWS alerts (retrieved together).", "Keep alerts whose onset/ends window contains the evaluation time.", "Filter aircraft by altitude and position age.", "Exact point-in-polygon of each aircraft position against every valid alert polygon."]
    ctx.investigate = [{"type": "aircraft", "id": f.id, "label": (f.props.get("callsign") or f.props.get("hex")), "source_id": "adsb_lol"} for f in hits.feats[:12]]
    return {"bbox": _bounds_of(acf) or (-81, 33.5, -72.5, 41), "time_ref": ref}


# =============================================================== 2. maritime + marine weather (historical day, two ports)
def _spacetime_join(ctx: ExecContext, a):
    import duckdb
    W = _get(ctx, a.warnings); pf = D.PORT_FILES[a.port]; pts_path = D.ais_points(a.port)
    from .. import packs
    vessels = {v["mmsi"]: v for v in packs.load_json("hamptonroads", pf["vessels"])["vessels"]}
    con = duckdb.connect(); rows_by_w = {}
    allv = defaultdict(list)
    for w in W.feats:
        iss, exp = parse_ts(w.props["issued"]), parse_ts(w.props["expires"])
        slack = timedelta(minutes=a.slack_min); b = w.geom.bounds
        q = con.execute("SELECT mmsi, t, lon, lat, sog_kt, cog_deg FROM read_parquet(?) WHERE t BETWEEN ? AND ? AND lon BETWEEN ? AND ? AND lat BETWEEN ? AND ?",
                        [pts_path, iss - slack, exp + slack, b[0], b[2], b[1], b[3]]).fetchall()
        if not q: rows_by_w[w.id] = []; continue
        import numpy as np
        lons = np.array([r[2] for r in q]); lats = np.array([r[3] for r in q]); m = contains_xy(w.geom, lons, lats)
        inside = [q[i] for i in np.nonzero(m)[0]]; rows_by_w[w.id] = inside
        for r in inside: allv[r[0]].append((w.id, r))
    ctx.vars[a.as_] = {"by_warning": rows_by_w, "vessels": vessels, "per_vessel": allv, "port": a.port}
    n = len({m for r in rows_by_w.values() for m in (x[0] for x in r)})
    return f"{pf['label']}: {len(W)} warnings × AIS day → {n} distinct vessels with ≥1 report inside a warning during its validity window"

from .core import TOOLS, IMPL, _Args
from pydantic import Field
from typing import Literal
class SpaceTimeJoin(_Args):
    warnings: str; as_: str = Field(alias="as"); slack_min: int = Field(default=0, ge=0, le=30); port: Literal["norfolk", "losangeles"] = "norfolk"
TOOLS["spacetime_join_ais"] = SpaceTimeJoin; IMPL["spacetime_join_ais"] = _spacetime_join


def _port_stats(port: str) -> dict:
    from .. import packs
    pf = D.PORT_FILES[port]; vj = packs.load_json("hamptonroads", pf["vessels"]); den = packs.load_json("hamptonroads", pf["density"])
    types = Counter(ais_type_name(v.get("vessel_type_code")) for v in vj["vessels"])
    cells = den["cells"]; top = max(cells, key=lambda c: c[2]) if cells else None
    return {"port": port, "label": pf["label"], "meta": vj["meta"], "types": types, "cells": cells, "cell_deg": den["cell_deg"], "top": top, "points": vj["meta"]["points_kept"]}


def present_maritime_weather(ctx: ExecContext):
    from .. import packs
    port = ctx.params.get("port", "norfolk"); pf = D.PORT_FILES[port]
    W = ctx.vars["smw"]; j = ctx.vars["join"]; meta = packs.load_json("hamptonroads", pf["vessels"])["meta"]
    nd = packs.load_json("hamptonroads", pf["ndbc"]); day = meta["day"]
    distinct = {r[0] for rr in j["by_warning"].values() for r in rr}; moving = {r[0] for rr in j["by_warning"].values() for r in rr if (r[4] or 0) > 0.5}
    npts = sum(len(v) for v in j["by_warning"].values())
    calc = ctx.calc("AIS positions inside Special Marine Warning polygons during validity", "For each warning polygon and its [issued, expires] window, select AIS reports (1 per vessel per 5 min) with timestamps in the window and test exact point-in-polygon.",
                    {"slack_min": ctx.params["slack_min"], "day": day, "port": port, "downsample": meta["downsample"]}, {"warnings": len(W), "ais_points_day": meta["points_kept"], "vessels_day": meta["vessels"]}, {"distinct_vessels": len(distinct), "points": npts})
    e_ais = ctx.ev(f"{meta['vessels']} distinct vessels and {meta['points_kept']:,} downsampled AIS reports in the {pf['label']} box on {day}", "marinecadastre_ais", kind="dataset", state="historical", url="https://hub.marinecadastre.gov/pages/vesseltraffic")
    wf = packs.file_meta("hamptonroads", "hist_marine_warnings.geojson" if port == "norfolk" else "hist_marine_warnings_la.geojson").get("note", "")
    e_w = ctx.ev(f"{len(W)} unique Special Marine Warning polygon(s) archived for {pf['label']} on {day} (IEM VTEC archive)" + ("; the archive query returned none for this port and day" if not len(W) else ""), "iem_vtec_archive", kind="dataset" if len(W) else "absence", state="historical", url="https://mesonet.agron.iastate.edu/request/gis/watchwarn.phtml")
    e_j = ctx.ev(f"{len(distinct)} distinct vessels had ≥1 AIS report inside a warning polygon during its validity window", "marinecadastre_ais", kind="calculation", calc=calc, records=sorted(distinct)[:25], state="historical")
    ctx.metric("warnings", "Special Marine Warnings that day", len(W), "", "Unique polygons (superseded updates de-duplicated)" + ("; none were issued for this port that day" if not len(W) else ""), evidence=[e_w])
    ctx.metric("vessels_day", "Vessels reporting in the study area", meta["vessels"], "", f"AIS terrestrial/satellite reports on {day}", evidence=[e_ais])
    ctx.metric("vessels_in_warnings", "Vessels reporting inside a warning", len(distinct), "", "≥1 AIS report inside a polygon during its validity", calc=calc, evidence=[e_j])
    ctx.metric("vessels_underway", "…of which reported >0.5 kt", len(moving), "", "AIS speed over ground", calc=calc)
    # --- traffic density (all reports, not only those inside warnings) and port comparison
    st = {p_: _port_stats(p_) for p_ in D.PORT_FILES}; me = st[port]; other = st["losangeles" if port == "norfolk" else "norfolk"]
    cells = me["cells"]; cd = me["cell_deg"]
    if me["top"]:
        t = me["top"]; hrs = t[2] * 5 / 60
        c_den = ctx.calc("AIS traffic density grid", f"AIS reports (≤1 per vessel per 5 min) counted per {cd}° cell (~2 km); vessel-hours = reports × 5 min.", {"cell_deg": cd}, {"reports": me["points"]}, {"cells": len(cells), "busiest_cell_reports": t[2]})
        e_d = ctx.ev(f"Busiest {cd}° cell holds {t[2]} reports from {t[3]} distinct vessels (≈{hrs:.1f} vessel-hours)", "marinecadastre_ais", kind="calculation", calc=c_den, state="historical")
        ctx.metric("density_peak", "Busiest ~2 km cell (reports)", t[2], "reports", f"{t[3]} distinct vessels, ≈{hrs:.1f} vessel-hours at lon {t[0]:.2f}, lat {t[1]:.2f}", calc=c_den, evidence=[e_d])
    ctx.tables.append(Table(id="ports", title="Port comparison (same archive day, AIS only)", columns=[{"key": "port", "label": "Study area"}, {"key": "vessels", "label": "Vessels"}, {"key": "reports", "label": "AIS reports"}, {"key": "cargo", "label": "Cargo"}, {"key": "tanker", "label": "Tanker"}, {"key": "passenger", "label": "Passenger"}, {"key": "busiest", "label": "Busiest cell (reports)"}],
                            rows=[{"port": x["label"] + (" ◀" if x["port"] == port else ""), "vessels": x["meta"]["vessels"], "reports": x["points"], "cargo": x["types"].get("Cargo", 0), "tanker": x["types"].get("Tanker", 0), "passenger": x["types"].get("Passenger", 0), "busiest": x["top"][2] if x["top"] else 0} for x in st.values()],
                            note="Counts are AIS-visible vessels in each fixed box on one day — not port throughput, not completeness."))
    # per-warning table
    rows = []
    for w in sorted(W.feats, key=lambda f: f.props["issued"]):
        rr = j["by_warning"].get(w.id, []); ves = {r[0] for r in rr}
        rows.append({"issued": w.props["issued"][11:16] + "Z", "expires": w.props["expires"][11:16] + "Z", "area_km2": w.props["area_km2"], "vessels": len(ves), "reports": len(rr), "max_sog": round(max([(r[4] or 0) for r in rr], default=0), 1), "_id": w.id})
    if rows:
        ctx.tables.append(Table(id="warnings", title="Special Marine Warnings and AIS reports inside them", columns=[{"key": "issued", "label": "Issued (UTC)"}, {"key": "expires", "label": "Expires"}, {"key": "area_km2", "label": "Area (km²)"},
                               {"key": "vessels", "label": "Vessels"}, {"key": "reports", "label": "AIS reports"}, {"key": "max_sog", "label": "Max SOG (kt)"}], rows=rows, row_geometry_layer="warnings"))
    else:
        ctx.warnings.append(f"No Special Marine Warnings were archived for {pf['label']} on {day}; the warning-overlap analysis is empty for this port (a real empty result, not an outage). Traffic density and comparison still apply.")
    # vessels by type
    tcount = Counter(ais_type_name(j["vessels"].get(m, {}).get("vessel_type_code")) for m in distinct) if distinct else me["types"]
    if tcount:
        items = tcount.most_common(8)
        ctx.charts.append(Chart(id="vessel_types", title=("Vessel types inside warnings" if distinct else f"Vessel types in {pf['label']} (all AIS-visible)"), type="hbar", categories=[k for k, _ in items], series=[{"name": "vessels", "data": [v for _, v in items]}], note="From AIS static type codes; unspecified types are common."))
    # buoys: near each warning, peaks in window
    ob = nd["observations"]; stn = nd["stations"]; peaks = []
    for w in W.feats:
        iss, exp = parse_ts(w.props["issued"]), parse_ts(w.props["expires"])
        for s_, (lon, lat) in stn.items():
            dkm = E.distance_km(Point(lon, lat), w.geom)
            if dkm > 50: continue
            win = [o for o in ob if o["station"] == s_ and iss <= parse_ts(o["t"]) <= exp]
            g = [o["gst_ms"] for o in win if o["gst_ms"] is not None]; ws = [o["wspd_ms"] for o in win if o["wspd_ms"] is not None]
            if g or ws: peaks.append({"warning": w.props["issued"][11:16] + "Z", "station": s_, "dist_km": round(dkm, 1), "peak_gust_kt": round(max(g) * 1.9438, 1) if g else None, "peak_wind_kt": round(max(ws) * 1.9438, 1) if ws else None, "obs": len(win)})
    if peaks:
        ctx.tables.append(Table(id="buoys", title="NDBC station observations during each warning (stations ≤50 km from polygon)", columns=[{"key": "warning", "label": "Warning issued"}, {"key": "station", "label": "Station"}, {"key": "dist_km", "label": "Dist. (km)"},
                               {"key": "peak_gust_kt", "label": "Peak gust (kt)"}, {"key": "peak_wind_kt", "label": "Peak wind (kt)"}, {"key": "obs", "label": "Obs in window"}], rows=peaks,
                               note="Station-measured values (not forecasts). Hourly/6-minute sampling can miss short gusts."))
        ctx.ev("NDBC stations within 50 km of warning polygons recorded the listed peak winds during validity windows", "ndbc_historical_stdmet", kind="observation", state="historical", url="https://www.ndbc.noaa.gov/")
    best = Counter(p_["station"] for p_ in peaks).most_common(1) or ([(next(iter(stn)), 0)] if stn else [])
    if best:
        s_ = best[0][0]; ser = sorted([o for o in ob if o["station"] == s_ and o["wspd_ms"] is not None], key=lambda o: o["t"])
        if ser:
            ctx.charts.append(Chart(id="wind_ts", title=f"Station {s_}: wind and gust (kt)" + (", warning windows shaded" if W.feats else ""), type="line", x_label="UTC", y_label="kt", categories=[o["t"][11:16] for o in ser],
                                    series=[{"name": "wind", "data": [round(o["wspd_ms"] * 1.9438, 1) for o in ser]}, {"name": "gust", "data": [round(o["gst_ms"] * 1.9438, 1) if o["gst_ms"] is not None else None for o in ser]}],
                                    bands=[{"from": w.props["issued"][11:16], "to": w.props["expires"][11:16]} for w in W.feats], note="Station values as reported; shaded bands are NWS warning validity windows."))
    # layers: density first (beneath), then warnings/vessels/buoys
    den_feats = [Feat(f"cell_{i}", box(c[0], c[1], c[0] + cd, c[1] + cd), {"reports": c[2], "distinct_vessels": c[3], "moving_reports": c[4], "vessel_hours": round(c[2] * 5 / 60, 1)}, None, "marinecadastre_ais", "historical") for i, c in enumerate(cells)]
    mx = max([c[2] for c in cells] + [1])
    dfs = FeatureSet("density", den_feats, "marinecadastre_ais", "historical", None, day, "US Government work — public domain", "BOEM & NOAA MarineCadastre.gov AIS (derived density grid)", "https://hub.marinecadastre.gov/pages/vesseltraffic", pack="hamptonroads")
    ctx.add_layer("density", "AIS traffic density (reports per ~2 km cell)", dfs, {"type": "fill", "colorBy": {"property": "reports", "stops": [[1, "#0a4a46"], [max(2, mx * 0.02), "#00827c"], [mx * 0.15, "#cbfffc"], [mx * 0.5, "#fad1ff"]], "default": "#0a4a46"}, "fillOpacity": 0.5, "lineWidth": 0}, visible=not len(W), opacity=0.8,
                  legend=[{"label": "few", "color": "#0a4a46"}, {"label": "some", "color": "#00827c"}, {"label": "busy", "color": "#cbfffc"}, {"label": "busiest", "color": "#fad1ff"}], note="Historical AIS; a visible vessel-presence map, not port throughput.", limit=12000)
    ctx.add_layer("warnings", "Special Marine Warnings (archived)", W, {"type": "fill", "color": WARN, "fillOpacity": 0.2, "lineWidth": 1.4}, note="Warning polygons are NWS products, not measured footprints.")
    ptsfs = []
    for m, items in list(j["per_vessel"].items())[:400]:
        for wid, r in items[:400]:
            ptsfs.append(Feat(f"{m}@{r[1].isoformat()}", Point(r[2], r[3]), {"mmsi": m, "name": j["vessels"].get(m, {}).get("name"), "type": ais_type_name(j["vessels"].get(m, {}).get("vessel_type_code")), "sog_kt": r[4], "cog_deg": r[5], "t": r[1].isoformat(), "epoch": int(r[1].timestamp())},
                              r[1], "marinecadastre_ais", "historical"))
    pfs = FeatureSet("vessel_points", ptsfs, "marinecadastre_ais", "historical", None, day, "US Government work — public domain", "BOEM & NOAA MarineCadastre.gov", "https://hub.marinecadastre.gov/pages/vesseltraffic", pack="hamptonroads")
    ctx.add_layer("vessels", "AIS reports inside warnings (historical)", pfs, {"type": "circle", "color": AQUA, "radius": 3.5, "timeProperty": "epoch"}, limit=20000, note="Historical AIS (not live). 5-minute downsample. Sparse AIS coverage ≠ complete traffic.")
    sfs = FeatureSet("buoys", [Feat(s_, Point(*ll), {"station": s_}, None, "ndbc_historical_stdmet", "historical") for s_, ll in stn.items()], "ndbc_historical_stdmet", "historical", None, day, "US Government work — public domain", "NOAA NDBC")
    ctx.add_layer("buoys", "NDBC stations", sfs, {"type": "circle", "color": WARN, "radius": 6, "stroke": "#ffffff"})
    ctx.limitations += ["Special Marine Warning polygons are NWS warning products valid for a short window; presence inside a polygon does not imply the vessel experienced the hazard.",
                        "AIS is self-reported and incomplete (terrestrial receivers, class A/B differences, gaps); no inference about vessel intent, cargo or safety is made. Destination fields are not used.",
                        "This scenario uses a fixed historical day (AIS archive + archived warnings + NDBC). It is not live; live AIS requires a user-supplied AISStream key.",
                        "Port comparison counts AIS-visible vessels in two fixed boxes on one day; it says nothing about relative port size or throughput."]
    ctx.methodology += ["Select unique Special Marine Warning polygons archived for the port's forecast offices on the study day.", "For each, select downsampled AIS reports in its [issued, expires] window.", "Exact point-in-polygon test; count distinct MMSIs.", "Compare with NDBC station values (stations ≤50 km from the polygon) in the same windows.", "Aggregate all AIS reports into a ~2 km density grid for the traffic layer and port comparison."]
    ctx.investigate = [{"type": "vessel", "id": m, "label": (j["vessels"].get(m, {}).get("name") or m), "source_id": "marinecadastre_ais"} for m in list(distinct)[:12]] + [{"type": "warning", "id": w.id, "label": f"SMW {w.props['issued'][11:16]}Z", "source_id": "iem_vtec_archive"} for w in W.feats[:4]]
    vids = list(j["per_vessel"].keys())[:400]
    import duckdb
    con = duckdb.connect(); replay_note = "Historical AIS reports (5-min), real data; not interpolated."
    if not vids:         # no warning overlap: replay the vessels with the most AIS reports that day (still real observations)
        vids = [r[0] for r in con.execute("SELECT mmsi FROM read_parquet(?) GROUP BY mmsi ORDER BY count(*) DESC LIMIT 300", [D.ais_points(port)]).fetchall()]
        replay_note = "No warning overlap for this port: replaying the 300 vessels with the most AIS reports that day (real data; not interpolated)."
    ph = ",".join("?" * len(vids))
    rp = con.execute(f"SELECT mmsi, epoch(t)::BIGINT, round(lon,5), round(lat,5), round(sog_kt,1) FROM read_parquet(?) WHERE mmsi IN ({ph}) ORDER BY t", [D.ais_points(port)] + vids).fetchall() if vids else []
    ctx_media = {"replay": {"kind": "ais", "day": day, "vessels": vids, "points": [[vids.index(r[0]), r[1], r[2], r[3], r[4]] for r in rp], "note": replay_note}} if vids else {}
    return {"bbox": tuple(meta["bbox"]), "media": ctx_media, "time": {"start": f"{day}T00:00:00+00:00", "end": f"{day}T23:59:59+00:00"}}


# =============================================================== 3. wildfire + population exposure
def present_wildfire(ctx: ExecContext):
    fire, buf, tr, hosp = ctx.vars["fire"], ctx.vars["buf"], ctx.vars["tracts"], ctx.vars["hosp"]
    pe: E.PopEstimate = ctx.vars["pop_aw"]; pu: E.PopEstimate = ctx.vars["pop_wu"]
    hv = ctx.vars["hi_svi"]; km = ctx.params["buffer_km"]; thr = ctx.params["svi_threshold"]
    area = buf.feats[0].props["area_km2"] if buf.feats else 0
    c1 = ctx.calc("Detection buffer", f"Each VIIRS thermal detection buffered {km} km (UTM-projected), unioned.", {"buffer_km": km, "confidence_excluded": ctx.params.get("exclude_low", True)}, {"detections": len(fire)}, {"area_km2": area})
    c2 = ctx.calc("Exposed population (area-weighted)", pe.caveats[1], {"method": "area_weighted", "units": "2020 census tracts"}, {"tracts_intersected": pe.units_intersected}, {"estimate": pe.estimate, "lower": pe.lower, "upper": pe.upper})
    hv_pop = sum((f.props.get("pop_2020") or 0) for f in hv.feats)
    # high-vulnerability tract populations, area-weighted
    hv_est = E.population_in(buf.feats[0].geom, [(f.geom, f.props.get("pop_2020") or 0, f.props) for f in hv.feats], "area_weighted") if buf.feats and hv.feats else None
    c3 = ctx.calc("High-vulnerability exposed population", f"Tracts with SVI overall percentile ≥ {thr} intersecting the buffer; area-weighted.", {"svi_threshold": thr}, {"tracts": len(hv)}, {"estimate": hv_est.estimate if hv_est else 0})
    e_f = ctx.ev(f"{len(fire)} VIIRS thermal detections in the region (cached 24 h snapshot)", "firms_viirs", kind="dataset", retrieved_at=fire.retrieved_at, state=fire.state, url="https://firms.modaps.eosdis.nasa.gov/")
    e_p = ctx.ev(f"Approximately {pe.estimate:,} people (range {pe.lower:,}–{pe.upper:,}) live in tracts overlapped by {km} km buffers around detections", "census_tigerweb_2020", kind="calculation", calc=c2, state="historical")
    ctx.metric("detections", "Thermal detections (24 h)", len(fire), "", "Satellite thermal anomalies — not fire perimeters, not confirmed wildfires", evidence=[e_f])
    ctx.metric("frp", "Total fire radiative power", round(sum(f.props.get("frp_mw") or 0 for f in fire.feats)), "MW", "Sum of detection FRP; indicates energy, not area burned")
    ctx.metric("buffer_area", f"{km} km buffer area", round(area), "km²", calc=c1)
    ctx.metric("pop_est", "People in tracts within buffer (area-weighted)", pe.estimate, "people", "Screening estimate; uniform-density assumption within tracts", calc=c2, evidence=[e_p], bounds=(pe.lower, pe.upper))
    ctx.metric("pop_whole", "Upper bound (whole tracts touching buffer)", pu.estimate, "people", "Overstates exposure", calc=c2)
    ctx.metric("hv_pop", f"…in high-vulnerability tracts (SVI ≥ {thr})", hv_est.estimate if hv_est else 0, "people", "CDC SVI 2022 overall percentile, tract level (ACS 2018–2022 based)", calc=c3, bounds=(hv_est.lower, hv_est.upper) if hv_est else None)
    ctx.metric("hospitals_near", f"Hospitals within {km} km of a detection", len(hosp), "", "CMS-listed, geocoded; not operational status")
    nn = ctx.vars.get("nearest_h", [])
    tops = sorted(pe.detail, key=lambda d: -d["contribution"])[:12]
    ctx.tables.append(Table(id="tracts", title="Tracts contributing most to the exposure estimate", columns=[{"key": "name", "label": "Tract"}, {"key": "pop", "label": "2020 pop."}, {"key": "fraction_in_region", "label": "Fraction in buffer"}, {"key": "contribution", "label": "Contribution"}],
                            rows=[dict(t, _id=t["id"]) for t in tops], row_geometry_layer="tracts", note="Fraction = area(tract ∩ buffer) / area(tract) in an equal-area CRS."))
    if nn:
        best = {}
        for r in nn: best.setdefault(r["origin"], r)
        ctx.tables.append(Table(id="hosp", title="Nearest hospital to the most energetic detections (by FRP)", columns=[{"key": "origin_label", "label": "Detection"}, {"key": "target_name", "label": "Hospital"}, {"key": "distance_km", "label": "Distance (km)"}], rows=list(best.values())[:10]))
    # chart: FRP distribution
    frps = sorted([f.props.get("frp_mw") or 0 for f in fire.feats], reverse=True)
    bins = [(0, 5), (5, 15), (15, 50), (50, 150), (150, 1e9)]; labels = ["<5", "5–15", "15–50", "50–150", "≥150"]
    ctx.charts.append(Chart(id="frp_hist", title="Detections by fire radiative power (MW)", type="bar", categories=labels, series=[{"name": "detections", "data": [sum(1 for x in frps if lo <= x < hi) for lo, hi in bins]}], y_label="detections"))
    svi_vals = [f.props.get("svi_rpl_themes") for f in tr.feats if f.props.get("svi_rpl_themes") is not None and f.props.get("svi_rpl_themes") >= 0]
    miss = sum(1 for f in tr.feats if f.props.get("svi_rpl_themes") is None)
    if miss: ctx.warnings.append(f"{miss} of {len(tr)} tracts have no SVI value (suppressed/unmatched); they are excluded from the high-vulnerability count.")
    ctx.add_layer("tracts", "Census tracts — SVI overall percentile", tr, {"type": "fill", "colorBy": {"property": "svi_rpl_themes", "stops": [[0, "#0a4a46"], [0.5, "#00827c"], [0.75, "#e8b84a"], [1, "#f2796f"]], "default": "#2a3f3e"}, "fillOpacity": 0.45, "lineWidth": 0.4},
                  legend=[{"label": "SVI low", "color": "#0a4a46"}, {"label": "mid", "color": "#00827c"}, {"label": "high", "color": "#e8b84a"}, {"label": "very high", "color": "#f2796f"}], drop=("centroid",), opacity=0.7)
    ctx.add_layer("buffer", f"{km} km detection buffer", buf, {"type": "fill", "color": WARN, "fillOpacity": 0.15, "lineWidth": 1.2, "dash": True})
    ctx.add_layer("fire", "VIIRS thermal detections", fire, {"type": "circle", "color": DANGER, "radiusBy": {"property": "frp_mw", "min": 3, "max": 11}, "stroke": "#ffffff"}, note="Satellite thermal anomalies (24 h). Not fire perimeters.")
    ctx.add_layer("hospitals", "Hospitals within buffer", hosp, {"type": "symbol", "glyph": "H", "color": OK})
    ctx.limitations += ["Thermal detections include non-wildfire heat sources; a detection is not a confirmed wildfire and has no perimeter.", "Buffers are distance screens, not smoke dispersion, evacuation or fire-spread models.",
                        "Tract populations are 2020 decennial counts (differential privacy); people are assumed evenly spread within each tract.", "SVI percentile ranks derive from ACS 5-year estimates with margins of error; tract-level differences can be within MOE.",
                        "Hospital locations come from CMS listings geocoded by the Census Geocoder (~89–94% match); unmatched facilities are missing."]
    ctx.methodology += ["Load the cached FIRMS VIIRS 24 h detections for the region.", f"Buffer detections by {km} km in UTM and union them.", "Intersect with 2020 census tracts; area-weight tract population (lower/upper bounds reported).", "Join CDC SVI; test tracts against the SVI threshold.", "Find CMS hospitals inside the buffer; list nearest hospital to top-FRP detections."]
    ctx.investigate = [{"type": "region", "id": "buf_union", "label": f"{km} km buffer around detections", "source_id": "firms_viirs"}] + [{"type": "hospital", "id": f.id, "label": f.props.get("facility_name"), "source_id": "cms_hospitals"} for f in hosp.feats[:6]]
    return {"bbox": _bounds_of(fire) or None}


# =============================================================== 4. earthquake + infrastructure
def _mmi_polys(shake: FeatureSet):
    out = {}
    for f in shake.feats:
        lvl = f.props.get("value")
        if lvl is None or f.geom is None: continue
        polys = list(polygonize(unary_union(f.geom)))
        if polys: out[float(lvl)] = unary_union(polys)
    return out

def present_quake(ctx: ExecContext):
    main, shake, tr, hosp, apt = (ctx.vars[k] for k in ("main", "shake", "tracts", "hosp", "apt"))
    ev = main.feats[0]; epi = ev.geom
    polys = _mmi_polys(shake); lvl_min = float(ctx.params["min_mmi"])
    rings = [float(k) for k in ctx.params["ring_km"]]
    units = [(f.geom, f.props.get("pop_2020") or 0, f.props) for f in tr.feats if f.geom is not None]
    c_ring = ctx.calc("Distance rings", "UTM-projected circular buffers around the epicentre; area-weighted tract population.", {"rings_km": rings}, {"tracts": len(units)}, {})
    rows = []; pops = {}
    for k in rings:
        b = E.buffer_km(epi, k); pe = E.population_in(b, units, "area_weighted"); h = [f for f in hosp.feats if f.geom is not None and b.contains(f.geom)]
        ap = [f for f in apt.feats if f.geom is not None and b.contains(f.geom)]
        pops[k] = pe; rows.append({"zone": f"≤ {k:g} km of epicentre", "pop": pe.estimate, "range": f"{pe.lower:,}–{pe.upper:,}", "hospitals": len(h), "airports": len(ap), "basis": "distance buffer"})
    mmi_rows = []
    for lvl in sorted(polys):
        if lvl < lvl_min: continue
        pe = E.population_in(polys[lvl], units, "area_weighted"); h = [f for f in hosp.feats if f.geom is not None and polys[lvl].contains(f.geom)]; ap = [f for f in apt.feats if f.geom is not None and polys[lvl].contains(f.geom)]
        mmi_rows.append({"zone": f"modelled MMI ≥ {lvl:g}", "pop": pe.estimate, "range": f"{pe.lower:,}–{pe.upper:,}", "hospitals": len(h), "airports": len(ap), "basis": "USGS ShakeMap contour"})
    c_mmi = ctx.calc("ShakeMap-contour exposure", "Closed ShakeMap MMI contour rings polygonized; tracts area-weighted inside each ring (cumulative: people inside the ≥ level contour).", {"min_mmi": lvl_min}, {"contour_levels_closed": len(polys)}, {"levels": [r["zone"] for r in mmi_rows]})
    p = ev.props
    e_ev = ctx.ev(f"{p.get('title') or p.get('place')} (M{p.get('mag')}, depth {p.get('depth_km')} km) — USGS event {ev.id}", "usgs_earthquakes", kind="observation", records=[ev.id], observed_at=ev.observed_at, state="historical", url=p.get("url") or ev.record_url)
    e_sm = ctx.ev(f"USGS ShakeMap MMI contours ({len(polys)} closed levels within the region)", "usgs_shakemap", kind="dataset", state="historical")
    ctx.metric("mag", "Magnitude", p.get("mag"), {"mw": "Mw", "ml": "ML", "mb": "mb", "md": "Md"}.get((p.get("magType") or "").lower(), p.get("magType") or ""), "USGS preferred magnitude", evidence=[e_ev])
    ctx.metric("depth", "Depth", p.get("depth_km"), "km", evidence=[e_ev])
    ctx.metric("aftershocks", "Catalogued events in the first 7 days (M≥1.5)", len(ctx.vars["aft"]), "", "USGS catalog; completeness varies with magnitude", evidence=[ctx.ev(f"{len(ctx.vars['aft'])} USGS catalog events in the 7 days after the mainshock within the region", "usgs_earthquakes", kind="dataset", state="historical")])
    for r in mmi_rows[:3]:
        ctx.metric("pop_" + r["zone"], f"People in tracts, {r['zone']}", r["pop"], "people", r["range"] + " (lower–upper)", calc=c_mmi, evidence=[e_sm])
    nh = E.nearest(epi, [f.geom for f in hosp.feats if f.geom is not None], 5); hh = [f for f in hosp.feats if f.geom is not None]
    ctx.tables.append(Table(id="exposure", title="Exposure by shaking level and distance", columns=[{"key": "zone", "label": "Zone"}, {"key": "pop", "label": "People (est.)"}, {"key": "range", "label": "Range"}, {"key": "hospitals", "label": "Hospitals"}, {"key": "airports", "label": "Airports"}, {"key": "basis", "label": "Basis"}],
                            rows=mmi_rows + rows, note="Population is a tract-level area-weighted screening estimate; ShakeMap is modelled intensity."))
    ctx.tables.append(Table(id="nearest_h", title="Nearest hospitals to the epicentre", columns=[{"key": "name", "label": "Hospital"}, {"key": "city", "label": "City"}, {"key": "km", "label": "Distance (km)"}, {"key": "er", "label": "Emergency services (CMS)"}],
                            rows=[{"name": hh[j].props.get("facility_name"), "city": hh[j].props.get("citytown"), "km": d, "er": hh[j].props.get("emergency_services"), "_id": hh[j].id} for j, d in nh], row_geometry_layer="hospitals"))
    ctx.charts.append(Chart(id="pop_by_mmi", title="People in tracts inside each modelled shaking contour", type="bar", categories=[r["zone"].replace("modelled ", "") for r in mmi_rows], series=[{"name": "people (est.)", "data": [r["pop"] for r in mmi_rows]}], y_label="people"))
    tl = Chart(id="aftershock_ts", title="Catalogued events by magnitude, first 7 days", type="scatter", x_label="hours after mainshock", y_label="magnitude", series=[{"name": "events", "data": [[round((f.observed_at - ev.observed_at).total_seconds() / 3600, 2), f.props.get("mag")] for f in ctx.vars["aft"].feats if f.observed_at and f.props.get("mag") is not None]}])
    ctx.charts.append(tl)
    ctx.add_layer("shakemap", "ShakeMap MMI contours (modelled)", shake, {"type": "line", "colorFromProperty": "color", "lineWidth": 2}, note="Modelled intensity, not instrumental observation everywhere.")
    ctx.add_layer("tracts", "Census tracts — population density", tr, {"type": "fill", "colorBy": {"property": "density_per_km2", "stops": [[0, "#0a4a46"], [500, "#00827c"], [3000, "#cbfffc"], [10000, "#fad1ff"]], "default": "#2a3f3e"}, "fillOpacity": 0.35, "lineWidth": 0.3}, drop=("centroid",), opacity=0.6, visible=False)
    ctx.add_layer("aftershocks", "USGS catalogue events (first 7 days)", ctx.vars["aft"], {"type": "circle", "color": WARN, "radiusBy": {"property": "mag", "min": 2.5, "max": 9}, "stroke": "#011d1c"})
    ctx.add_layer("hospitals", "Hospitals (CMS, geocoded)", hosp, {"type": "symbol", "glyph": "H", "color": OK})
    ctx.add_layer("airports", "Airports (OurAirports)", apt, {"type": "circle", "color": AQUA, "radius": 5, "stroke": "#ffffff"})
    ctx.add_layer("mainshock", "Mainshock epicentre", main, {"type": "star", "color": DANGER})
    ctx.limitations += ["Historical event (2014). Population is the 2020 decennial count, not the 2014 population; hospital and airport lists reflect current records.", "Hospital/airport presence ≠ operational status or damage; no structural assessment is made.",
                        "ShakeMap contours are modelled; lower-intensity contours may be clipped at the pack boundary and are excluded from exposure counts."]
    ctx.methodology += ["Load the USGS mainshock, 7-day catalogue and ShakeMap contours.", "Polygonize closed contour rings; area-weight 2020 tract population inside each ring and distance buffer.", "Count hospitals/airports inside each zone; rank nearest hospitals by geodesic distance."]
    ctx.investigate = [{"type": "earthquake", "id": ev.id, "label": p.get("title"), "source_id": "usgs_earthquakes"}] + [{"type": "hospital", "id": hh[j].id, "label": hh[j].props.get("facility_name"), "source_id": "cms_hospitals"} for j, _ in nh[:5]]
    return {"bbox": (-122.9, 37.9, -121.7, 38.6), "time": {"start": _fmt_time(ev.observed_at), "end": _fmt_time(ev.observed_at + timedelta(days=7))}}


# =============================================================== 5. population insights
HR_LOCALITIES = {"51710": "Norfolk", "51810": "Virginia Beach", "51740": "Portsmouth", "51550": "Chesapeake", "51650": "Hampton", "51700": "Newport News", "51800": "Suffolk", "51735": "Poquoson", "51830": "Williamsburg",
                 "51199": "York County", "51095": "James City County", "51093": "Isle of Wight County", "51073": "Gloucester County", "51115": "Mathews County", "51181": "Surry County", "51175": "Southampton County", "51620": "Franklin",
                 "51001": "Accomack County", "51131": "Northampton County", "51041": "Chesterfield County", "51087": "Henrico County", "51760": "Richmond", "51085": "Hanover County", "51036": "Charles City County", "51145": "Powhatan County",
                 "51570": "Colonial Heights", "51670": "Hopewell", "51730": "Petersburg", "51053": "Dinwiddie County", "51149": "Prince George County", "51183": "Sussex County", "51119": "Middlesex County", "51103": "Lancaster County",
                 "51033": "Caroline County", "51097": "King and Queen County", "51101": "King William County", "51127": "New Kent County", "51009": "Amelia County", "51007": "Amelia"}

def _wmean(feats, key, wkey="pop_2020"):
    num = den = 0.0
    for f in feats:
        v = f.props.get(key); w = f.props.get(wkey) or 0
        if v is None or v < 0 or not w: continue
        num += v * w; den += w
    return round(num / den, 3) if den else None, den

def present_population(ctx: ExecContext):
    tr = ctx.vars["tracts"]; sel = [str(x) for x in ctx.params["localities"]]; metric = ctx.params["choropleth"]
    by = defaultdict(list)
    for f in tr.feats: by[(f.props.get("state") or "") + (f.props.get("county") or "")].append(f)
    rows = []
    for fips in sel:
        fs = by.get(fips, []);
        if not fs: continue
        pop = sum(f.props.get("pop_2020") or 0 for f in fs); land = sum(f.props.get("land_area_km2") or 0 for f in fs)
        svi, svi_cov = _wmean(fs, "svi_rpl_themes"); a65, _ = _wmean(fs, "svi_ep_age65"); pov, _ = _wmean(fs, "svi_ep_pov150")
        rep = max(fs, key=lambda f: f.props.get("pop_2020") or 0).id
        rows.append({"locality": HR_LOCALITIES.get(fips, fips), "fips": fips, "rep_tract": rep, "tracts": len(fs), "pop_2020": pop, "land_km2": round(land, 1), "density": round(pop / land, 1) if land else None, "svi": svi,
                     "pct65": round(a65, 1) if a65 is not None else None, "pov150": round(pov, 1) if pov is not None else None, "_id": rep})
    rows.sort(key=lambda r: -r["pop_2020"])
    c1 = ctx.calc("Locality aggregation", "Sum of 2020 tract populations and land areas by county-equivalent (tract FIPS prefix); density = population / land km² (water excluded). SVI/%65+/%<150% poverty are tract values averaged weighted by 2020 population (tracts without values skipped).",
                  {"localities": sel}, {"tracts": len(tr)}, {"rows": len(rows)})
    e = ctx.ev(f"2020 decennial tract counts (P.L. 94-171) for {len(tr)} Hampton Roads-area tracts", "census_tigerweb_2020", kind="dataset", state="historical", url="https://tigerweb.geo.census.gov/")
    e2 = ctx.ev("CDC/ATSDR SVI 2022 tract percentile ranks and ACS 2018-2022 5-year percentages", "cdc_svi_2022", kind="dataset", state="historical", url="https://www.atsdr.cdc.gov/place-health/php/svi/")
    tot = sum(r["pop_2020"] for r in rows)
    ctx.metric("pop_total", "Population of selected localities (2020)", tot, "people", "Decennial census count (not ACS)", calc=c1, evidence=[e])
    if rows:
        top = max(rows, key=lambda r: r["density"] or 0); ctx.metric("densest", "Densest selected locality", top["locality"], "", f"{top['density']:,} people/km² land", calc=c1)
        v = [r for r in rows if r["svi"] is not None]
        if v: hi = max(v, key=lambda r: r["svi"]); ctx.metric("highest_svi", "Highest mean SVI percentile", hi["locality"], "", f"{hi['svi']} (0–1; population-weighted over tracts)", calc=c1, evidence=[e2])
    ctx.tables.append(Table(id="localities", title="Locality comparison", columns=[{"key": "locality", "label": "Locality"}, {"key": "pop_2020", "label": "Pop. 2020"}, {"key": "land_km2", "label": "Land (km²)"}, {"key": "density", "label": "Density (/km²)"},
                           {"key": "svi", "label": "Mean SVI (0–1)"}, {"key": "pct65", "label": "% 65+ (ACS)"}, {"key": "pov150", "label": "% <150% poverty (ACS)"}, {"key": "tracts", "label": "Tracts"}], rows=rows, row_geometry_layer="tracts",
                           note="Clicking a row selects that locality's most populous tract on the map. Pop. = 2020 decennial count. % columns are ACS 2018–2022 5-year tract estimates averaged weighted by population; they carry margins of error not shown here."))
    ctx.charts.append(Chart(id="density", title="Population density (people per km² of land)", type="hbar", categories=[r["locality"] for r in rows][::-1], series=[{"name": "density", "data": [r["density"] for r in rows][::-1]}], y_label="people/km²"))
    ctx.charts.append(Chart(id="pop", title="Population (2020 census)", type="hbar", categories=[r["locality"] for r in rows][::-1], series=[{"name": "population", "data": [r["pop_2020"] for r in rows][::-1]}]))
    cmp = ctx.params.get("compare") or []
    if len(cmp) == 2:
        a = next((r for r in rows if r["fips"] == cmp[0]), None); b = next((r for r in rows if r["fips"] == cmp[1]), None)
        if a and b:
            ctx.metric("compare", f"{a['locality']} vs {b['locality']}: density ratio", round(a["density"] / b["density"], 2) if a["density"] and b["density"] else None, "×", f"{a['density']:,}/km² vs {b['density']:,}/km²", calc=c1)
    sel_set = set(sel)
    sub = _derive(tr, "sel", [f for f in tr.feats if (f.props.get("state") or "") + (f.props.get("county") or "") in sel_set])
    stops = {"density": [[0, "#0a4a46"], [800, "#00827c"], [2500, "#cbfffc"], [6000, "#fad1ff"]], "svi": [[0, "#0a4a46"], [0.5, "#00827c"], [0.75, "#e8b84a"], [1, "#f2796f"]], "pct65": [[0, "#0a4a46"], [12, "#00827c"], [22, "#cbfffc"], [35, "#fad1ff"]]}[metric]
    prop = {"density": "density_per_km2", "svi": "svi_rpl_themes", "pct65": "svi_ep_age65"}[metric]
    ctx.add_layer("tracts", f"Tracts — {metric}", sub, {"type": "fill", "colorBy": {"property": prop, "stops": stops, "default": "#2a3f3e"}, "fillOpacity": 0.6, "lineWidth": 0.4}, drop=("centroid",), opacity=0.8,
                  legend=[{"label": str(s[0]), "color": s[1]} for s in stops])
    ctx.limitations += ["2020 decennial counts are not ACS estimates; ACS-derived percentages (SVI inputs) have margins of error and tract-level differences may not be significant.", "Census tracts (~4,000 people) are the finest geography used; block-group or block detail is not shown.",
                        "Density uses land area (ALAND); tracts that include large water bodies still use land only."]
    ctx.methodology += ["Load 2020 census tracts joined to CDC SVI 2022.", "Group by county FIPS prefix; sum population and land area; compute density.", "Weighted means for percentile and percentage fields (weights = 2020 population)."]
    ctx.investigate = [{"type": "tract", "id": r["rep_tract"], "label": f"{r['locality']} (most populous tract)", "source_id": "census_tigerweb_2020"} for r in rows[:6]]
    return {"bbox": _bounds_of(sub) or None}


# =============================================================== 6. electoral geography
def present_electoral(ctx: ExecContext):
    from .. import packs
    vtd, cd, cty = ctx.vars["vtd"], ctx.vars["cd"], ctx.vars["counties"]
    status = packs.load_json("electoral", "results_status.json")
    cdg = [(f, f.geom) for f in cd.feats if f.geom]
    asg = {}; split = 0; pop_by_cd = defaultdict(int); n_by_cd = Counter(); straddle = []
    for v in vtd.feats:
        if v.geom is None: continue
        rp = v.geom.representative_point(); chosen = None; fracs = {}
        for f, g in cdg:
            if g.intersects(v.geom):
                fr = g.intersection(v.geom).area / v.geom.area if v.geom.area else 0
                if fr > 0.001: fracs[f.props.get("CD118FP") or f.id] = fr
            if g.contains(rp): chosen = f.props.get("CD118FP") or f.id
        asg[v.id] = chosen
        if chosen: n_by_cd[chosen] += 1; pop_by_cd[chosen] += v.props.get("pop_2020") or 0
        if len([x for x in fracs.values() if x > 0.02]) > 1: split += 1; straddle.append(v.id)
    ctyg = [(f, f.geom) for f in cty.feats if f.geom]
    match = conflict = nocounty = 0; tot = 0
    for v in vtd.feats:
        if v.geom is None: continue
        rp = v.geom.representative_point(); fips = str(v.props.get("GEOID20"))[:5]; tot += 1; found = None
        for f, g in ctyg:
            if g.contains(rp): found = str(f.props.get("GEOID")); break
        if found is None: nocounty += 1          # representative point over water / outside the generalized county polygons
        elif found == fips: match += 1
        else: conflict += 1
    pops = [v.props.get("pop_2020") or 0 for v in vtd.feats]
    c1 = ctx.calc("VTD → congressional district assignment", "Each 2020 VTD is assigned to the 118th-Congress district containing its representative point; VTDs whose area is split >2% across districts are flagged (VTDs predate the Dec-2021 Virginia plan).", {"cd_vintage": "118th Congress (2022)", "vtd_vintage": "2020 Census"}, {"vtds": len(vtd), "districts": len(cd)}, {"split_vtds": split})
    c2 = ctx.calc("VTD → county nesting check", "Representative point of each VTD tested against county polygons; GEOID20 county prefix compared with the containing county.", {}, {"vtds": tot}, {"matched": match, "conflicts": conflict, "no_containing_county_polygon": nocounty})
    e1 = ctx.ev(f"{len(vtd)} 2020 Census voting districts in the Hampton Roads box (population from P.L. 94-171)", "census_tiger2020pl_vtd", kind="dataset", state="historical", url="https://www.census.gov/programs-surveys/decennial-census/about/rdo.html")
    e2 = ctx.ev("Virginia 118th Congress district boundaries (Census cartographic boundary 1:5m)", "census_cb_cd118_2022", kind="dataset", state="historical")
    ctx.metric("vtds", "Voting districts (2020 VTDs) in view", len(vtd), "", "Census geography derived from state-submitted precincts; may not equal current precincts", evidence=[e1])
    ctx.metric("vtd_pop", "Total VTD population (2020)", sum(pops), "people", calc=c1)
    ctx.metric("vtd_median", "Median VTD population", int(statistics.median(pops)) if pops else None, "people", f"min {min(pops):,} · max {max(pops):,}", calc=c1)
    ctx.metric("nest", "VTDs nested in the expected county", f"{match}/{tot}", "", f"{conflict} conflicts; {nocounty} representative points fall outside the generalized (shoreline-clipped) county polygons, e.g. over water — not counted as matches", calc=c2)
    ctx.metric("split", "VTDs split across congressional districts", split, "", "2020 VTDs vs 2022 district lines — misalignment from different vintages", calc=c1, evidence=[e2])
    ctx.tables.append(Table(id="cds", title="Congressional districts touching the area (VTD assignment by representative point)", columns=[{"key": "district", "label": "District (118th)"}, {"key": "vtds", "label": "VTDs"}, {"key": "pop", "label": "VTD population"}],
                            rows=[{"district": f"VA-{int(k):02d}", "vtds": n_by_cd[k], "pop": pop_by_cd[k]} for k in sorted(n_by_cd)], note="Assignment is by representative point; split VTDs are flagged separately, not apportioned."))
    ctx.charts.append(Chart(id="vtd_pop_hist", title="Distribution of VTD population (2020)", type="bar", categories=["<1k", "1–2k", "2–3k", "3–4k", "4–6k", "6k+"], series=[{"name": "VTDs", "data": [sum(1 for p in pops if lo <= p < hi) for lo, hi in [(0, 1000), (1000, 2000), (2000, 3000), (3000, 4000), (4000, 6000), (6000, 1e9)]]}]))
    for v in vtd.feats: v.props["cd"] = asg.get(v.id); v.props["split"] = v.id in straddle
    vfs = _derive(vtd, "vtd", vtd.feats)
    ctx.add_layer("vtd", "2020 voting districts (VTD)", vfs, {"type": "fill", "colorBy": {"property": "pop_2020", "stops": [[0, "#0a4a46"], [2000, "#00827c"], [4000, "#cbfffc"], [8000, "#fad1ff"]], "default": "#2a3f3e"}, "fillOpacity": 0.4, "lineWidth": 0.4}, drop=("COUNTYFP20",), opacity=0.7)
    ctx.add_layer("cd118", "Congressional districts (118th, 2022)", cd, {"type": "fill", "colorBy": {"property": "CD118FP", "map": {"01": "#cbfffc", "02": "#fad1ff", "03": "#5fd6c7", "04": "#e8b84a", "05": "#8fa09e", "07": "#f2796f"}, "default": "#8fa09e"}, "fillOpacity": 0.06, "lineWidth": 2.2})
    ctx.add_layer("counties", "Counties / independent cities", cty, {"type": "fill", "color": "#ffffff", "fillOpacity": 0.0, "lineWidth": 0.8, "dash": True})
    # results: explicit unavailable unless imported
    avail = status["county_presidential"] == "available"
    if avail:
        res = packs.load_json("electoral", "va_county_pres_2000_2024.json"); years = sorted({r["year"] for r in res}); ctx.vars["years"] = years
        by = defaultdict(dict)
        for r in res: by[r["county_fips"]][r["year"]] = r
        sel = [y for y in (2016, 2020, 2024) if y in years]; swing = []
        for fips, ys in by.items():
            if len(sel) >= 2 and sel[0] in ys and sel[-1] in ys:
                m = lambda r: (r["dem"] - r["rep"]) / r["total_votes"] * 100 if r["total_votes"] else None
                a, b = m(ys[sel[0]]), m(ys[sel[-1]])
                if a is not None and b is not None: swing.append({"county": ys[sel[-1]]["county_name"], "fips": fips, f"margin_{sel[0]}": round(a, 1), f"margin_{sel[-1]}": round(b, 1), "swing_pts": round(b - a, 1)})
        swing.sort(key=lambda r: -abs(r["swing_pts"]))
        ctx.tables.append(Table(id="swing", title=f"County-level Democratic–Republican two-party margin change {sel[0]}→{sel[-1]} (aggregate counts, presidential)", columns=[{"key": "county", "label": "County/city"}, {"key": f"margin_{sel[0]}", "label": f"Margin {sel[0]} (pts)"}, {"key": f"margin_{sel[-1]}", "label": f"Margin {sel[-1]} (pts)"}, {"key": "swing_pts", "label": "Change (pts)"}], rows=swing[:15]))
        ctx.metric("results", "County presidential results", "available", "", "MEDSL county returns imported from data/inbox")
    else:
        ctx.degraded = {"component": "election results", "state": "unavailable", "message": "Aggregate election results are not loaded: the MIT Election Lab files need a Harvard Dataverse guestbook form, which this app never fills in for you. Boundaries, VTD population and alignment checks below are real. To enable results, download the files listed in DATA_SOURCES.md → Manual downloads into data/inbox/ and run `scripts/build_packs.py electoral`.",
                        "manual_files": status["manual_files"]}
        ctx.metric("results", "Election results", "unavailable", "", "No free, verified, uniformly licensed Virginia precinct/VTD results were found; county files need manual download.")
    ctx.limitations += ["No individual voter data is used or inferred; only public aggregate geography and counts.", "2020 VTDs are Census-derived units that do not equal today's precincts; precinct↔VTD crosswalks are not fabricated.",
                        "Virginia's congressional districts were redrawn in 2021; district numbers are not geographically comparable across the 2020/2022 boundary and no crosswalk is provided.", "Results (when imported) are county aggregates and cannot be apportioned to VTDs."]
    ctx.methodology += ["Load 2020 VTDs with P.L. 94-171 population, 118th-Congress districts and counties.", "Assign each VTD to a district by representative point; flag VTDs split by district lines.", "Verify VTD→county nesting by FIPS prefix.", "Show results only when real aggregate files are imported; otherwise mark unavailable."]
    ctx.investigate = [{"type": "region", "id": f.id, "label": f"VA-{int(f.props.get('CD118FP')):02d} (118th)", "source_id": "census_cb_cd118_2022"} for f in sorted(cd.feats, key=lambda x: x.props.get("CD118FP") or "") if f.props.get("CD118FP") in n_by_cd]
    return {"bbox": _bounds_of(vtd) or None}


# =============================================================== 7. infrastructure resilience
def present_resilience(ctx: ExecContext):
    from .. import packs
    sf, tr, hosp, apt = ctx.vars["sfha"], ctx.vars["tracts"], ctx.vars["hosp"], ctx.vars["apt"]
    A, B = [str(x) for x in ctx.params["areas"]]; thr = ctx.params["svi_threshold"]
    zone = unary_union([f.geom for f in sf.feats if f.geom is not None]) if sf.feats else None
    nfbox = box(*packs.manifest("resilience")["region_bbox"])
    rows = []; layers_extra = {}
    for fips in (A, B):
        tf = [f for f in tr.feats if (f.props.get("state") or "") + (f.props.get("county") or "") == fips and f.geom is not None]
        units = [(f.geom, f.props.get("pop_2020") or 0, f.props) for f in tf]; pop = sum(u[1] for u in units)
        cov = sum(f.geom.intersection(nfbox).area for f in tf) / sum(f.geom.area for f in tf) if tf else 0
        pe = E.population_in(zone, units, "area_weighted") if zone is not None and units else None
        hv = [(f.geom, f.props.get("pop_2020") or 0, f.props) for f in tf if (f.props.get("svi_rpl_themes") or -1) >= thr]
        hpe = E.population_in(zone, hv, "area_weighted") if zone is not None and hv else None
        hs = [h for h in hosp.feats if h.geom is not None and any(f.geom.contains(h.geom) for f in tf)]
        hs_in = [h for h in hs if zone is not None and zone.intersects(h.geom)]
        rows.append({"area": HR_LOCALITIES.get(fips, fips), "fips": fips, "pop": pop, "pop_sfha": pe.estimate if pe else None, "range": f"{pe.lower:,}–{pe.upper:,}" if pe else "—", "pct": round(100 * pe.estimate / pop, 1) if pe and pop else None,
                     "hv_pop": hpe.estimate if hpe else 0, "hospitals": len(hs), "hospitals_in_sfha": len(hs_in), "coverage": f"{cov*100:.0f}%", "_id": max(tf, key=lambda f: f.props.get("pop_2020") or 0).id if tf else fips, "_cov": cov})
        if cov < 0.995: ctx.warnings.append(f"{HR_LOCALITIES.get(fips, fips)}: only {cov*100:.0f}% of tract area lies inside the flood-zone data extent; exposure is a lower bound.")
    c = ctx.calc("SFHA population exposure", "Population of each area's tracts inside FEMA Special Flood Hazard Areas (SFHA_TF = T), area-weighted in an equal-area CRS; bounds = tracts fully inside / any overlap. Hospitals counted by polygon intersection of their geocoded point.",
                 {"areas": [A, B], "svi_threshold": thr}, {"sfha_polygons": len(sf), "tracts": len(tr)}, {"rows": len(rows)})
    e1 = ctx.ev(f"{len(sf)} FEMA NFHL SFHA polygons (effective maps) in the study extent", "fema_nfhl", kind="dataset", state="historical", url="https://www.fema.gov/flood-maps/national-flood-hazard-layer")
    dec = packs.load_json("resilience", "declarations_va.json")
    e2 = ctx.ev(f"{len(dec)} OpenFEMA disaster declaration records for Virginia since 2015", "openfema_declarations", kind="dataset", state="historical", url="https://www.fema.gov/about/openfema/data-sets")
    for r in rows:
        ctx.metric(f"pct_{r['fips']}", f"{r['area']}: population inside SFHA", r["pop_sfha"], "people", f"{r['pct']}% of {r['pop']:,}; range {r['range']}", calc=c, evidence=[e1], bounds=None)
        ctx.metric(f"hv_{r['fips']}", f"{r['area']}: in high-vulnerability tracts (SVI ≥ {thr}) inside SFHA", r["hv_pop"], "people", calc=c)
    ctx.tables.append(Table(id="compare", title="Flood-hazard exposure: area comparison", columns=[{"key": "area", "label": "Area"}, {"key": "pop", "label": "Pop. 2020"}, {"key": "pop_sfha", "label": "In SFHA (est.)"}, {"key": "pct", "label": "% in SFHA"}, {"key": "range", "label": "Range"},
                           {"key": "hv_pop", "label": f"High-SVI in SFHA"}, {"key": "hospitals", "label": "Hospitals"}, {"key": "hospitals_in_sfha", "label": "Hospitals touching SFHA"}, {"key": "coverage", "label": "Flood-data coverage"}], rows=rows, row_geometry_layer="tracts",
                           note="Clicking a row selects that area's most populous tract. SFHA = the 1%-annual-chance (100-year) floodplain on effective FEMA maps. Not a prediction of flooding."))
    ctx.charts.append(Chart(id="compare", title="Share of population inside the SFHA", type="bar", categories=[r["area"] for r in rows], series=[{"name": "% of population", "data": [r["pct"] for r in rows]}], y_label="%"))
    by_year = Counter(); by_type = Counter()
    seen = set()
    for d in dec:
        k = d["disasterNumber"]
        if k in seen: continue
        seen.add(k); by_year[(d.get("declared_at") or "")[:4]] += 1; by_type[d.get("incidentType")] += 1
    yrs = sorted(by_year)
    ctx.charts.append(Chart(id="decl", title="Virginia disaster declarations by year (unique events)", type="bar", categories=yrs, series=[{"name": "declarations", "data": [by_year[y] for y in yrs]}]))
    ctx.metric("declarations", "Virginia federal declarations since 2015 (unique)", len(seen), "", "County designations vary per declaration", evidence=[e2])
    ctx.metric("broadband", "Broadband / energy overlays", "unavailable", "", "FCC BDC and EIA require free credentials; not enabled — no estimates shown")
    ctx.degraded = {"component": "broadband & energy", "state": "unavailable", "message": "FCC National Broadband Map downloads and the EIA API need free registration/keys. They are isolated behind provider adapters and not enabled; this scenario screens flood hazard, vulnerability and facilities only."}
    tf_all = _derive(tr, "tr_sel", [f for f in tr.feats if (f.props.get("state") or "") + (f.props.get("county") or "") in (A, B)])
    ctx.add_layer("tracts", "Tracts — SVI overall percentile", tf_all, {"type": "fill", "colorBy": {"property": "svi_rpl_themes", "stops": [[0, "#0a4a46"], [0.5, "#00827c"], [0.75, "#e8b84a"], [1, "#f2796f"]], "default": "#2a3f3e"}, "fillOpacity": 0.4, "lineWidth": 0.4}, drop=("centroid",), opacity=0.7)
    ctx.add_layer("sfha", "FEMA flood zones (SFHA)", sf, {"type": "fill", "color": "#5fa8ff", "fillOpacity": 0.45, "lineWidth": 0.3}, drop=(), legend=[{"label": "SFHA (1%-annual-chance)", "color": "#5fa8ff"}], note="Regulatory mapped hazard (effective maps), simplified ~30 m. Not an observed or forecast flood.")
    ctx.add_layer("hospitals", "Hospitals (CMS, geocoded)", hosp, {"type": "symbol", "glyph": "H", "color": OK})
    ctx.add_layer("airports", "Airports", apt, {"type": "circle", "color": AQUA, "radius": 5, "stroke": "#ffffff"})
    ctx.limitations += ["FEMA flood zones are regulatory maps (effective vintage varies); they omit unmapped communities and do not represent pluvial flooding or sea-level rise.", "Population uses 2020 tract counts and an area-weighted assumption of uniform density; the range shows the bounds.",
                        "Facility presence in a zone does not mean flooding or operational loss. Broadband and energy overlays are intentionally unavailable without credentials."]
    ctx.methodology += ["Load FEMA SFHA polygons, tracts+SVI, hospitals and airports.", "For each area, area-weight tract population inside the SFHA (equal-area CRS); apply the SVI threshold for the vulnerability overlay.", "Count hospitals whose geocoded point touches the SFHA; report data-coverage percentage."]
    ctx.investigate = [{"type": "tract", "id": r["_id"], "label": f"{r['area']} (most populous tract)", "source_id": "census_tigerweb_2020"} for r in rows] + [{"type": "hospital", "id": h.id, "label": h.props.get("facility_name"), "source_id": "cms_hospitals"} for h in hosp.feats[:6]]
    return {"bbox": (-76.5, 36.52, -75.85, 37.1)}
