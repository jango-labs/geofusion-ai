"""Map layers for the domain workspaces (Population, Electoral Geography, Infrastructure). Everything here is read from the shipped, provenance-recorded data packs;
nothing is estimated or substituted. Each layer states its source, vintage and *geographic resolution*; categories with no legitimately sourced data are listed as unavailable
with the reason — they are never replaced by something unrelated."""
from __future__ import annotations
import json
from functools import lru_cache
from shapely.geometry import mapping, shape
from shapely.ops import unary_union
from shapely.validation import make_valid
from . import packs

# sequential teal → aqua → pink ramp built from the design tokens (--kelp … --aqua, --pink)
RAMP = ["#0b4a45", "#13766d", "#2fb3a3", "#8be3d4", "#cbfffc", "#fad1ff"]
SEV_GREY = "#8fa09e"


def _stops(vals: list[float]) -> list[list]:
    return [[v, RAMP[i]] for i, v in enumerate(vals)]


MEASURES = {
    "population": [
        {"key": "density_per_km2", "label": "Population density", "unit": "people / km² (land area)", "stops": _stops([0, 250, 1000, 2500, 5000, 8000]), "fmt": "int", "note": "2020 decennial count ÷ land area, per census tract"},
        {"key": "pop_2020", "label": "Total population", "unit": "people", "stops": _stops([0, 2000, 4000, 6000, 9000, 14000]), "fmt": "int", "note": "2020 decennial census (P.L. 94-171), per census tract"},
        {"key": "housing_units_2020", "label": "Housing units", "unit": "units", "stops": _stops([0, 800, 1600, 2400, 3500, 5500]), "fmt": "int", "note": "2020 decennial census, per census tract"},
        {"key": "svi_rpl_themes", "label": "Social Vulnerability Index (overall percentile)", "unit": "percentile rank 0–1", "stops": _stops([0, 0.2, 0.4, 0.6, 0.8, 0.95]), "fmt": "pct01", "note": "CDC/ATSDR SVI 2022 (ACS 2018–2022 estimates), tract level; higher = more vulnerable relative to US tracts"},
        {"key": "svi_ep_age65", "label": "Residents aged 65+", "unit": "% (ACS estimate)", "stops": _stops([0, 8, 14, 20, 28, 40]), "fmt": "pct", "note": "ACS 2018–2022 five-year estimate (carries a margin of error), tract level"},
        {"key": "svi_ep_pov150", "label": "Below 150 % of poverty line", "unit": "% (ACS estimate)", "stops": _stops([0, 8, 16, 24, 34, 50]), "fmt": "pct", "note": "ACS 2018–2022 five-year estimate (carries a margin of error), tract level"},
        {"key": "svi_ep_noveh", "label": "Households without a vehicle", "unit": "% (ACS estimate)", "stops": _stops([0, 3, 7, 12, 20, 35]), "fmt": "pct", "note": "ACS 2018–2022 five-year estimate (carries a margin of error), tract level"},
        {"key": "svi_ep_disabl", "label": "Civilians with a disability", "unit": "% (ACS estimate)", "stops": _stops([0, 7, 11, 15, 20, 30]), "fmt": "pct", "note": "ACS 2018–2022 five-year estimate (carries a margin of error), tract level"},
    ],
    "electoral": [
        {"key": "pop_2020", "label": "Total population", "unit": "people", "stops": _stops([0, 1500, 3000, 4500, 6500, 10000]), "fmt": "int", "note": "2020 decennial census (P.L. 94-171 table P1) per voting district"},
        {"key": "vap_2020", "label": "Voting-age population (18+)", "unit": "people aged 18+", "stops": _stops([0, 1200, 2400, 3600, 5000, 8000]), "fmt": "int", "note": "2020 decennial census (P.L. 94-171 table P3) per voting district. A population count — not registered voters, turnout or any election result."},
        {"key": "vap_share", "label": "Voting-age share of population", "unit": "% of residents aged 18+", "stops": _stops([0, 60, 70, 76, 82, 92]), "fmt": "pct", "note": "VAP ÷ total population, per voting district"},
        {"key": "density_per_km2", "label": "Population density", "unit": "people / km² (land)", "stops": _stops([0, 100, 500, 1500, 3000, 6000]), "fmt": "int", "note": "2020 population ÷ land area (ALAND20), per voting district"},
    ],
}
CD_PALETTE = ["#5fd6c7", "#a8ecff", "#fad1ff", "#e8b84a", "#cbfffc", "#00827c", "#8be3d4", "#f2a6ff", "#7dc4e8", "#c9e265", "#ffb199"]


