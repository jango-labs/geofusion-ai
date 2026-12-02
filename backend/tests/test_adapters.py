import json, pytest, respx, httpx
from datetime import datetime, timezone, timedelta
from pathlib import Path
from geofusion import http, db
from geofusion.models import utcnow, DataState
from geofusion.adapters import hazards as H, aviation as A, maritime as M, geo_static as G
from geofusion.adapters.base import parse_ts, validate_bbox

FX = Path(__file__).parent / "fixtures"
J = lambda n: json.loads((FX / n).read_text())
NOW = datetime(2026, 10, 19, 23, 58, tzinfo=timezone.utc)

def test_adsb_normalization_units_age_and_validation():
    doc = J("adsblol_point.json"); obs = A.normalize_adsblol(doc, utcnow())
    assert obs and all(-90 <= o.geometry["coordinates"][1] <= 90 for o in obs)
    o = obs[0]; assert o.props["hex"] == o.external_id and o.original_units["altitude"] == "ft" and o.props["last_reported_position"] is True
    assert o.props["alt_baro_m"] == round(o.props["alt_baro_ft"] * 0.3048)
    bad = {"now": doc["now"], "ac": [{"hex": "zz", "lat": 91, "lon": 0}, {"hex": "yy", "lat": 36.0, "lon": -76.0, "alt_baro": "ground", "gs": 5, "seen_pos": 1.0}, {"lat": 1, "lon": 1}]}
    r = A.normalize_adsblol(bad, utcnow()); assert len(r) == 1 and r[0].props["on_ground"] is True and r[0].props["alt_baro_ft"] == 0

def test_adsb_stale_position_not_live():
    doc = {"now": 1_800_000_000_000, "ac": [{"hex": "abc123", "lat": 36.0, "lon": -76.0, "alt_baro": 3000, "seen_pos": 400}]}
    o = A.normalize_adsblol(doc, datetime.fromtimestamp(1_800_000_000, tz=timezone.utc))[0]
    assert o.state == DataState.cached and "stale>60s" in o.quality_flags and o.props["position_age_s"] == 400

def test_adsb_bbox_to_circle_and_cap():
    lat, lon, r = A.bbox_to_circle((-77.0, 36.0, -75.0, 38.0)); assert abs(lat - 37) < 1e-6 and 76 < r < 78    # half-diagonal of a 2°x2° box at 37°N: 0.5*sqrt(177.8²+222²) km = 142 km = 76.8 nm

def test_usgs_units_and_timestamps():
    o = H.normalize_usgs(J("usgs_events.json"), utcnow()); assert o
    e = o[0]; assert e.original_units["depth"] == "km" and e.observed_at.tzinfo and "mag" in e.props and e.state == DataState.historical
    assert H.normalize_usgs({"features": [{"id": "x", "geometry": {"coordinates": [200, 0, 1]}, "properties": {"time": 0}}]}, utcnow()) == []   # invalid lon dropped

def test_ndbc_missing_values_and_conversion():
    obs = H.normalize_ndbc(( FX / "ndbc_latest.txt").read_text(), NOW)
    assert obs and obs[0].props["wind_speed_ms"] is None and obs[0].props["wind_speed_kt"] is None        # 'MM' → None, never 0
    line = "99999   36.0  -76.0 2026 10 19 23 50 270 10.0 12.0 1.5 6 5 270 1015.2 MM 18.0 20.0 MM MM MM"
    o = H.normalize_ndbc(line, NOW)[0]; assert o.props["wind_speed_kt"] == 19.4 and o.props["gust_ms"] == 12.0 and o.state == DataState.live
    old = H.normalize_ndbc(line.replace("2026 10 19 23 50", "2026 10 19 08 00"), NOW)[0]; assert old.state == DataState.cached and "stale>3h" in old.quality_flags

def test_firms_parsing_labels_not_perimeters():
    o = H.normalize_firms((FX / "firms_viirs.csv").read_text(), NOW); assert o
    assert "not a fire perimeter" in o[0].props["label"] and o[0].observed_at.tzinfo and o[0].original_units["frp"] == "MW"

def test_nws_zone_geometry_substitution_flagged_and_expiry():
    doc = J("nws_alerts.json"); zone = {"type": "Polygon", "coordinates": [[[-77, 36], [-76, 36], [-76, 37], [-77, 37], [-77, 36]]]}
    zs = {z: zone for f in doc["features"] for z in (f["properties"].get("affectedZones") or [])}
    obs = H.normalize_nws(doc, utcnow(), zs); nog = [o for o in obs if "zone_geometry_substituted" in o.quality_flags]
    assert any(o.geometry for o in obs)
    assert all(o.props["geometry_source"] == "affected_zones" for o in nog)
    unresolved = H.normalize_nws(doc, utcnow(), {}); assert any("no_geometry" in o.quality_flags for o in unresolved)

