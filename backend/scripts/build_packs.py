"""Build offline data packs from real public sources. Idempotent; bounded; records provenance. Usage:
   python scripts/build_packs.py basemap [hamptonroads wildfire quake population electoral resilience cv]"""
from __future__ import annotations
import asyncio, io, json, sys, zipfile, tempfile, time
import warnings; warnings.filterwarnings('ignore')
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import geopandas as gpd
from shapely.geometry import box, mapping
from geofusion import config, http, packs
from geofusion.models import utcnow

NOW = lambda: datetime.now(timezone.utc).isoformat()
HR = (-77.25, 36.5, -75.6, 37.75)          # Hampton Roads + Chesapeake Bay mouth + James/York river basins


async def fetch_zip_gdf(url: str, name: str | None = None, ttl=90 * 86400, bbox=None) -> gpd.GeoDataFrame:
    body, _ = await http.get(url, ttl=ttl, timeout=180, max_bytes=300 * 1024 * 1024)
    d = Path(tempfile.mkdtemp(prefix="gf_zip_"))
    (d / "x.zip").write_bytes(body)
    gdf = gpd.read_file(f"zip://{d/'x.zip'}", bbox=bbox)
    return gdf.to_crs(4326)


def gdf_to_fc(gdf: gpd.GeoDataFrame, props: list[str], simplify: float | None = None, precision: int = 5) -> dict:
    g = gdf.copy()
    if simplify:
        g["geometry"] = g.geometry.simplify(simplify, preserve_topology=True)
    g = g[~g.geometry.is_empty & g.geometry.notna()]
    feats = []
    for _, r in g.iterrows():
        gj = mapping(r.geometry)
        gj = json.loads(json.dumps(gj, default=lambda o: round(o, precision)))
        feats.append({"type": "Feature", "geometry": _round(gj, precision), "properties": {p: (None if r[p] != r[p] else r[p]) for p in props}})
    return {"type": "FeatureCollection", "features": feats}


def _round(o, n):
    if isinstance(o, float): return round(o, n)
    if isinstance(o, (list, tuple)): return [_round(x, n) for x in o]
    if isinstance(o, dict): return {k: _round(v, n) for k, v in o.items()}
    return o


# ------------------------------------------------------------------ basemap
async def basemap():
    w = packs.PackWriter("basemap", "Offline basemap (Natural Earth land + Census states/counties)", None, "Public-domain vector basemap; no tiles are downloaded or redistributed.")
    r = NOW()
    land = await fetch_zip_gdf("https://naciscdn.org/naturalearth/50m/physical/ne_50m_land.zip")
    w.write_json("land.geojson", gdf_to_fc(land, [], 0.01, 3), source_id="naturalearth_land_50m", source_url="https://www.naturalearthdata.com/downloads/50m-physical-vectors/50m-land/",
                 license="Public Domain (Natural Earth)", attribution="Made with Natural Earth", retrieved_at=r, as_of="v5", state="historical", record_count=len(land))
    st = await fetch_zip_gdf("https://www2.census.gov/geo/tiger/GENZ2022/shp/cb_2022_us_state_20m.zip")
    w.write_json("states.geojson", gdf_to_fc(st, ["GEOID", "STUSPS", "NAME"], 0.005, 4), source_id="census_cb_state_2022", source_url="https://www.census.gov/geographies/mapping-files/time-series/geo/cartographic-boundary.html",
                 license="US Government work — public domain", attribution="U.S. Census Bureau cartographic boundary files 2022 (1:20m)", retrieved_at=r, as_of="2022", state="historical", record_count=len(st))
    co = await fetch_zip_gdf("https://www2.census.gov/geo/tiger/GENZ2022/shp/cb_2022_us_county_20m.zip")
    w.write_json("counties.geojson", gdf_to_fc(co, ["GEOID", "STATEFP", "NAME", "STUSPS" if "STUSPS" in co else "STATE_NAME"], 0.005, 4), source_id="census_cb_county_2022", source_url="https://www.census.gov/geographies/mapping-files/time-series/geo/cartographic-boundary.html",
                 license="US Government work — public domain", attribution="U.S. Census Bureau cartographic boundary files 2022 (1:20m)", retrieved_at=r, as_of="2022", state="historical", record_count=len(co))
    return w.close()


AIS_DAY = "2023-09-10"          # Special Marine Warnings (AKQ) over the Chesapeake Bay that day — see DATA_SOURCES.md
AIS_BBOX = (-77.3, 36.4, -74.9, 38.6)
NDBC_HIST = ["44099", "44014", "CHYV2", "SWPV2", "LWTV2", "44009"]