def _meta(pack: str, fname: str) -> dict:
    m = packs.file_meta(pack, fname) or {}
    return {"source_id": m.get("source_id", pack), "source_url": m.get("source_url", ""), "license": m.get("license", ""), "attribution": m.get("attribution", ""), "state": m.get("state", "historical"),
            "as_of": m.get("as_of", ""), "retrieved_at": m.get("retrieved_at"), "note": m.get("note", "")}


def _feats(pack: str, fname: str, keep: list[str], idkey: str | None, label, simplify: float | None = None, derive=None) -> list[dict]:
    fc = packs.load_json(pack, fname); out = []
    for i, f in enumerate(fc["features"]):
        if not f.get("geometry"): continue
        p = f["properties"]; props = {k: p.get(k) for k in keep}
        if derive: props.update(derive(p))
        props["_id"] = str(p.get(idkey) if idkey and p.get(idkey) is not None else f"{pack}:{fname}:{i}"); props["_label"] = label(p)
        g = f["geometry"]
        if g["type"] in ("Polygon", "MultiPolygon"):
            sh = shape(g)
            if simplify: sh = sh.simplify(simplify, preserve_topology=True)
            if not sh.is_valid:                       # self-intersections from the source/simplification: repair, keep only polygonal parts
                sh = make_valid(sh)
                if sh.geom_type == "GeometryCollection": sh = unary_union([x for x in sh.geoms if x.geom_type in ("Polygon", "MultiPolygon")])
            if sh.is_empty or sh.geom_type not in ("Polygon", "MultiPolygon"): continue      # degenerate sliver (no area): dropped, not drawn as a line
            g = mapping(sh)
        out.append({"type": "Feature", "geometry": g, "properties": props})
    return out


def _bounds(feats: list[dict]) -> list[float] | None:
    xs, ys = [], []
    def walk(c):
        if isinstance(c[0], (int, float)): xs.append(c[0]); ys.append(c[1])
        else:
            for i in c: walk(i)
    for f in feats: walk(f["geometry"]["coordinates"])
    return [min(xs), min(ys), max(xs), max(ys)] if xs else None


def layer(id: str, title: str, feats: list[dict], style: dict, meta: dict, *, group: str, resolution: str, legend: list | None = None, visible: bool = True, opacity: float = 0.85, note: str = "", extra_note: str = "",
          kind: str = "polygon", region: str = "", **kw) -> dict:
    n = " ".join(x for x in (meta.get("note"), note, extra_note) if x)
    return {"id": id, "title": title, "geojson": {"type": "FeatureCollection", "features": feats}, "geometry_type": kind, "style": style, "state": meta["state"], "source_id": meta["source_id"], "count": len(feats),
            "attribution": meta["attribution"], "observed_range": "", "note": n, "legend": legend or [], "default_visible": visible, "opacity": opacity, "group": group, "resolution": resolution, "license": meta["license"],
            "source_url": meta["source_url"], "as_of": meta["as_of"], "retrieved_at": meta["retrieved_at"], "bbox": _bounds(feats), "region": region, **kw}


def tip(title_key: str, fields: list[tuple[str, str, str]]) -> dict:
    return {"title": title_key, "fields": [{"k": k, "label": lb, "fmt": f} for k, lb, f in fields]}