def test_expired_warning_detection():
    o = H.normalize_nws({"features": [{"id": "1", "geometry": None, "properties": {"id": "1", "sent": "2026-10-01T00:00:00Z", "ends": "2026-10-01T06:00:00Z", "event": "X"}}]}, NOW)[0]
    assert H.alert_is_expired(o, NOW) and not H.alert_is_expired(o, datetime(2026, 10, 1, 3, tzinfo=timezone.utc))

def test_ais_sentinels_and_mmsi_normalization():
    msg = {"MessageType": "PositionReport", "MetaData": {"MMSI": 366123, "ShipName": "TEST  ", "time_utc": "2026-10-19 23:50:00.123 +0000 UTC", "latitude": 36.9, "longitude": -76.3},
           "Message": {"PositionReport": {"Sog": 102.3, "Cog": 360, "TrueHeading": 511, "Latitude": 36.9, "Longitude": -76.3, "NavigationalStatus": 0}}}
    o = M.normalize_ais_position(msg, NOW); assert o.external_id == "000366123" and o.props["sog_kt"] is None and o.props["cog_deg"] is None and o.props["true_heading_deg"] is None and o.props["name"] == "TEST"
    msg["Message"]["PositionReport"].update(Latitude=91.0); msg["MetaData"]["latitude"] = 91.0
    assert M.normalize_ais_position(msg, NOW) is None

@pytest.mark.asyncio
async def test_aisstream_without_key_is_honest(monkeypatch):
    monkeypatch.setattr("geofusion.config.secret", lambda n: None)
    r = await M.AISStream().fetch_bbox((-77, 36, -75, 38)); assert r.error and "key" in r.error.lower() and not r.complete and r.observations == []

def test_svi_suppressed_values_not_zero():
    csv = "ST,STATE,FIPS,COUNTY,LOCATION,AREA_SQMI,E_TOTPOP,M_TOTPOP,RPL_THEMES,RPL_THEME1,RPL_THEME2,RPL_THEME3,RPL_THEME4,EP_POV150,EP_AGE65,EP_AGE17,EP_DISABL,EP_NOVEH,EP_MINRTY,EP_UNINSUR\n51,Virginia,51710000100,Norfolk,T1,1.0,0,5,-999,-999,-999,-999,-999,-999,-999,-999,-999,-999,-999,-999\n51,Virginia,51710000200,Norfolk,T2,1.0,2000,100,0.81,0.5,0.4,0.9,0.7,20,12,22,11,9,50,6\n"
    o = G.normalize_svi(csv, utcnow()); assert o[0].props["rpl_themes"] is None and "suppressed" in o[0].quality_flags and o[1].props["rpl_themes"] == 0.81

def test_tigerweb_density_uses_land_area():
    doc = {"features": [{"geometry": {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [1, 1], [0, 0]]]}, "properties": {"GEOID": "51710000100", "POP100": 4000, "HU100": 1500, "AREALAND": 2_000_000, "NAME": "1", "STATE": "51", "COUNTY": "710", "INTPTLON": "0", "INTPTLAT": "0"}}]}
    o = G.normalize_tigerweb(doc, utcnow())[0]; assert o.props["density_per_km2"] == 2000.0 and o.state == DataState.historical

# ------------------------------------------------------------------ transport behaviour
@pytest.mark.asyncio
@respx.mock
async def test_outage_is_unavailable_not_empty(tmp_path, monkeypatch):
    monkeypatch.setattr("geofusion.config.CACHE", tmp_path)
    respx.get(url__regex=r"https://earthquake\.usgs\.gov/.*").mock(return_value=httpx.Response(503))
    monkeypatch.setattr(http, "ALLOWED_HOSTS", {**http.ALLOWED_HOSTS, "earthquake.usgs.gov": 0.0})
    r = await H.USGSEarthquakes().fetch_bbox((-125, 32, -114, 42), days=1)
    assert r.state == DataState.unavailable and r.complete is False and r.observations == [] and any("does not mean absence" in w for w in r.warnings)

@pytest.mark.asyncio
@respx.mock
async def test_rate_limited_adsb_reports_429(tmp_path, monkeypatch):
    monkeypatch.setattr("geofusion.config.CACHE", tmp_path); monkeypatch.setattr(http, "ALLOWED_HOSTS", {**http.ALLOWED_HOSTS, "api.adsb.lol": 0.0})
    respx.get(url__regex=r"https://api\.adsb\.lol/.*").mock(return_value=httpx.Response(429, headers={"retry-after": "0"}))
    r = await A.ADSBLol().fetch_bbox((-77, 36, -76, 37)); assert r.error and "429" in r.error and r.complete is False