async def hamptonroads():
    import pandas as pd, numpy as np, gzip
    from geofusion.adapters import NWSAlerts, ADSBLol, NDBCLatest, NHCStorms
    from geofusion.adapters.aviation import bbox_to_circle
    w = packs.PackWriter("hamptonroads", "Hampton Roads / Chesapeake: aviation + maritime + marine weather", HR,
                         "Cached live snapshot (captured at build time) plus a fully historical maritime day (AIS + NDBC + IEM-archived NWS marine warnings).")
    # ---- A. cached live snapshot: weather alerts, aircraft, buoys, storms
    AV = (-81.0, 33.5, -72.5, 41.0)
    nws = await NWSAlerts().fetch_bbox(AV, areas=["VA", "NC", "MD", "DE", "SC", "WV", "PA", "NJ", "AM", "AN"], zone_cap=900)
    fc = nws.feature_collection()
    for f in fc["features"]:
        f["geometry"] = _round(f["geometry"], 4); f["properties"].pop("affected_zones", None)
    w.write_json("snapshot_nws_alerts.geojson", {**fc, "meta": {"retrieved_at": nws.retrieved_at.isoformat(), "warnings": nws.warnings, "areas": nws.raw_meta}},
                 source_id="nws_alerts", source_url="https://api.weather.gov/alerts/active", license="US Government work — public domain", attribution="NOAA National Weather Service",
                 retrieved_at=nws.retrieved_at.isoformat(), as_of=nws.retrieved_at.isoformat(), state="cached", record_count=len(fc["features"]), note="; ".join(nws.warnings))
    air = {}
    from geofusion.adapters.base import dedupe
    for (b) in [(-81.0, 33.5, -76.5, 37.2), (-78.0, 36.0, -72.5, 41.0), (-81.0, 37.0, -76.5, 41.0), (-78.5, 33.5, -72.5, 37.5)]:
        r = await ADSBLol().fetch_bbox(b)
        for o in r.observations: air[o.external_id] = o
        await asyncio.sleep(1.2)
    obs = [o for o in air.values() if AV[0] <= o.geometry["coordinates"][0] <= AV[2] and AV[1] <= o.geometry["coordinates"][1] <= AV[3]]
    ret = max((o.retrieved_at for o in obs), default=utcnow()).isoformat()
    w.write_json("snapshot_aircraft.geojson", {"type": "FeatureCollection", "features": [o.to_feature() for o in obs], "meta": {"retrieved_at": ret, "provider": "adsb.lol", "bbox": AV,
                 "note": "positions are last reported; ages in properties.position_age_s"}}, source_id="adsb_lol", source_url="https://api.adsb.lol/v2/point", license="ODbL 1.0", attribution="adsb.lol contributors",
                 retrieved_at=ret, as_of=ret, state="cached", record_count=len(obs))
    MB = (-77.5, 35.5, -73.0, 38.8)
    nd = await NDBCLatest().fetch_bbox(MB)
    w.write_json("snapshot_ndbc.geojson", {**nd.feature_collection(), "meta": {"retrieved_at": nd.retrieved_at.isoformat()}}, source_id="ndbc_latest", source_url=nd.source.url, license="US Government work — public domain",
                 attribution="NOAA NDBC", retrieved_at=nd.retrieved_at.isoformat(), as_of=nd.retrieved_at.isoformat(), state="cached", record_count=len(nd.observations))
    # ---- B. historical maritime day
    d = AIS_DAY; y, m, dd = d.split("-")
    # B1. archived marine warnings from Iowa Environmental Mesonet (VTEC archive of NWS products)
    iem = (f"https://mesonet.agron.iastate.edu/cgi-bin/request/gis/watchwarn.py?year1={y}&month1={int(m)}&day1={int(dd)}&hour1=0&minute1=0&year2={y}&month2={int(m)}&day2={int(dd)+1}&hour2=0&minute2=0&wfo[]=AKQ&phenomena[]=MA")
    smw = await fetch_zip_gdf(iem, ttl=365 * 86400)
    smw = smw[smw.PHENOM == "MA"].drop_duplicates(subset=["ISSUED", "EXPIRED", "AREA_KM2"]).copy()
    feats = []
    for _, r in smw.iterrows():
        fmt = lambda s: datetime.strptime(s, "%Y%m%d%H%M").replace(tzinfo=timezone.utc).isoformat()
        feats.append({"type": "Feature", "geometry": _round(mapping(r.geometry), 4), "properties": {"event": "Special Marine Warning", "phenom": "MA", "significance": r.SIG, "issued": fmt(r.ISSUED), "expires": fmt(r.EXPIRED),
                      "wfo": r.WFO, "area_km2": round(r.AREA_KM2, 1), "etn": r.ETN, "kind": "warning polygon (a forecast/warning product, not a measured footprint)"}})
    w.write_json("hist_marine_warnings.geojson", {"type": "FeatureCollection", "features": feats}, source_id="iem_vtec_archive", source_url="https://mesonet.agron.iastate.edu/request/gis/watchwarn.phtml",
                 license="Iowa Environmental Mesonet — derived from public-domain NWS products", attribution="Iowa State University IEM; NOAA/NWS products", retrieved_at=NOW(), as_of=d, state="historical", record_count=len(feats))
    # B2. NDBC historical standard meteorological (annual files, one day extracted)
    rows = []
    for st in NDBC_HIST:
        try:
            body, _ = await http.get(f"https://www.ndbc.noaa.gov/data/historical/stdmet/{st.lower()}h{y}.txt.gz", ttl=365 * 86400, retries=1)
        except Exception as e:
            print("ndbc hist miss", st, e); continue
        txt = gzip.decompress(body).decode("latin-1").splitlines(); hdr = txt[0].split()
        for ln in txt[2:]:
            c = ln.split()
            if len(c) < 15 or f"{c[0]}-{c[1]}-{c[2]}" != f"{y}-{m}-{dd}": continue
            rec = dict(zip([h.lstrip("#") for h in hdr], c))
            def f(k):
                v = rec.get(k); 
                return None if v in (None, "99.0", "999.0", "99.00", "9999.0", "999", "99") else float(v)
            rows.append({"station": st, "t": f"{y}-{m}-{dd}T{rec['hh']}:{rec['mm']}:00+00:00", "wspd_ms": f("WSPD"), "gst_ms": f("GST"), "wvht_m": f("WVHT"), "dpd_s": f("DPD"), "pres_hpa": f("PRES"), "atmp_c": f("ATMP"), "wtmp_c": f("WTMP"), "wdir": f("WDIR")})
    body, _ = await http.get("https://www.ndbc.noaa.gov/data/latest_obs/latest_obs.txt", ttl=3600)
    loc = {}
    for ln in body.decode("latin-1").splitlines():
        c = ln.split()
        if ln and not ln.startswith("#") and len(c) > 3 and c[0] in [s for s in NDBC_HIST]: loc[c[0]] = [float(c[2]), float(c[1])]
    w.write_json("hist_ndbc.json", {"stations": loc, "observations": rows, "units": {"wspd": "m/s", "wvht": "m", "pres": "hPa", "temp": "degC"}}, source_id="ndbc_historical_stdmet", source_url="https://www.ndbc.noaa.gov/data/historical/stdmet/",
                 license="US Government work — public domain", attribution="NOAA NDBC", retrieved_at=NOW(), as_of=d, state="historical", record_count=len(rows),
                 note="station coordinates taken from the current latest_obs table (stations may have moved)")
    # B3. AIS day (319 MB zip) — streamed to scratch, filtered to AIS_BBOX, downsampled to 1 point / vessel / 5 min, raw deleted
    scratch = config.DATA / "cache" / "scratch"; scratch.mkdir(parents=True, exist_ok=True); zp = scratch / f"AIS_{y}_{m}_{dd}.zip"
    if not zp.exists():
        import httpx
        url = f"https://coast.noaa.gov/htdata/CMSP/AISDataHandler/{y}/AIS_{y}_{m}_{dd}.zip"; http._guard(url)
        with httpx.stream("GET", url, follow_redirects=False, timeout=300, headers={"User-Agent": config.USER_AGENT}) as r:
            if r.status_code in (301, 302, 307, 308): url = r.headers["location"]; http._guard(url); raise SystemExit("AIS archive redirected; rerun after updating the URL")
            r.raise_for_status()
            with open(zp, "wb") as fh:
                for ch in r.iter_bytes(1 << 20): fh.write(ch)
    frames = []
    with zipfile.ZipFile(zp) as z:
        nm = [n for n in z.namelist() if n.endswith(".csv")][0]
        with z.open(nm) as fh:
            for ch in pd.read_csv(fh, chunksize=500_000, usecols=["MMSI", "BaseDateTime", "LAT", "LON", "SOG", "COG", "Heading", "VesselName", "VesselType", "Status", "Length", "Width"]):
                ch = ch[(ch.LON.between(AIS_BBOX[0], AIS_BBOX[2])) & (ch.LAT.between(AIS_BBOX[1], AIS_BBOX[3]))]
                if len(ch): frames.append(ch)
    df = pd.concat(frames); zp.unlink(missing_ok=True)
    df["t"] = pd.to_datetime(df.BaseDateTime, utc=True); df["bin"] = df.t.dt.floor("5min")
    n_raw = len(df)
    df = df.sort_values("t").drop_duplicates(["MMSI", "bin"]).copy()
    df = df[(df.SOG.isna()) | (df.SOG < 102.3)]
    pts = df[["MMSI", "t", "LON", "LAT", "SOG", "COG", "Heading", "Status"]].copy(); pts["MMSI"] = pts.MMSI.astype(str).str.zfill(9)
    pts.columns = ["mmsi", "t", "lon", "lat", "sog_kt", "cog_deg", "heading", "status"]
    pts.loc[pts.cog_deg >= 360, "cog_deg"] = np.nan; pts.loc[pts.heading >= 511, "heading"] = np.nan
    pts.to_parquet(w.dir / "hist_ais_points.parquet", index=False)
    last = df.sort_values("t").groupby("MMSI").last()
    vessels = [{"mmsi": str(k).zfill(9), "name": (r.VesselName if isinstance(r.VesselName, str) else None), "vessel_type_code": None if pd.isna(r.VesselType) else int(r.VesselType),
                "length_m": None if pd.isna(r.Length) else float(r.Length), "width_m": None if pd.isna(r.Width) else float(r.Width)} for k, r in last.iterrows()]
    meta = {"day": d, "bbox": AIS_BBOX, "raw_rows_in_bbox": n_raw, "points_kept": len(pts), "downsample": "first report per vessel per 5-minute bin", "vessels": len(vessels)}
    w.write_json("hist_ais_vessels.json", {"meta": meta, "vessels": vessels}, source_id="marinecadastre_ais", source_url="https://hub.marinecadastre.gov/pages/vesseltraffic", license="US Government work — public domain",
                 attribution="BOEM & NOAA MarineCadastre.gov AIS", retrieved_at=NOW(), as_of=d, state="historical", record_count=len(vessels), note=json.dumps(meta))
    m_ = w.close()
    return m_