# ------------------------------------------------------------------ population
@lru_cache(maxsize=4)
def population() -> dict:
    tm, cm = _meta("population", "hr_tracts.geojson"), _meta("electoral", "va_counties.geojson")
    keep = ["geoid", "name", "county", "pop_2020", "housing_units_2020", "land_area_km2", "density_per_km2", "svi_rpl_themes", "svi_ep_age65", "svi_ep_pov150", "svi_ep_noveh", "svi_ep_disabl"]
    tracts = _feats("population", "hr_tracts.geojson", keep, "geoid", lambda p: f"{p['name']} (tract {p['geoid']})")
    d = MEASURES["population"][0]
    cnt = _feats("electoral", "va_counties.geojson", ["GEOID", "NAME", "NAMELSAD"], "GEOID", lambda p: p["NAMELSAD"])
    box = _bounds(tracts)
    cnt = [f for f in cnt if _inter(f, box)]                      # counties that touch the tract coverage area (context only)
    hosp = _hospitals(); hosp_in = [f for f in hosp if box[0] <= f["geometry"]["coordinates"][0] <= box[2] and box[1] <= f["geometry"]["coordinates"][1] <= box[3]]
    layers = [
        layer("tracts", "Census tracts — choropleth", tracts, {"type": "fill", "colorBy": {"property": d["key"], "stops": d["stops"], "default": "#4a5a58"}, "fillOpacity": 0.78, "lineWidth": 0.5,
                                                              "tooltip": tip("_label", [("pop_2020", "Population (2020)", "int"), ("density_per_km2", "Density /km²", "int"), ("housing_units_2020", "Housing units", "int"), ("svi_rpl_themes", "SVI percentile", "pct01")])},
              tm, group="Demographics", resolution="Census tract (2020 geography)", note="Hampton Roads / Chesapeake study area only — tracts outside it are not loaded. Block-group and block geometry are not in the data packs.", region="Hampton Roads, VA"),
        layer("counties", "County & independent-city boundaries (context)", cnt, {"type": "line", "color": "#cbfffc", "lineWidth": 1.2, "tooltip": tip("_label", [])}, cm, group="Boundaries", resolution="County / independent city (boundaries only)",
              note="Boundaries only. No county statistics are shown or inferred here: the tract data cover part of the study area, so county totals would be misleading.", visible=True, kind="polygon", region="Virginia"),
        layer("hospitals", "Hospitals (CMS, geocoded) — context", hosp_in, _hospital_style(), _meta("population", "hr_hospitals.geojson"), group="Facilities", resolution="Point (address-geocoded)", visible=False, kind="point", opacity=1, region="Hampton Roads, VA"),
    ]
    return {"domain": "population", "layers": layers, "measures": MEASURES["population"], "measure_layer": "tracts", "default_measure": "density_per_km2", "bbox": box, "home_bbox": box, "unavailable": [
        {"category": "Block-group / block geography", "reason": "Not in the shipped packs (tract is the finest geography loaded); the Census Data API needs a free key for finer ACS tables.", "how": "optional free Census API key (api.census.gov/data/key_signup.html)"},
        {"category": "Statistics outside the Hampton Roads study area", "reason": "Only the study-area tracts are packaged; nothing outside is estimated.", "how": "run scripts/build_packs.py population for another region"}],
        "summary": {"tracts": len(tracts), "counties": len(cnt), "population_total": sum(f["properties"]["pop_2020"] or 0 for f in tracts)}}


def _inter(f: dict, box: list[float]) -> bool:
    b = _bounds([f]); return bool(b and not (b[2] < box[0] or b[0] > box[2] or b[3] < box[1] or b[1] > box[3]))