@pytest.mark.asyncio
@respx.mock
async def test_retry_with_backoff_then_success(tmp_path, monkeypatch):
    monkeypatch.setattr("geofusion.config.CACHE", tmp_path); monkeypatch.setattr(http, "ALLOWED_HOSTS", {**http.ALLOWED_HOSTS, "api.weather.gov": 0.0})
    route = respx.get("https://api.weather.gov/x").mock(side_effect=[httpx.Response(502), httpx.Response(200, json={"ok": 1})])
    import asyncio; orig = asyncio.sleep
    async def fast(s): await orig(0)
    monkeypatch.setattr(http.asyncio, "sleep", fast)
    body, meta = await http.get("https://api.weather.gov/x", retries=2); assert json.loads(body) == {"ok": 1} and route.call_count == 2

@pytest.mark.asyncio
async def test_ssrf_guard_blocks_unlisted_hosts_and_schemes():
    for url in ("https://evil.example.com/x", "http://169.254.169.254/latest/meta-data", "http://localhost:8765/api", "file:///etc/passwd", "https://127.0.0.1.evil.com/", "ftp://api.weather.gov/x"):
        with pytest.raises(http.HostNotAllowed): await http.get(url)

@pytest.mark.asyncio
@respx.mock
async def test_oversize_response_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr("geofusion.config.CACHE", tmp_path); monkeypatch.setattr(http, "ALLOWED_HOSTS", {**http.ALLOWED_HOSTS, "api.weather.gov": 0.0})
    respx.get("https://api.weather.gov/big").mock(return_value=httpx.Response(200, content=b"x" * 5000))
    with pytest.raises(http.UpstreamError): await http.get("https://api.weather.gov/big", max_bytes=1000, retries=0)

def test_cache_quota_prunes_oldest(tmp_path, monkeypatch):
    monkeypatch.setattr("geofusion.config.CACHE", tmp_path)
    import os, time
    for i in range(5):
        p = tmp_path / f"f{i}"; p.write_bytes(b"x" * 1000); os.utime(p, (time.time() - 100 + i, time.time() - 100 + i))
    freed = http.prune_cache(2500); assert freed >= 2000 and http.cache_usage() <= 2500 and (tmp_path / "f4").exists() and not (tmp_path / "f0").exists()

def test_bbox_validation():
    for b in [(-181, 0, 0, 1), (0, 0, -1, 1), (0, 5, 1, 4), (0, 0, 1, 91)]:
        with pytest.raises(ValueError): validate_bbox(b)

def test_timestamp_precedence_provider_time_over_retrieval():
    # observed_at is the provider's observation time; retrieved_at is separate and later
    doc = J("adsblol_point.json"); r = utcnow(); o = A.normalize_adsblol(doc, r)[0]
    assert o.observed_at < o.retrieved_at and o.retrieved_at == r

@pytest.mark.asyncio
@respx.mock
async def test_empty_but_successful_fetch_is_live_not_unavailable(tmp_path, monkeypatch):
    monkeypatch.setattr("geofusion.config.CACHE", tmp_path); monkeypatch.setattr(http, "ALLOWED_HOSTS", {**http.ALLOWED_HOSTS, "earthquake.usgs.gov": 0.0})
    respx.get(url__regex=r"https://earthquake\.usgs\.gov/.*").mock(return_value=httpx.Response(200, json={"type": "FeatureCollection", "metadata": {"count": 0}, "features": []}))
    r = await H.USGSEarthquakes().fetch_bbox((-77, 36, -75, 38), days=1)
    assert r.error is None and r.observations == [] and r.state == DataState.live and r.complete is True      # a real answer: nothing matched

def test_nws_area_codes_for_viewport():
    from geofusion.app import nws_areas_for_bbox
    a = nws_areas_for_bbox((-77.5, 36.5, -75.5, 38.0)); assert "VA" in a and "AM" in a and "CA" not in a and "TX" not in a
    b = nws_areas_for_bbox((-123, 37, -121, 39)); assert "CA" in b and "PZ" in b and "VA" not in b

@pytest.mark.asyncio
@respx.mock
async def test_redirect_to_unlisted_host_is_blocked(tmp_path, monkeypatch):
    monkeypatch.setattr("geofusion.config.CACHE", tmp_path); monkeypatch.setattr(http, "ALLOWED_HOSTS", {**http.ALLOWED_HOSTS, "api.weather.gov": 0.0})
    respx.get("https://api.weather.gov/redir").mock(return_value=httpx.Response(302, headers={"location": "http://169.254.169.254/latest/meta-data"}))
    with pytest.raises(http.HostNotAllowed): await http.get("https://api.weather.gov/redir", retries=0)
    respx.get("https://api.weather.gov/ok-redir").mock(return_value=httpx.Response(302, headers={"location": "https://api.weather.gov/final"}))
    respx.get("https://api.weather.gov/final").mock(return_value=httpx.Response(200, json={"ok": True}))
    body, _ = await http.get("https://api.weather.gov/ok-redir", retries=0); assert json.loads(body) == {"ok": True}