_ST = """01 Alabama AL|02 Alaska AK|04 Arizona AZ|05 Arkansas AR|06 California CA|08 Colorado CO|09 Connecticut CT|10 Delaware DE|11 District of Columbia DC|12 Florida FL|13 Georgia GA|15 Hawaii HI|16 Idaho ID|17 Illinois IL|18 Indiana IN|19 Iowa IA|20 Kansas KS|21 Kentucky KY|22 Louisiana LA|23 Maine ME|24 Maryland MD|25 Massachusetts MA|26 Michigan MI|27 Minnesota MN|28 Mississippi MS|29 Missouri MO|30 Montana MT|31 Nebraska NE|32 Nevada NV|33 New Hampshire NH|34 New Jersey NJ|35 New Mexico NM|36 New York NY|37 North Carolina NC|38 North Dakota ND|39 Ohio OH|40 Oklahoma OK|41 Oregon OR|42 Pennsylvania PA|44 Rhode Island RI|45 South Carolina SC|46 South Dakota SD|47 Tennessee TN|48 Texas TX|49 Utah UT|50 Vermont VT|51 Virginia VA|53 Washington WA|54 West Virginia WV|55 Wisconsin WI|56 Wyoming WY"""
STATE_NAMES = {x.split(" ", 1)[0]: (x.split(" ", 1)[1].rsplit(" ", 1)[0], x.rsplit(" ", 1)[1]) for x in _ST.split("|")}


async def region_context(w, bbox, label: str, *, hospitals=True, airports=True, svi=True):
    """Tracts (2020 counts) + SVI join + geocoded hospitals + airports for a bounded region. Returns dict of counts."""
    from geofusion.adapters import TigerwebTracts, SVITract, CMSHospitals, Airports
    from geofusion.adapters.geo_static import batch_geocode
    tr = await TigerwebTracts().fetch_bbox(bbox, max_features=9000)
    if tr.error: raise RuntimeError(tr.error)
    states = sorted({o.props["state"] for o in tr.observations})
    svi_by = {}
    if svi:
        for st in states:
            nm = STATE_NAMES[st][0]
            r = await SVITract().fetch_state(nm)
            if r.error: print("SVI miss", nm, r.error); continue
            for o in r.observations: svi_by[o.external_id] = o.props
    feats = []
    for o in tr.observations:
        p = dict(o.props); sv = svi_by.get(p["geoid"])
        if sv:
            for k in ("rpl_themes", "rpl_theme1", "rpl_theme2", "rpl_theme3", "rpl_theme4", "ep_pov150", "ep_age65", "ep_age17", "ep_disabl", "ep_noveh", "ep_minrty", "ep_uninsur", "e_totpop", "m_totpop"):
                p["svi_" + k] = sv.get(k)
            p["svi_vintage"] = sv["vintage"]
        feats.append({"type": "Feature", "geometry": _round(o.geometry, 5), "properties": p})
    now = tr.retrieved_at.isoformat()
    w.write_json(f"{label}_tracts.geojson", {"type": "FeatureCollection", "features": feats}, source_id="census_tigerweb_2020+cdc_svi_2022", source_url=tr.source.url, license="US Government work — public domain",
                 attribution="U.S. Census Bureau (2020 Census); CDC/ATSDR SVI 2022", retrieved_at=now, as_of="2020-04-01 (counts); SVI ACS 2018-2022", state="historical", record_count=len(feats),
                 note="POP100 = 2020 decennial count; svi_* = ACS 2018-2022 5-year derived (MOE in source file); density uses land area")
    out = {"tracts": len(feats), "svi_joined": sum(1 for f in feats if "svi_rpl_themes" in f["properties"])}
    if hospitals:
        hs = []
        for st in states:
            for r in await CMSHospitals().fetch_state(STATE_NAMES[st][1]): hs.append(r)
        # geocode in-state candidates, then keep those inside bbox
        gc = {}
        for i in range(0, len(hs), 1500):
            chunk = [{"id": h["facility_id"], "street": h["address"], "city": h["citytown"], "state": h["state"], "zip": h["zip_code"]} for h in hs[i:i + 1500]]
            gc.update(await batch_geocode(chunk))
        hf = []
        for h in hs:
            g = gc.get(h["facility_id"])
            if not g: continue
            if not (bbox[0] <= g["lon"] <= bbox[2] and bbox[1] <= g["lat"] <= bbox[3]): continue
            hf.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [g["lon"], g["lat"]]}, "properties": {**h, "geocode_match": g["quality"], "matched_address": g["matched_address"],
                       "note": "CMS listing geocoded from its street address by the Census Geocoder; not a survey of current operating status"}})
        w.write_json(f"{label}_hospitals.geojson", {"type": "FeatureCollection", "features": hf}, source_id="cms_hospitals", source_url=CMS_URL, license="CMS open data (public)", attribution="CMS Hospital General Information; Census Geocoder",
                     retrieved_at=NOW(), as_of="CMS provider-data current at retrieval", state="historical", record_count=len(hf), note=f"{len(hs)} CMS rows in state(s) {states}; {len(gc)} geocoded; {len(hf)} inside region")
        out["hospitals"] = len(hf); out["hospitals_geocode_rate"] = round(len(gc) / max(len(hs), 1), 3)
    if airports:
        ar = await Airports().fetch_bbox(bbox)
        w.write_json(f"{label}_airports.geojson", ar.feature_collection(), source_id="ourairports", source_url=ar.source.url, license="Public Domain", attribution="OurAirports", retrieved_at=NOW(),
                     as_of="current at retrieval", state="historical", record_count=len(ar.observations))
        out["airports"] = len(ar.observations)
    return out