# ------------------------------------------------------------------ electoral geography
@lru_cache(maxsize=4)
def electoral() -> dict:
    vm, cdm, com = _meta("electoral", "hr_vtd20.geojson"), _meta("electoral", "va_cd118.geojson"), _meta("electoral", "va_counties.geojson")
    vap = packs.load_json("electoral", "hr_vtd20_vap.json")["by_geoid20"]; vapm = _meta("electoral", "hr_vtd20_vap.json")
    def derive(p):
        pop, v, la = p.get("pop_2020"), vap.get(p["GEOID20"]), p.get("ALAND20")
        return {"vap_2020": v, "vap_share": round(100 * v / pop, 1) if pop and v is not None else None, "density_per_km2": round(pop / (la / 1e6), 1) if pop is not None and la else None, "land_km2": round(la / 1e6, 2) if la else None}
    vtd = _feats("electoral", "hr_vtd20.geojson", ["GEOID20", "COUNTYFP20", "VTDST20", "NAME20", "vtd_name", "pop_2020", "ALAND20"], "GEOID20", lambda p: f"{p.get('vtd_name') or p['NAME20']} ({p['GEOID20']})", derive=derive)
    cds = _feats("electoral", "va_cd118.geojson", ["GEOID", "NAMELSAD", "CD118FP"], "GEOID", lambda p: p["NAMELSAD"])
    cnt = _feats("electoral", "va_counties.geojson", ["GEOID", "NAME", "NAMELSAD"], "GEOID", lambda p: p["NAMELSAD"])
    cmap = {f["properties"]["CD118FP"]: CD_PALETTE[i % len(CD_PALETTE)] for i, f in enumerate(sorted(cds, key=lambda x: x["properties"]["CD118FP"]))}
    legend_cd = [{"label": f"District {int(k)}", "color": c} for k, c in cmap.items()]
    d = MEASURES["electoral"][1]
    res = json.loads((packs.pack_dir("electoral") / "results_status.json").read_text()) if (packs.pack_dir("electoral") / "results_status.json").exists() else {}
    vm2 = dict(vm); vm2["attribution"] = vm["attribution"] + " · VAP: " + vapm["attribution"]
    layers = [
        layer("cd118", "Congressional districts — 118th Congress (2022–2024 elections)", cds, {"type": "fill", "colorBy": {"property": "CD118FP", "map": cmap, "default": SEV_GREY}, "fillOpacity": 0.22, "lineWidth": 1.8,
                                                                                         "tooltip": tip("_label", [("CD118FP", "District number", "text")])}, cdm, group="Districts", resolution="Congressional district (boundaries only)", legend=legend_cd, region="Virginia (statewide)",
              note="Boundaries only — no election results."),
        layer("counties", "Counties & independent cities", cnt, {"type": "line", "color": "#ffffff", "lineWidth": 0.9, "tooltip": tip("_label", [("GEOID", "FIPS", "text")])}, com, group="Boundaries", resolution="County / independent city (boundaries only)", visible=True, region="Virginia (statewide)"),
        layer("vtd", "Voting districts (VTDs) — choropleth", vtd, {"type": "fill", "colorBy": {"property": d["key"], "stops": d["stops"], "default": SEV_GREY}, "fillOpacity": 0.72, "lineWidth": 0.6,
                                                                "tooltip": tip("_label", [("pop_2020", "Population (2020)", "int"), ("vap_2020", "Voting-age pop. (18+)", "int"), ("vap_share", "18+ share", "pct"), ("density_per_km2", "Density /km²", "int")])}, vm2,
              group="Districts", resolution="2020 Census voting district (VTD)", region="Hampton Roads, VA",
              note="A VTD is the Census Bureau's geography derived from state-submitted precincts; it is not guaranteed to match current precinct lines. Populations are Census counts, not voters."),
    ]
    return {"domain": "electoral", "layers": layers, "measures": MEASURES["electoral"], "measure_layer": "vtd", "default_measure": "vap_2020", "bbox": _bounds(vtd), "home_bbox": _bounds(vtd), "unavailable": [
        {"category": "Election results (county presidential, U.S. House)", "reason": res.get("reason") or "Not loaded. No results, party or voter behaviour are shown or inferred anywhere on this page.", "how": "Download the two MEDSL files from Harvard Dataverse (guestbook form) into data/inbox/ — see DATA_SOURCES.md"},
        {"category": "Precinct boundaries", "reason": "No uniformly licensed Virginia precinct shapefile is packaged. 2020 VTDs (a Census geography) are shown instead and labelled as such.", "how": "—"},
        {"category": "Voting-age population outside Hampton Roads", "reason": "VTD geometry and VAP are packaged for the study area only.", "how": "run the electoral pack build for a wider bbox"}],
        "summary": {"voting_districts": len(vtd), "congressional_districts": len(cds), "counties": len(cnt), "vap_total": sum(f["properties"]["vap_2020"] or 0 for f in vtd), "population_total": sum(f["properties"]["pop_2020"] or 0 for f in vtd)}}


