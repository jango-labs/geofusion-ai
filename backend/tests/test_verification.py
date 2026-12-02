"""Independent verification of the multi-source analyses: each result is recomputed with a DIFFERENT code path (GeoPandas overlay/sjoin,
pyproj.Geod brute force, pandas group-bys) from the engine used by the app, then compared with the app's published numbers."""
import asyncio, json, math
import geopandas as gpd, pandas as pd, numpy as np
from pyproj import Geod
from shapely.geometry import shape, Point
from geofusion import packs
from geofusion.adapters.base import parse_ts
from geofusion.workflows import templates as T, datasets as D

def run(key, params=None): return asyncio.get_event_loop_policy().new_event_loop().run_until_complete(T.run_template(key, params or {}))
def metric(b, key): return next(m for m in b.metrics if m.key == key)

def test_aviation_weather_matches_geopandas_sjoin():
    b = run("aviation_weather")
    ac = gpd.GeoDataFrame.from_features(packs.load_json("hamptonroads", "snapshot_aircraft.geojson")["features"], crs=4326)
    al = gpd.GeoDataFrame.from_features(packs.load_json("hamptonroads", "snapshot_nws_alerts.geojson")["features"], crs=4326)
    ref = parse_ts(packs.load_json("hamptonroads", "snapshot_aircraft.geojson")["meta"]["retrieved_at"])
    ref = parse_ts(packs.load_json("hamptonroads", "snapshot_nws_alerts.geojson")["meta"]["retrieved_at"])
    def t(v): return None if (v is None or (isinstance(v, float) and math.isnan(v))) else parse_ts(v)
    def valid(r):
        end, start = t(r.get("ends")) or t(r.get("expires")), t(r.get("onset")) or t(r.get("effective"))
        return (end is None or end >= ref) and (start is None or start <= ref)
    ok = al.apply(valid, axis=1)
    al = al[ok & al.geometry.notna() & (al.event != "Test Message")]      # NWS 'Test Message' products are not weather events
    ac = ac[(ac.alt_baro_ft.notna()) & (ac.position_age_s <= 300)]
    hits = gpd.sjoin(ac, al[["geometry"]], predicate="intersects", how="inner")
    assert metric(b, "aircraft_in_alerts").value == hits.index.nunique()
    assert metric(b, "alerts_valid").value == len(al)