CMS_URL = "https://data.cms.gov/provider-data/dataset/xubh-q36u"


async def wildfire():
    from geofusion.adapters import FIRMSActive
    import collections
    r = await FIRMSActive().fetch_bbox((-125, 24, -66, 50))
    if r.error: raise RuntimeError(r.error)
    # choose the 1.5° cell with most detections; require it to intersect inhabited tracts later
    cells = collections.Counter(); frp = collections.defaultdict(float)
    for o in r.observations:
        lon, lat = o.geometry["coordinates"]; k = (int(lon // 1.5), int(lat // 1.5)); cells[k] += 1; frp[k] += o.props.get("frp_mw") or 0
    ranked = sorted(cells, key=lambda k: -frp[k])[:14]      # rank by total fire radiative power, not count
    print("top FIRMS cells:", [(k, cells[k], round(frp[k])) for k in ranked[:5]])
    from geofusion.adapters import TigerwebTracts
    def cell_bbox(k):
        cx, cy = (k[0] + .5) * 1.5, (k[1] + .5) * 1.5
        return (round(cx - 1.0, 3), round(cy - 0.8, 3), round(cx + 1.0, 3), round(cy + 0.8, 3))
    best = None
    for k in ranked:
        bb = cell_bbox(k); t = await TigerwebTracts().fetch_bbox(bb, max_features=9000)
        pop = sum((o.props.get("pop_2020") or 0) for o in t.observations)
        print("  candidate", k, "detections", cells[k], "tracts", len(t.observations), "pop", pop)
        # wildland-fire regime: western US (lon < -100) where eastern detections are mostly agricultural/prescribed/industrial burns
        if pop >= 150_000 and cell_bbox(k)[0] < -100 and best is None: best = k
    best = best or ranked[0]
    bbox = cell_bbox(best)
    w = packs.PackWriter("wildfire", "Wildfire + population exposure", bbox, "FIRMS thermal detections (cached 24h snapshot) with 2020 tract population, CDC SVI and CMS hospitals.")
    inreg = [o for o in r.observations if bbox[0] <= o.geometry["coordinates"][0] <= bbox[2] and bbox[1] <= o.geometry["coordinates"][1] <= bbox[3]]
    w.write_json("firms_snapshot.geojson", {"type": "FeatureCollection", "features": [o.to_feature() for o in inreg], "meta": {"retrieved_at": r.retrieved_at.isoformat(), "region_bbox": bbox, "conus_total_24h": len(r.observations)}},
                 source_id="firms_viirs", source_url=r.source.url, license="NASA open data (cite FIRMS)", attribution=r.source.attribution, retrieved_at=r.retrieved_at.isoformat(), as_of=r.retrieved_at.isoformat(),
                 state="cached", record_count=len(inreg), note="thermal anomalies, not fire perimeters")
    ctx = await region_context(w, bbox, "wf")
    m = w.close(); m["context"] = ctx; (w.dir / "manifest.json").write_text(json.dumps(m, indent=1)); print(ctx); return m


QUAKE_EVENT = "nc72282711"        # 2014-08-24 M6.0 South Napa
QUAKE_BBOX = (-123.15, 37.55, -121.45, 38.95)


async def quake():
    from geofusion.adapters import USGSEarthquakes
    w = packs.PackWriter("quake", "Earthquake + infrastructure (2014 South Napa M6.0)", QUAKE_BBOX, "Historical USGS event, aftershock sequence, ShakeMap contours (if available), plus 2020 tract population, SVI, hospitals, airports.")
    ev, _ = await http.get_json("https://earthquake.usgs.gov/fdsnws/event/1/query", params={"eventid": QUAKE_EVENT, "format": "geojson"}, ttl=365 * 86400)
    w.write_json("mainshock.geojson", {"type": "FeatureCollection", "features": [{"type": "Feature", "geometry": ev["geometry"], "properties": {k: ev["properties"].get(k) for k in ("mag", "magType", "place", "time", "updated", "url", "title", "status", "tsunami", "mmi", "cdi", "alert", "net")} | {"id": ev["id"], "depth_km": ev["geometry"]["coordinates"][2]}}]},
                 source_id="usgs_earthquakes", source_url=f"https://earthquake.usgs.gov/earthquakes/eventpage/{QUAKE_EVENT}", license="US Government work — public domain", attribution="USGS", retrieved_at=NOW(), as_of="2014-08-24T10:20:44Z", state="historical", record_count=1)
    t0 = datetime(2014, 8, 24, 10, 0, tzinfo=timezone.utc); t1 = datetime(2014, 8, 31, 10, 0, tzinfo=timezone.utc)
    af = await USGSEarthquakes().fetch_time_window(t0, t1, QUAKE_BBOX, min_magnitude=1.5, limit=3000)
    w.write_json("aftershocks.geojson", af.feature_collection(), source_id="usgs_earthquakes", source_url=af.source.url, license="US Government work — public domain", attribution="USGS", retrieved_at=NOW(), as_of="2014-08-24..31",
                 state="historical", record_count=len(af.observations))
    # ShakeMap MMI contours, if the event has them
    prods = ev["properties"].get("products", {})
    contour = None
    if "shakemap" in prods:
        for fname, meta in prods["shakemap"][0].get("contents", {}).items():
            if fname.endswith("cont_mmi.json"):
                contour = meta["url"]
    if contour:
        http.ALLOWED_HOSTS.setdefault("earthquake.usgs.gov", 0.3)
        cj, _ = await http.get_json(contour, ttl=365 * 86400)
        w.write_json("shakemap_mmi.geojson", cj, source_id="usgs_shakemap", source_url=contour, license="US Government work — public domain", attribution="USGS ShakeMap", retrieved_at=NOW(), as_of="event", state="historical",
                     record_count=len(cj.get("features", [])), note="modelled intensity contours (ShakeMap), not instrumental observations everywhere")
    else:
        print("no shakemap contours; will use distance buffers only")
    ctx = await region_context(w, QUAKE_BBOX, "eq")
    m = w.close(); m["context"] = ctx; m["shakemap"] = bool(contour); (w.dir / "manifest.json").write_text(json.dumps(m, indent=1)); print(ctx, "shakemap", bool(contour)); return m



async def population():
    """Hampton Roads context pack: tracts (2020 counts) + SVI + hospitals + airports for the whole region."""
    w = packs.PackWriter("population", "Hampton Roads population, vulnerability and facilities", HR, "2020 decennial tract counts joined to CDC SVI 2022; counties derived from tract FIPS.")
    ctx = await region_context(w, HR, "hr")
    m = w.close(); m["context"] = ctx; (w.dir / "manifest.json").write_text(json.dumps(m, indent=1)); print(ctx); return m


async def resilience():
    """Flood hazard (NFHL) for the Norfolk–Virginia Beach–Portsmouth core + OpenFEMA Virginia declarations."""
    from geofusion.adapters import NFHLZones, OpenFEMADeclarations
    core = (-76.5, 36.52, -75.85, 37.1)
    w = packs.PackWriter("resilience", "Infrastructure resilience: flood hazard + declarations", core, "FEMA NFHL effective flood zones (simplified ~30 m) and OpenFEMA declarations for Virginia since 2015.")
    nf = await NFHLZones().fetch_bbox(core, max_features=30000, where="SFHA_TF='T' OR ZONE_SUBTY LIKE '0.2 PCT%'")
    if nf.error: raise RuntimeError(nf.error)
    if not nf.complete: raise RuntimeError('NFHL truncated: ' + '; '.join(nf.warnings))
    fc = nf.feature_collection()
    for f in fc["features"]: f["geometry"] = _round(f["geometry"], 5)
    w.write_json("nfhl_core.geojson", fc, source_id="fema_nfhl", source_url=nf.source.url, license="FEMA open data (public)", attribution="FEMA National Flood Hazard Layer", retrieved_at=nf.retrieved_at.isoformat(),
                 as_of="effective maps at retrieval", state="historical", record_count=len(fc["features"]), note="; ".join(nf.warnings))
    fm = await OpenFEMADeclarations().fetch_state("VA", since="2015-01-01", top=1000)
    if fm.error: raise RuntimeError(fm.error)
    w.write_json("declarations_va.json", [dict(o.props, declared_at=o.observed_at.isoformat() if o.observed_at else None) for o in fm.observations], source_id="openfema_declarations", source_url=fm.source.url,
                 license="US Government work — public domain", attribution="FEMA OpenFEMA", retrieved_at=fm.retrieved_at.isoformat(), as_of="2015-01-01..retrieval", state="historical", record_count=len(fm.observations))
    return w.close()


MEDSL_PRES = "https://dataverse.harvard.edu/api/access/datafile/13573089"
MEDSL_HOUSE = "https://dataverse.harvard.edu/api/access/datafile/13592823"


async def electoral():
    import pandas as pd
    w = packs.PackWriter("electoral", "Electoral geography: Virginia counties, congressional districts, voting districts", HR,
                         "Aggregate public results only (MEDSL, CC0). No voter-level data. VTD precinct results are intentionally absent — see notes.")
    r = NOW()
    co = await fetch_zip_gdf("https://www2.census.gov/geo/tiger/GENZ2022/shp/cb_2022_us_county_5m.zip")
    co = co[co.STATEFP == "51"].copy()
    w.write_json("va_counties.geojson", gdf_to_fc(co, ["GEOID", "NAME", "NAMELSAD", "ALAND"], 0.0005, 5), source_id="census_cb_county_2022", source_url="https://www.census.gov/geographies/mapping-files/time-series/geo/cartographic-boundary.html",
                 license="US Government work — public domain", attribution="U.S. Census Bureau cartographic boundary 2022 (1:5m)", retrieved_at=r, as_of="2022", state="historical", record_count=len(co))
    cd = await fetch_zip_gdf("https://www2.census.gov/geo/tiger/GENZ2022/shp/cb_2022_us_cd118_5m.zip")
    cd = cd[cd.STATEFP == "51"].copy()
    w.write_json("va_cd118.geojson", gdf_to_fc(cd, ["GEOID", "NAMELSAD", "CD118FP"], 0.0005, 5), source_id="census_cb_cd118_2022", source_url="https://www.census.gov/geographies/mapping-files/time-series/geo/cartographic-boundary.html",
                 license="US Government work — public domain", attribution="U.S. Census Bureau cartographic boundary 2022, 118th Congress", retrieved_at=r, as_of="118th Congress (elected Nov 2022)", state="historical", record_count=len(cd),
                 note="Virginia was redistricted in Dec 2021; these lines were used for the 2022 and 2024 elections. 2020 and earlier general elections used the 2011 plan.")
    # VTDs for Hampton Roads with 2020 population from the PL 94-171 redistricting file
    vt = await fetch_zip_gdf("https://www2.census.gov/geo/tiger/TIGER2020PL/LAYER/VTD/2020/tl_2020_51_vtd20.zip", bbox=HR)
    pl, _ = await http.get("https://www2.census.gov/programs-surveys/decennial/2020/data/01-Redistricting_File--PL_94-171/Virginia/va2020.pl.zip", ttl=365 * 86400, timeout=180, max_bytes=200 * 1024 * 1024)
    z = zipfile.ZipFile(io.BytesIO(pl))
    pop = {l.split("|")[4]: int(l.split("|")[5]) for l in z.read("va000012020.pl").decode("latin-1").splitlines()}
    names = {}; pops = {}
    for l in z.read("vageo2020.pl").decode("latin-1").splitlines():
        c = l.split("|")
        if c[2] == "700":
            names[c[9]] = c[-9] if False else next((x for x in c if x.endswith("Voting District")), None); pops[c[9]] = pop.get(c[7])
    vt["pop_2020"] = vt.GEOID20.map(pops); vt["vtd_name"] = vt.GEOID20.map(names)
    w.write_json("hr_vtd20.geojson", gdf_to_fc(vt, ["GEOID20", "COUNTYFP20", "VTDST20", "NAME20", "vtd_name", "pop_2020", "ALAND20"], 0.0003, 5), source_id="census_tiger2020pl_vtd+pl9471", source_url="https://www.census.gov/programs-surveys/decennial-census/about/rdo.html",
                 license="US Government work — public domain", attribution="U.S. Census Bureau 2020 VTDs + P.L. 94-171", retrieved_at=r, as_of="2020 Census", state="historical", record_count=len(vt),
                 note="2020 Census voting districts are a Census Bureau geography derived from state-submitted precincts; they are not guaranteed to match current precincts. No precinct-level election results are included (no free, uniformly licensed Virginia precinct file was verified).")
    # Aggregate results: MEDSL (CC0) needs a Dataverse "guestbook" form (name/email) before download, so the app never automates it.
    # If the user downloads the two files by hand into data/inbox/, they are imported here; otherwise results are marked unavailable.
    inbox = config.DATA / "inbox"; pres_f = inbox / "countypres_2000-2024.tab"; house_f = inbox / "1976-2024-house.tab"
    status = {"county_presidential": "unavailable", "house": "unavailable",
              "reason": "MEDSL files require a Harvard Dataverse guestbook response (personal details) before download; not automated. See DATA_SOURCES.md → 'Manual downloads'.",
              "manual_files": {"county_presidential": "https://doi.org/10.7910/DVN/VOQCHQ", "house": "https://doi.org/10.7910/DVN/IG0UN2", "drop_into": "data/inbox/"}}
    if pres_f.exists():
        import pandas as pd
        df = pd.read_csv(pres_f, sep="\t", low_memory=False); df = df[df.state_po == "VA"]
        mode_ok = df[df["mode"] == "TOTAL"] if "mode" in df else df
        out = []
        for (yr, fips), g in mode_ok.groupby(["year", "county_fips"]):
            tot = int(g.totalvotes.iloc[0]); party = g.groupby("party").candidatevotes.sum().to_dict()
            out.append({"year": int(yr), "county_fips": str(int(fips)).zfill(5), "county_name": g.county_name.iloc[0], "total_votes": tot, "dem": int(party.get("DEMOCRAT", 0)), "rep": int(party.get("REPUBLICAN", 0)),
                        "other": int(tot - party.get("DEMOCRAT", 0) - party.get("REPUBLICAN", 0)), "office": "US President"})
        w.write_json("va_county_pres_2000_2024.json", out, source_id="medsl_county_presidential", source_url="https://doi.org/10.7910/DVN/VOQCHQ", license="CC0 1.0",
                     attribution="MIT Election Data and Science Lab (MEDSL), County Presidential Election Returns 2000-2024", retrieved_at=r, as_of="2000–2024 general elections", state="historical", record_count=len(out),
                     note="county-level aggregate counts, mode TOTAL; independent cities appear as county-equivalents")
        status["county_presidential"] = "available"
    if house_f.exists():
        import pandas as pd
        hd = pd.read_csv(house_f, sep="\t", low_memory=False); hd = hd[(hd.state_po == "VA") & (hd.stage == "GEN") & (hd.year >= 2012)]
        hout = []
        for (yr, dist), g in hd.groupby(["year", "district"]):
            party = g.groupby("party").candidatevotes.sum().to_dict()
            hout.append({"year": int(yr), "district": int(dist), "total_votes": int(g.totalvotes.iloc[0]), "dem": int(party.get("DEMOCRAT", 0)), "rep": int(party.get("REPUBLICAN", 0)), "office": "US House"})
        w.write_json("va_house_2012_2024.json", hout, source_id="medsl_house", source_url="https://doi.org/10.7910/DVN/IG0UN2", license="CC0 1.0", attribution="MIT Election Data and Science Lab (MEDSL), U.S. House 1976-2024",
                     retrieved_at=r, as_of="2012–2024 general elections", state="historical", record_count=len(hout), note="district numbering is not stable across the 2021 redistricting; no crosswalk provided")
        status["house"] = "available"
    w.write_json("results_status.json", status, source_id="medsl", source_url="https://electionlab.mit.edu/data", license="CC0 1.0", attribution="MEDSL", retrieved_at=r, as_of=r, state="unavailable" if status["county_presidential"] == "unavailable" else "historical")
    return w.close()



CV_IMAGES = [   # (commons title search, role) — all verified Public domain/CC0 at build time via extmetadata
    ("File:Aerial view of Port Huneme, California (USA), 13 December 2020", "harbor / ships / vehicles"),
    ("File:Berberaairport1.jpeg", "airport apron / aircraft"),
    ("File:AERIAL VIEW OF ALASKAN WAY VIADUCT, WHICH STARTS AT LEFT OF RAIL", "urban roadway / vehicles"),
    ("File:US Navy 101207-N-2218S-012", "ship at sea (ground-level view)"),
    ("File:US Air Force C-17 Globemaster III parked at Joint Base Andrews", "aircraft on ground (ground-level view)"),
    ("File:WA 10 I5 FHWA 1967 1007", "traffic / vehicles (ground-level, 1967)"),
]
CV_QUERY = {"File:AERIAL VIEW OF ALASKAN WAY VIADUCT, WHICH STARTS AT LEFT OF RAIL": "aerial highway traffic cars", "File:US Navy 101207-N-2218S-012": "US Navy destroyer underway at sea",
            "File:US Air Force C-17 Globemaster III parked at Joint Base Andrews": "United States Air Force C-17 Globemaster on ramp", "File:WA 10 I5 FHWA 1967 1007": "Interstate traffic vehicles photo United States government"}


async def cv():
    import hashlib, re
    w = packs.PackWriter("cv", "Computer-vision sample images", None, "Public-domain sample imagery for local object detection. Generic COCO detectors transfer poorly to overhead imagery — see MODEL_INVENTORY.md.")
    mdir = config.MODELS; mdir.mkdir(parents=True, exist_ok=True); mp = mdir / "yolox_s.onnx"
    if not mp.exists():
        body, _ = await http.get("https://github.com/Megvii-BaseDetection/YOLOX/releases/download/0.1.1rc0/yolox_s.onnx", ttl=0, timeout=300, max_bytes=80 * 1024 * 1024)
        mp.write_bytes(body)
    (w.dir / "model.json").write_text(json.dumps({"file": "data/models/yolox_s.onnx", "sha256": packs.sha256(mp), "bytes": mp.stat().st_size, "source": "https://github.com/Megvii-BaseDetection/YOLOX/releases/tag/0.1.1rc0",
                                                  "code_license": "Apache-2.0", "weights_note": "trained on COCO 2017 (annotations CC BY 4.0); 80 classes", "input": "640x640 BGR float32 0-255"}, indent=1))
    imgs = w.dir / "images"; imgs.mkdir(exist_ok=True); meta = []
    for title, role in CV_IMAGES:
        key = CV_QUERY.get(title, title.replace("File:", "")[:40])
        d, _ = await http.get_json("https://commons.wikimedia.org/w/api.php", params={"action": "query", "format": "json", "generator": "search", "gsrsearch": f'{key} filetype:bitmap', "gsrnamespace": 6, "gsrlimit": 10,
                                   "prop": "imageinfo", "iiprop": "url|size|extmetadata", "iiurlwidth": 1600}, ttl=30 * 86400)
        pg = [p for p in (d.get("query", {}).get("pages", {}) or {}).values() if p["title"].startswith(title)]
        if not pg: print("not found:", title); continue
        p = pg[0]; ii = p["imageinfo"][0]; em = ii["extmetadata"]; lic = em.get("LicenseShortName", {}).get("value", "")
        if not any(x in lic for x in ("Public domain", "CC0")): print("licence rejected", title, lic); continue
        body, _ = await http.get(ii["thumburl"], ttl=365 * 86400, timeout=120, max_bytes=20 * 1024 * 1024)
        fn = re.sub(r"[^A-Za-z0-9]+", "_", title.replace("File:", ""))[:50].strip("_") + ".jpg"; (imgs / fn).write_bytes(body)
        meta.append({"file": f"images/{fn}", "role": role, "title": p["title"], "license": lic, "page": ii["descriptionurl"], "original_size": [ii["width"], ii["height"]],
                     "author": re.sub("<[^>]+>", "", em.get("Artist", {}).get("value", "")).strip()[:120], "sha256": hashlib.sha256(body).hexdigest()})
    w.write_json("images.json", meta, source_id="wikimedia_commons", source_url="https://commons.wikimedia.org/", license="Public domain / CC0 per file", attribution="see per-file authors", retrieved_at=NOW(), as_of="n/a", state="historical", record_count=len(meta))
    return w.close()


PORTS = {   # historical AIS study areas (same MarineCadastre day file serves both)
    "norfolk": {"bbox": AIS_BBOX, "wfos": ["AKQ"], "suffix": "", "ndbc": NDBC_HIST, "label": "Chesapeake Bay / Hampton Roads"},
    "losangeles": {"bbox": (-119.3, 33.4, -117.6, 34.2), "wfos": ["LOX", "SGX"], "suffix": "_la", "ndbc": ["46025", "46222", "46221", "46253", "46224"], "label": "Los Angeles / Long Beach"},
}
DENSITY_CELL = 0.02      # degrees (~2 km)


async def ports():
    """Rebuild ONLY the historical-AIS products (both ports) inside the existing hamptonroads pack: vessels, 5-min points, density grid,
    archived marine warnings, NDBC history. Live snapshots already in the pack are left untouched."""
    import pandas as pd, numpy as np, gzip, httpx
    w = packs.PackWriter.resume("hamptonroads"); d = AIS_DAY; y, m, dd = d.split("-")
    scratch = config.DATA / "cache" / "scratch"; scratch.mkdir(parents=True, exist_ok=True); zp = scratch / f"AIS_{y}_{m}_{dd}.zip"
    if not zp.exists():
        url = f"https://coast.noaa.gov/htdata/CMSP/AISDataHandler/{y}/AIS_{y}_{m}_{dd}.zip"; http._guard(url)
        with httpx.stream("GET", url, follow_redirects=False, timeout=300, headers={"User-Agent": config.USER_AGENT}) as r:
            r.raise_for_status()
            with open(zp, "wb") as fh:
                for ch in r.iter_bytes(1 << 20): fh.write(ch)
    frames = {k: [] for k in PORTS}
    with zipfile.ZipFile(zp) as z:
        nm = [n for n in z.namelist() if n.endswith(".csv")][0]
        with z.open(nm) as fh:
            for ch in pd.read_csv(fh, chunksize=500_000, usecols=["MMSI", "BaseDateTime", "LAT", "LON", "SOG", "COG", "Heading", "VesselName", "VesselType", "Status", "Length", "Width"]):
                for k, cfg in PORTS.items():
                    b = cfg["bbox"]; c2 = ch[(ch.LON.between(b[0], b[2])) & (ch.LAT.between(b[1], b[3]))]
                    if len(c2): frames[k].append(c2)
    zp.unlink(missing_ok=True)
    for k, cfg in PORTS.items():
        sfx = cfg["suffix"]; df = pd.concat(frames[k]); df["t"] = pd.to_datetime(df.BaseDateTime, utc=True); df["bin"] = df.t.dt.floor("5min"); n_raw = len(df)
        df = df.sort_values("t").drop_duplicates(["MMSI", "bin"]).copy(); df = df[(df.SOG.isna()) | (df.SOG < 102.3)]
        pts = df[["MMSI", "t", "LON", "LAT", "SOG", "COG", "Heading", "Status"]].copy(); pts["MMSI"] = pts.MMSI.astype(str).str.zfill(9)
        pts.columns = ["mmsi", "t", "lon", "lat", "sog_kt", "cog_deg", "heading", "status"]; pts.loc[pts.cog_deg >= 360, "cog_deg"] = np.nan; pts.loc[pts.heading >= 511, "heading"] = np.nan
        pts.to_parquet(w.dir / f"hist_ais_points{sfx}.parquet", index=False)
        last = df.sort_values("t").groupby("MMSI").last()
        vessels = [{"mmsi": str(kk).zfill(9), "name": (r.VesselName if isinstance(r.VesselName, str) else None), "vessel_type_code": None if pd.isna(r.VesselType) else int(r.VesselType),
                    "length_m": None if pd.isna(r.Length) else float(r.Length), "width_m": None if pd.isna(r.Width) else float(r.Width)} for kk, r in last.iterrows()]
        meta = {"port": k, "label": cfg["label"], "day": d, "bbox": cfg["bbox"], "raw_rows_in_bbox": n_raw, "points_kept": len(pts), "downsample": "first report per vessel per 5-minute bin", "vessels": len(vessels)}
        w.write_json(f"hist_ais_vessels{sfx}.json", {"meta": meta, "vessels": vessels}, source_id="marinecadastre_ais", source_url="https://hub.marinecadastre.gov/pages/vesseltraffic", license="US Government work — public domain",
                     attribution="BOEM & NOAA MarineCadastre.gov AIS", retrieved_at=NOW(), as_of=d, state="historical", record_count=len(vessels), note=json.dumps(meta))
        # traffic density: AIS reports (5-min) and distinct vessels per ~2 km cell
        pts["cx"] = np.floor(pts.lon / DENSITY_CELL).astype(int); pts["cy"] = np.floor(pts.lat / DENSITY_CELL).astype(int)
        g = pts.groupby(["cx", "cy"]).agg(reports=("mmsi", "size"), vessels=("mmsi", "nunique"), moving=("sog_kt", lambda s: int((s > 0.5).sum()))).reset_index()
        cells = [[round(float(r.cx * DENSITY_CELL), 4), round(float(r.cy * DENSITY_CELL), 4), int(r.reports), int(r.vessels), int(r.moving)] for r in g.itertuples()]
        w.write_json(f"hist_ais_density{sfx}.json", {"cell_deg": DENSITY_CELL, "columns": ["lon0", "lat0", "reports", "distinct_vessels", "moving_reports"], "cells": cells, "unit_note": "each report represents up to 5 minutes of a vessel's presence", "meta": meta},
                     source_id="marinecadastre_ais", source_url="https://hub.marinecadastre.gov/pages/vesseltraffic", license="US Government work — public domain", attribution="BOEM & NOAA MarineCadastre.gov AIS (derived density grid)",
                     retrieved_at=NOW(), as_of=d, state="historical", record_count=len(cells))
        # archived marine warnings for this port's forecast offices
        feats = []
        for wfo in cfg["wfos"]:
            iem = (f"https://mesonet.agron.iastate.edu/cgi-bin/request/gis/watchwarn.py?year1={y}&month1={int(m)}&day1={int(dd)}&hour1=0&minute1=0&year2={y}&month2={int(m)}&day2={int(dd)+1}&hour2=0&minute2=0&wfo[]={wfo}&phenomena[]=MA")
            try: smw = await fetch_zip_gdf(iem, ttl=365 * 86400)
            except Exception as e: print("IEM miss", wfo, e); continue
            smw = smw[smw.PHENOM == "MA"].drop_duplicates(subset=["ISSUED", "EXPIRED", "AREA_KM2"])
            for _, r in smw.iterrows():
                fmt = lambda s_: datetime.strptime(s_, "%Y%m%d%H%M").replace(tzinfo=timezone.utc).isoformat()
                feats.append({"type": "Feature", "geometry": _round(mapping(r.geometry), 4), "properties": {"event": "Special Marine Warning", "phenom": "MA", "significance": r.SIG, "issued": fmt(r.ISSUED), "expires": fmt(r.EXPIRED), "wfo": r.WFO, "area_km2": round(r.AREA_KM2, 1), "etn": r.ETN, "kind": "warning polygon (a forecast/warning product, not a measured footprint)"}})
        if sfx or True:
            w.write_json(f"hist_marine_warnings{sfx}.geojson", {"type": "FeatureCollection", "features": feats}, source_id="iem_vtec_archive", source_url="https://mesonet.agron.iastate.edu/request/gis/watchwarn.phtml",
                         license="Iowa Environmental Mesonet — derived from public-domain NWS products", attribution="Iowa State University IEM; NOAA/NWS products", retrieved_at=NOW(), as_of=d, state="historical", record_count=len(feats),
                         note=f"queried WFOs {cfg['wfos']} for phenomenon MA on {d}; {len(feats)} unique polygon(s) found" + ("" if feats else " (a real empty result: none were issued)"))
        # NDBC history for this port (stations that exist in the 2023 archive)
        rows = []; loc = {}
        body, _ = await http.get("https://www.ndbc.noaa.gov/data/latest_obs/latest_obs.txt", ttl=3600)
        for ln in body.decode("latin-1").splitlines():
            c = ln.split()
            if ln and not ln.startswith("#") and len(c) > 3 and c[0] in cfg["ndbc"]: loc[c[0]] = [float(c[2]), float(c[1])]
        for st in cfg["ndbc"]:
            try: bb, _ = await http.get(f"https://www.ndbc.noaa.gov/data/historical/stdmet/{st.lower()}h{y}.txt.gz", ttl=365 * 86400, retries=1)
            except Exception as e: print("ndbc hist miss", st, str(e)[:60]); continue
            txt = gzip.decompress(bb).decode("latin-1").splitlines(); hdr = txt[0].split()
            for ln in txt[2:]:
                c = ln.split()
                if len(c) < 15 or f"{c[0]}-{c[1]}-{c[2]}" != f"{y}-{m}-{dd}": continue
                rec = dict(zip([h.lstrip("#") for h in hdr], c))
                def f(kk):
                    v = rec.get(kk); return None if v in (None, "99.0", "999.0", "99.00", "9999.0", "999", "99") else float(v)
                rows.append({"station": st, "t": f"{y}-{m}-{dd}T{rec['hh']}:{rec['mm']}:00+00:00", "wspd_ms": f("WSPD"), "gst_ms": f("GST"), "wvht_m": f("WVHT"), "dpd_s": f("DPD"), "pres_hpa": f("PRES"), "atmp_c": f("ATMP"), "wtmp_c": f("WTMP"), "wdir": f("WDIR")})
        w.write_json(f"hist_ndbc{sfx}.json", {"stations": {k2: v for k2, v in loc.items() if any(r["station"] == k2 for r in rows)}, "observations": rows, "units": {"wspd": "m/s", "wvht": "m", "pres": "hPa", "temp": "degC"}},
                     source_id="ndbc_historical_stdmet", source_url="https://www.ndbc.noaa.gov/data/historical/stdmet/", license="US Government work — public domain", attribution="NOAA NDBC", retrieved_at=NOW(), as_of=d, state="historical",
                     record_count=len(rows), note="station coordinates from the current latest_obs table")
    return w.close()


JOBS = {"basemap": basemap, "ports": ports, "hamptonroads": hamptonroads, "wildfire": wildfire, "quake": quake, "population": population, "resilience": resilience, "electoral": electoral, "cv": cv}

if __name__ == "__main__":
    config.ensure_dirs()
    todo = sys.argv[1:] or list(JOBS)
    for j in todo:
        t = time.time(); m = asyncio.run(JOBS[j]())
        print(f"[{j}] {len(m['files'])} files, {sum(f['bytes'] for f in m['files'])/1e6:.1f} MB, {time.time()-t:.0f}s")