# ------------------------------------------------------------------ infrastructure
HOSP_SRC = [("population", "hr_hospitals.geojson", "Hampton Roads, VA"), ("quake", "eq_hospitals.geojson", "San Francisco Bay Area, CA"), ("wildfire", "wf_hospitals.geojson", "Northern California")]
AP_SRC = [("population", "hr_airports.geojson", "Hampton Roads, VA"), ("quake", "eq_airports.geojson", "San Francisco Bay Area, CA"), ("wildfire", "wf_airports.geojson", "Northern California")]
HOSP_TIP = tip("_label", [("hospital_type", "Type", "text"), ("emergency_services", "Emergency services", "text"), ("hospital_overall_rating", "CMS rating (1–5)", "text"), ("citytown", "City", "text")])


def _hospital_style() -> dict:
    return {"type": "symbol", "cluster": True, "color": "#5fd6c7", "tooltip": HOSP_TIP}


def _hospitals() -> list[dict]:
    seen, out = set(), []
    for pack, f, region in HOSP_SRC:
        for ft in _feats(pack, f, ["facility_id", "facility_name", "address", "citytown", "state", "zip_code", "countyparish", "hospital_type", "hospital_ownership", "emergency_services", "hospital_overall_rating", "geocode_match", "matched_address"],
                         "facility_id", lambda p: p["facility_name"].title()):
            if ft["properties"]["facility_id"] in seen: continue
            seen.add(ft["properties"]["facility_id"]); ft["properties"]["_region"] = region; ft["properties"]["_pack"] = pack; out.append(ft)
    return out