def test_wildfire_exposure_matches_geopandas_overlay():
    b = run("wildfire_exposure", {"buffer_km": 5})
    fire = gpd.GeoDataFrame.from_features(packs.load_json("wildfire", "firms_snapshot.geojson")["features"], crs=4326)
    fire = fire[fire.confidence.isin(["nominal", "high", "n", "h"])]
    tr = gpd.GeoDataFrame.from_features(packs.load_json("wildfire", "wf_tracts.geojson")["features"], crs=4326)
    # buffers in per-point UTM zone (independent of engine's helper), unioned, then overlay in an equal-area CRS
    parts = []
    for p in fire.geometry:
        z = int((p.x + 180) // 6) + 1; epsg = 32600 + z
        parts.append(gpd.GeoSeries([p], crs=4326).to_crs(epsg).buffer(5000, 24).to_crs(4326).iloc[0])
    buf = gpd.GeoSeries(parts, crs=4326).union_all()
    ea = "EPSG:6933"; trp = tr.to_crs(ea); bp = gpd.GeoSeries([buf], crs=4326).to_crs(ea).iloc[0]
    est = sum(r.pop_2020 * (r.geometry.intersection(bp).area / r.geometry.area) for r in trp.itertuples() if r.geometry.intersects(bp))
    upper = sum(r.pop_2020 for r in trp.itertuples() if r.geometry.intersects(bp))
    app = metric(b, "pop_est"); assert abs(app.value - est) / est < 0.005, (app.value, est)
    assert metric(b, "pop_whole").value == upper and app.bounds[0] <= app.value <= app.bounds[1]
    assert abs(metric(b, "buffer_area").value - gpd.GeoSeries([buf], crs=4326).to_crs(ea).area.iloc[0] / 1e6) < 2

def test_buffer_area_matches_analytic_circle():
    from geofusion.spatial import engine as E
    for lat in (0, 37, 60):
        a = E.area_km2(E.buffer_km(Point(-100, lat), 10)); assert abs(a - math.pi * 100) / (math.pi * 100) < 0.005

def test_quake_nearest_hospital_matches_geod_bruteforce():
    b = run("quake_infrastructure"); geod = Geod(ellps="WGS84")
    main = packs.load_json("quake", "mainshock.geojson")["features"][0]["geometry"]["coordinates"]
    hosp = packs.load_json("quake", "eq_hospitals.geojson")["features"]
    d = sorted(((geod.inv(main[0], main[1], *h["geometry"]["coordinates"])[2] / 1000, h["properties"]["facility_name"]) for h in hosp))
    t = next(t for t in b.tables if t.id == "nearest_h")
    assert t.rows[0]["name"] == d[0][1] and abs(t.rows[0]["km"] - d[0][0]) < 0.01
    assert [r["name"] for r in t.rows] == [x[1] for x in d[:5]]

def test_quake_mmi_exposure_matches_overlay():
    from shapely.ops import polygonize, unary_union
    b = run("quake_infrastructure", {"min_mmi": 7})
    sm = packs.load_json("quake", "shakemap_mmi.geojson")["features"]
    f7 = next(f for f in sm if f["properties"]["value"] == 7.0); poly = unary_union(list(polygonize(shape(f7["geometry"]))))
    tr = gpd.GeoDataFrame.from_features(packs.load_json("quake", "eq_tracts.geojson")["features"], crs=4326).to_crs("EPSG:6933")
    pg = gpd.GeoSeries([poly], crs=4326).to_crs("EPSG:6933").iloc[0]
    est = sum(r.pop_2020 * r.geometry.intersection(pg).area / r.geometry.area for r in tr.itertuples() if r.geometry.intersects(pg))
    app = next(m for m in b.metrics if m.key == "pop_modelled MMI ≥ 7"); assert abs(app.value - est) / est < 0.005

def test_population_table_matches_pandas_groupby():
    b = run("population_insights")
    tr = pd.DataFrame([f["properties"] for f in packs.load_json("population", "hr_tracts.geojson")["features"]])
    tr["fips"] = tr.state + tr.county; g = tr.groupby("fips").agg(pop=("pop_2020", "sum"), land=("land_area_km2", "sum"))
    for r in b.tables[0].rows:
        assert r["pop_2020"] == g.loc[r["fips"], "pop"] and abs(r["land_km2"] - g.loc[r["fips"], "land"]) < 0.2
        assert abs(r["density"] - g.loc[r["fips"], "pop"] / g.loc[r["fips"], "land"]) < 0.2

def test_maritime_space_time_join_matches_pandas_sjoin():
    b = run("maritime_weather")
    pts = pd.read_parquet(packs.pack_dir("hamptonroads") / "hist_ais_points.parquet")
    pts["t"] = pd.to_datetime(pts.t, utc=True)
    w = gpd.GeoDataFrame.from_features(packs.load_json("hamptonroads", "hist_marine_warnings.geojson")["features"], crs=4326)
    w["issued"] = pd.to_datetime(w.issued); w["expires"] = pd.to_datetime(w.expires)
    g = gpd.GeoDataFrame(pts, geometry=gpd.points_from_xy(pts.lon, pts.lat), crs=4326)
    j = gpd.sjoin(g, w[["geometry", "issued", "expires"]], predicate="within", how="inner")
    j = j[(j.t >= j.issued) & (j.t <= j.expires)]
    assert metric(b, "vessels_in_warnings").value == j.mmsi.nunique()
    assert metric(b, "vessels_underway").value == j[j.sog_kt > 0.5].mmsi.nunique()
    assert metric(b, "warnings").value == len(w)