def test_nhc_forecast_products_are_labelled_forecast_not_observation():
    import geopandas as gpd
    storm = json.loads((FX / "nhc_storm.json").read_text()); L = {k: gpd.read_file(FX / f"nhc_{k}.geojson") for k in ("cone", "track", "points")}
    obs = H.normalize_nhc_forecast(L, storm, utcnow())
    cone = [o for o in obs if o.props["product"] == "forecast cone"]; trk = [o for o in obs if o.props["product"] == "forecast track"]; pts = [o for o in obs if "position" in o.props["product"]]
    assert cone and trk and pts and cone[0].geometry["type"] in ("Polygon", "MultiPolygon") and trk[0].geometry["type"] in ("LineString", "MultiLineString")
    assert all(o.state == DataState.forecast for o in cone + trk) and "NOT the area of impacts" in cone[0].props["note"]
    assert {o.props["product"] for o in pts} <= {"analysis position", "forecast position"} and all(o.state == DataState.forecast for o in pts if o.props["product"] == "forecast position")
    assert all(o.props["forecast_hour"] is None or o.props["forecast_hour"] >= 0 for o in pts)

# ------------------------------------------------------------------ nowCOAST (curated display overlays)
def test_nowcoast_capabilities_parse_curated_layers_frames_and_age():
    from geofusion.adapters import nowcoast as N
    xml = (FX / "nowcoast_capabilities.xml").read_text(); now = datetime(2026, 10, 20, 20, 30, tzinfo=timezone.utc)
    f = N.parse_capabilities(xml, now)
    assert set(f) == set(N.CATALOG)                                   # every curated layer is advertised, nothing else is claimed
    r = f["radar"]; assert r["latest_frame"].startswith("2026-10-20T20:") and r["frames"] and r["age_min"] is not None and r["age_min"] < 30 and not r["stale"]
    old = N.parse_capabilities(xml, now + timedelta(hours=3)); assert old["radar"]["stale"] and old["goes_ir"]["stale"]       # a frame 3 h old is flagged stale
    assert f["warnings"]["latest_frame"] is None and f["warnings"]["age_min"] is None                                       # untimed layer: no invented timestamp
    assert N.tile_template("a:b", "2026-01-01T00:00:00Z").startswith("https://nowcoast.noaa.gov/") and "{bbox-epsg-3857}" in N.tile_template("a:b")

def test_nowcoast_time_extent_ranges_expand():
    from geofusion.adapters import nowcoast as N
    assert N._expand("2026-01-01T00:00:00Z/2026-01-01T00:20:00Z/PT5M") == ["2026-01-01T00:00:00Z", "2026-01-01T00:05:00Z", "2026-01-01T00:10:00Z", "2026-01-01T00:15:00Z", "2026-01-01T00:20:00Z"]
    assert N._expand("a, b ,c") == ["a", "b", "c"]

@pytest.mark.asyncio
@respx.mock
async def test_nowcoast_outage_and_stale_cache(tmp_path, monkeypatch):
    from geofusion.adapters import nowcoast as N
    monkeypatch.setattr("geofusion.config.CACHE", tmp_path); monkeypatch.setattr(http, "ALLOWED_HOSTS", {**http.ALLOWED_HOSTS, "nowcoast.noaa.gov": 0.0})
    async def fast(s): return None
    monkeypatch.setattr(http.asyncio, "sleep", fast)
    respx.get(url__regex=r"https://nowcoast\.noaa\.gov/.*").mock(return_value=httpx.Response(503))
    d = await N.layers_status(); assert d["state"] == "unavailable" and d["error"] and all(not l["available"] and l["problem"] == "service unreachable" for l in d["layers"])
    respx.get(url__regex=r"https://nowcoast\.noaa\.gov/.*").mock(return_value=httpx.Response(200, text=(FX / "nowcoast_capabilities.xml").read_text()))
    ok = await N.layers_status(); assert ok["state"] == "live" and sum(l["available"] for l in ok["layers"]) == len(N.CATALOG)
    import os, time
    for f in tmp_path.rglob("*"):
        if f.is_file(): os.utime(f, (time.time() - 1800, time.time() - 1800))
    respx.get(url__regex=r"https://nowcoast\.noaa\.gov/.*").mock(return_value=httpx.Response(503))
    st = await N.layers_status(); assert st["state"] == "cached" and st["stale_cache_age_min"] >= 29 and any(l["available"] for l in st["layers"])