@lru_cache(maxsize=4)
def infrastructure() -> dict:
    hosp = _hospitals(); hm = _meta("population", "hr_hospitals.geojson")
    hm = dict(hm); hm["attribution"] = "CMS Hospital General Information, geocoded with the Census Geocoder (hospital positions come from the street address; unmatched facilities are absent)"
    aps = []; seen = set()
    for pack, f, region in AP_SRC:
        for ft in _feats(pack, f, ["ident", "name", "type", "municipality", "iata", "scheduled_service"], "ident", lambda p: f"{p['name']} ({p['ident']})"):
            if ft["properties"]["ident"] in seen: continue
            seen.add(ft["properties"]["ident"]); ft["properties"]["_region"] = region; aps.append(ft)
    am = _meta("population", "hr_airports.geojson")
    zone_color = {"AE": "#e8b84a", "VE": "#f2796f", "A": "#fad1ff", "AO": "#a8ecff", "AH": "#5fd6c7", "X": "#8be3d4"}
    flood = _feats("resilience", "nfhl_core.geojson", ["zone", "sfha", "static_bfe_ft", "dfirm_id"], None, lambda p: f"FEMA flood zone {p['zone']}" + (" (0.2 % annual chance)" if p["zone"] == "X" else " (Special Flood Hazard Area)"), simplify=0.0002)
    fm = _meta("resilience", "nfhl_core.geojson")
    mmi = _feats("quake", "shakemap_mmi.geojson", ["value", "units", "color"], None, lambda p: f"ShakeMap MMI {p['value']} (modelled)")
    mm = _meta("quake", "shakemap_mmi.geojson")
    main = _feats("quake", "mainshock.geojson", ["mag", "place", "time", "depth_km"] if False else [], None, lambda p: f"M6.02 South Napa mainshock (2014-08-24)")
    km = _meta("quake", "mainshock.geojson")
    layers = [
        layer("hospitals", "Hospitals (CMS, geocoded)", hosp, _hospital_style(), hm, group="Facilities", resolution="Point (address-geocoded)", kind="point", opacity=1, legend=[{"label": "hospital (clusters when zoomed out)", "color": "#5fd6c7"}],
              note="Static CMS listing — does not show current operating status, capacity or damage."),
        layer("airports", "Airports (OurAirports)", aps, {"type": "circle", "cluster": True, "color": "#a8ecff", "radius": 6, "stroke": "#011d1c", "tooltip": tip("_label", [("type", "Type", "text"), ("municipality", "Municipality", "text"), ("iata", "IATA", "text")])},
              am, group="Facilities", resolution="Point", kind="point", opacity=1, legend=[{"label": "airport", "color": "#a8ecff"}], note="Static facility record; not operational status."),
        layer("nfhl", "FEMA flood hazard zones (effective NFHL)", flood, {"type": "fill", "colorBy": {"property": "zone", "map": zone_color, "default": SEV_GREY}, "fillOpacity": 0.38, "lineWidth": 0.4, "tooltip": tip("_label", [("zone", "Zone", "text"), ("static_bfe_ft", "Base flood elevation (ft)", "text")])},
              fm, group="Hazard & exposure overlays", resolution="Flood zone polygons (Norfolk / Virginia Beach core)", visible=False, legend=[{"label": f"zone {k}", "color": v} for k, v in zone_color.items()], region="Norfolk / Virginia Beach, VA",
              note="Regulatory flood zones, not a forecast and not a flood extent for any event. Coverage: Norfolk and Virginia Beach only."),
        layer("shakemap", "USGS ShakeMap MMI contours — 2014 South Napa (modelled, historical)", mmi, {"type": "line", "colorFromProperty": "color", "lineWidth": 2.2, "tooltip": tip("_label", [])}, mm, group="Hazard & exposure overlays",
              resolution="Modelled shaking contours", visible=False, kind="line", region="San Francisco Bay Area, CA", note="A modelled ground-shaking estimate for a past earthquake — not an observation of damage."),
        layer("mainshock", "M6.02 South Napa epicentre (2014-08-24)", main, {"type": "circle", "color": "#f2796f", "radius": 8, "stroke": "#ffffff", "tooltip": tip("_label", [])}, km, group="Hazard & exposure overlays", resolution="Point (epicentre)", visible=False, kind="point", opacity=1,
              region="San Francisco Bay Area, CA"),
    ]
    regions = {r: _bounds([f for f in hosp if f["properties"]["_region"] == r]) for r in ("Hampton Roads, VA", "San Francisco Bay Area, CA", "Northern California")}
    return {"domain": "infrastructure", "layers": layers, "measures": [], "bbox": _bounds(hosp + aps), "home_bbox": regions["Hampton Roads, VA"], "regions": regions, "unavailable": [
        {"category": "Energy infrastructure (power plants, substations, lines)", "reason": "The EIA service needs a free API key that is not configured; no energy facility locations are packaged and none are estimated.", "how": "free EIA key (eia.gov/opendata) in data/runtime/secrets.json"},
        {"category": "Broadband availability", "reason": "The FCC Broadband Data Collection needs free registration that is not configured; shown as unavailable rather than estimated.", "how": "free FCC BDC credentials"},
        {"category": "Hospitals / airports outside the three packaged study areas", "reason": "Only the Hampton Roads, SF Bay Area and Northern California packs contain facility data.", "how": "run scripts/build_packs.py for another region"},
        {"category": "Current operating status of any facility", "reason": "Facility records are static listings; no live status feed is integrated.", "how": "—"}],
        "summary": {"hospitals": len(hosp), "airports": len(aps), "flood_polygons": len(flood), "shakemap_contours": len(mmi), "regions": {k: sum(1 for f in hosp if f["properties"]["_region"] == k) for k in regions}}}


BUILDERS = {"population": population, "electoral": electoral, "infrastructure": infrastructure}
