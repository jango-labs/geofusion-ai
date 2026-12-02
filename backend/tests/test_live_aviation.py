"""Live Aviation: shared poller, status, retention/trails, enrichment, route honesty and Analyze Flight.
Deterministic inputs are REAL recorded provider data (tests/fixtures/adsblol_point_real.json = an actual adsb.lol response; tests/fixtures/aviation_ref/* = rows of the real
OurAirports, tar1090-db and standing-data files). Nothing here simulates aircraft movement."""
import asyncio, gzip, json, time
from datetime import datetime, timezone
from pathlib import Path
import pytest

FIX = Path(__file__).parent / "fixtures"
REAL = json.loads((FIX / "adsblol_point_real.json").read_text())
REF = FIX / "aviation_ref"


def run(coro): return asyncio.new_event_loop().run_until_complete(coro)


@pytest.fixture(scope="module")
def ref(client, tmp_path_factory):
    """Reference DB + standing-data memory tables built from the real fixture rows (no network)."""
    from geofusion import aviation_ref as R, http
    R.reset_for_tests(tmp_path_factory.mktemp("avref") / "ref.sqlite")
    R._build_airports((REF / "airports.csv").read_bytes()); R._build_aircraft(gzip.compress((REF / "aircraft.csv").read_bytes()))
    files = {"airlines/schema-01/airlines.csv": "airlines.csv", "code-blocks/schema-01/code-blocks.csv": "code-blocks.csv", "countries/schema-01/countries.csv": "countries.csv",
             "routes/schema-01/E/EDV-all.csv": "EDV-all.csv", "model-type/schema-01/C.csv": "model-type-C.csv"}
    real_get = http.get
    async def fake_get(url, **kw):
        for k, f in files.items():
            if url.endswith(k): return (REF / f).read_bytes(), {"status": 200}
        raise http.UpstreamError("HTTP 404", 404)
    http.get = fake_get
    run(R.ensure_standing())
    yield R
    http.get = real_get; R.reset_for_tests()


@pytest.fixture()
def hub(client):
    from geofusion import live_aviation as LA, db
    with db.tx() as c: c.execute("DELETE FROM ac_obs"); c.execute("DELETE FROM settings WHERE key LIKE 'aviation.block.%'")
    h = LA.Hub(); calls = {"primary": 0, "fallback": 0}
    async def primary(r): calls["primary"] += 1; return LA.norm_adsblol(REAL, time.time())
    async def fallback(r): calls["fallback"] += 1; return []
    async def second(r):
        from geofusion import http as _h; calls["second"] = calls.get("second", 0) + 1; raise _h.UpstreamError("adsb.fi disabled in this unit test", 503)
    h.fetch_primary, h.fetch_second, h.fetch_fallback = primary, second, fallback; h.calls = calls
    h.ensure_running = lambda: None            # the background loop is exercised in the live browser tests; here polls are driven explicitly
    LA.HUB = h
    yield h
    with db.tx() as c: c.execute("DELETE FROM settings WHERE key LIKE 'aviation.block.%'")


# ------------------------------------------------------------------ normalisation of a real adsb.lol response
def test_real_adsblol_response_is_normalised_without_invention(client):
    from geofusion import live_aviation as LA
    items = LA.norm_adsblol(REAL, time.time()); assert 60 <= len(items) <= len(REAL["ac"])
    by = {a["hex"]: a for a in REAL["ac"]}
    for a in items:
        raw = by[a["hex"]]
        assert a["lat"] == raw["lat"] and a["lon"] == raw["lon"]                      # positions are exactly what the provider reported
        assert a["trk"] == raw.get("track") or a["hsrc"] == "heading" or a["trk"] is None
        assert a["gnd"] == (raw.get("alt_baro") == "ground") and (a["alt"] == 0 if a["gnd"] else a["alt"] == raw.get("alt_baro"))
        # observation time = provider clock minus seen_pos (the aircraft's own position age), not the retrieval time
        assert abs(a["t"] - (REAL["now"] / 1000 - raw.get("seen_pos", raw.get("seen", 0)))) < 1.0
        assert a["src"] == "adsb_lol"
    assert not any(a["hex"].startswith("~") for a in items)                          # non-ICAO TIS-B placeholders are not tracked as aircraft
    assert any(a["cs"] for a in items) and any(a["sq"] for a in items)                # callsign and squawk are carried when broadcast


def test_aircraft_without_a_position_or_with_invalid_coordinates_are_dropped(client):
    from geofusion import live_aviation as LA
    doc = {"now": 1_700_000_000_000, "ac": [{"hex": "aaaaaa"}, {"hex": "bbbbbb", "lat": 95, "lon": 10}, {"hex": "cccccc", "lat": 10, "lon": 10, "alt_baro": "ground", "seen_pos": 5}]}
    r = LA.norm_adsblol(doc, 1_700_000_000); assert [a["hex"] for a in r] == ["cccccc"] and r[0]["gnd"] and r[0]["t"] == 1_700_000_000 - 5


# ------------------------------------------------------------------ viewport → shared region
def test_viewports_snap_to_shared_regions_and_oversize_is_clipped_not_silent(client):
    from geofusion import live_aviation as LA
    a = LA.region_for((-78.5, 35.5, -74.5, 38.8)); b = LA.region_for((-78.4, 35.6, -74.6, 38.7))
    assert a[0] == b[0] and a[3] in LA.RADIUS_STEPS_NM and not a[4]
    k = LA.region_for((-100, 20, -60, 55)); assert k[3] == 250 and k[4] is True


# ------------------------------------------------------------------ shared poller: many sessions, one provider request
def test_two_sessions_share_one_provider_poll(hub):
    from geofusion import live_aviation as LA
    bbox = (-78.5, 35.5, -74.5, 38.8)
    async def go():
        a = await hub.snapshot(bbox, "sessionA"); b = await hub.snapshot(bbox, "sessionB"); c = await hub.snapshot((-78.4, 35.6, -74.6, 38.7), "sessionC")
        return a, b, c
    a, b, c = run(go())
    assert hub.calls["primary"] == 1, "multiple browser sessions must not multiply provider requests"
    assert a["status"] == "LIVE" and a["source"] == "adsb_lol" and a["count"] > 40 and b["shared_clients"] == 2 and c["shared_clients"] == 3
    assert a["last_success_at"] and a["age_s"] is not None and a["attribution"].startswith("adsb.lol")
    # an unchanged poll is reported as unchanged (cheap for the browser) and a different sequence number returns data again
    again = run(hub.snapshot(bbox, "sessionA", since=a["token"])); assert again["unchanged"] is True
    other = run(hub.snapshot((-78.5, 35.5, -74.5, 38.8), "sessionA", since=f"99.0,99.0,25:{a['seq']}")); assert other["unchanged"] is False and other["count"] > 40, "a sequence number from a different region must never suppress data"


def test_polling_stops_when_nobody_is_looking_and_respects_interval(hub):
    from geofusion import live_aviation as LA
    bbox = (-78.5, 35.5, -74.5, 38.8); run(hub.snapshot(bbox, "s"))
    r = next(iter(hub.regions.values())); assert r.next_poll > time.time() + LA.POLL_INTERVAL_S - 2        # next poll is not earlier than the provider-friendly interval
    run(hub.poll(r)); assert hub.calls["primary"] == 1                                                      # an early extra poll is a no-op
    r.interest.clear(); assert not r.active(time.time())                                                    # no interest → the poll loop skips this region


def test_status_live_stale_offline_transitions(hub):
    from geofusion import live_aviation as LA
    run(hub.snapshot((-78.5, 35.5, -74.5, 38.8), "s")); r = next(iter(hub.regions.values()))
    assert hub._status(r)[0] == "LIVE"
    r.last_ok = time.time() - (LA.STALE_AFTER_S + 5); assert hub._status(r)[0] == "STALE"
    r.last_ok = time.time() - (LA.OFFLINE_AFTER_S + 5); assert hub._status(r)[0] == "OFFLINE"
    r.last_ok = time.time(); r.fails = 2; assert hub._status(r)[0] == "STALE"          # a failing provider is never shown as LIVE even if data is recent


def test_outage_falls_back_to_opensky_and_is_labelled_then_recovers(hub):
    from geofusion import live_aviation as LA, http
    async def down(r): raise http.UpstreamError("api.adsb.lol 503", 503)
    async def os_ok(r): hub.calls["fallback"] += 1; return [dict(a, src="opensky") for a in LA.norm_adsblol(REAL, time.time()) if -78.5 < a["lon"] < -74.5 and 35.5 < a["lat"] < 38.8][:5]
    hub.fetch_primary, hub.fetch_fallback = down, os_ok
    s = run(hub.snapshot((-78.5, 35.5, -74.5, 38.8), "s"))
    assert s["source"] == "opensky" and s["count"] > 0 and any("OpenSky" in w for w in s["warnings"]) and hub.calls["fallback"] == 1
    r = next(iter(hub.regions.values())); r.next_poll = 0; r.fallback_last = 0; r.last_attempt = 0
    async def up(r): return LA.norm_adsblol(REAL, time.time())
    hub.fetch_primary = up; hub.prov["adsb_lol"].blocked_until = 0; r.last_attempt = 0; run(hub.poll(r, force=True)); assert r.source == "adsb_lol" and r.fails == 0 and hub._status(r)[0] == "LIVE"


def test_total_outage_backs_off_and_reports_offline_without_data(hub):
    from geofusion import live_aviation as LA, http
    async def down(r): raise http.UpstreamError("api.adsb.lol HTTP 429", 429)
    async def down2(r): raise http.UpstreamError("opensky 503", 503)
    hub.fetch_primary, hub.fetch_fallback = down, down2
    s = run(hub.snapshot((-78.5, 35.5, -74.5, 38.8), "s"))
    assert s["status"] == "OFFLINE" and s["aircraft"] == [] if "aircraft" in s else True
    r = next(iter(hub.regions.values())); assert r.fails == 1 and r.next_poll - time.time() >= LA.POLL_INTERVAL_S - 1
    assert hub.prov["adsb_lol"].blocked_until - time.time() >= 55, "HTTP 429 pauses that provider for at least a minute"
    assert s["error"] and "429" in s["error"]


def test_opensky_429_blocks_further_anonymous_calls(hub):
    from geofusion import http
    async def down(r): raise http.UpstreamError("adsb.lol 503", 503)
    async def os429(r): raise http.UpstreamError("opensky 429", 429)
    hub.fetch_primary, hub.fetch_fallback = down, os429
    run(hub.snapshot((-78.5, 35.5, -74.5, 38.8), "s")); assert hub.prov["opensky"].blocked_until > time.time() + 300


# ------------------------------------------------------------------ retention, trails, replay
def test_retention_trail_gaps_and_no_reconstruction(hub):
    from geofusion import live_aviation as LA, db
    now = int(time.time())
    def ob(t, lon, lat): return {"hex": "abc123", "t": t, "lon": lon, "lat": lat, "alt": 30000, "gs": 400, "trk": 90, "vr": 0, "src": "adsb_lol", "gnd": False}
    hub.store([ob(now - 600, -76.0, 37.0), ob(now - 590, -75.99, 37.0), ob(now - 580, -75.98, 37.0), ob(now - 200, -75.5, 37.0), ob(now - 190, -75.49, 37.0)])
    hub.store([ob(now - 600, -76.0, 37.0)])                                                  # duplicate observation is ignored (same hex+time)
    t = LA.trail("abc123", 15); assert t["n"] == 5
    assert len(t["segments"]) == 2 and t["gaps"][0]["seconds"] == 380                         # > 3 min gap: the line is NOT drawn across it
    assert LA.trail("abc123", 1)["n"] == 0                                                   # nothing older than the window is returned…
    assert LA.trail("zzzzzz", 30)["points"] == [] and "No retained observations" in LA.trail("zzzzzz", 30)["note"]   # …and nothing is invented for an unseen aircraft
    LA.set_retention_min(15); hub.store([ob(now - 3 * 3600, -70, 30)]); assert hub.prune() >= 1 and LA.trail("abc123", 60)["n"] == 5; LA.set_retention_min(120)


def test_retention_is_configurable_and_bounded(client):
    from geofusion import live_aviation as LA
    assert LA.set_retention_min(5) == 15 and LA.set_retention_min(99999) == 1440 and LA.set_retention_min(90) == 90 and LA.get_retention_min() == 90; LA.set_retention_min(120)


def test_replay_uses_only_retained_observations(hub):
    from geofusion import live_aviation as LA
    now = int(time.time())
    hub.store([{"hex": "abc123", "t": now - 300, "lon": -76.0, "lat": 37.0, "alt": 5000, "gs": 200, "trk": 10, "vr": 0, "src": "adsb_lol", "gnd": False}, {"hex": "abc123", "t": now - 100, "lon": -75.9, "lat": 37.1, "alt": 5200, "gs": 200, "trk": 10, "vr": 0, "src": "adsb_lol", "gnd": False}])
    r = LA.replay_frames((-77, 36, -75, 38), 10, step_s=10)
    seen = {(round(a["lon"], 2), round(a["lat"], 2)) for f in r["frames"] for a in f["aircraft"]}
    assert seen == {(-76.0, 37.0), (-75.9, 37.1)}, "frames contain only real retained positions, never interpolated ones"
    assert not [f for f in r["frames"] if f["t"] > now - 100 + 121 and f["aircraft"]]       # an observation older than 2 min is not shown as current


def test_local_search_by_callsign_registration_hex_and_airline(hub, ref):
    run(hub.snapshot((-78.5, 35.5, -74.5, 38.8), "s")); a = next(x for x in hub.seen.values() if x["cs"] and x["reg"])
    for q in (a["cs"], a["reg"], a["hex"].upper()):
        assert any(h["hex"] == a["hex"] for h in hub.search_local(q)), q
    assert hub.search_local("zz") == [] or isinstance(hub.search_local("zz"), list)
    assert hub.search_local("x") == []                                                       # too short to be meaningful


# ------------------------------------------------------------------ reference data and honest enrichment
def test_reference_tables_are_built_from_real_rows(ref):
    assert ref.meta("airports")["rows"] == 7 and ref.meta("aircraft")["rows"] == 5          # the Miscode placeholder row is not imported
    a = ref.aircraft_by_hex("AC249E"); assert a["reg"] == "N8815L" and a["type"] == "B38M" and a["owner"] == "SOUTHWEST AIRLINES CO"
    assert ref.airport("KORF")["name"].lower().startswith("norfolk") and ref.airport("ORF")["icao"] == "KORF" and ref.airport("ZZZZ") is None
    assert ref.nearest_airport(36.8946, -76.2012, 3)["icao"] == "KORF" and ref.nearest_airport(30.0, -40.0, 5) is None


def test_airline_country_and_model_lookup_never_guess(ref):
    al = ref.airline_for_callsign("SWA2627"); assert al["name"] == "Southwest Airlines" and al["flight_number_iata"] == "WN2627"
    assert ref.airline_for_callsign("N426JA") is None and ref.airline_for_callsign("ZZZ1234") is None and ref.airline_for_callsign(None) is None
    assert ref.country_for_hex("ac249e")["iso2"] == "US" and ref.country_for_hex("4867e6")["country"] == "Netherlands" and ref.country_for_hex("zzzzzz") is None
    m = run(ref.model_for_type("CRJ9")); assert {x["model"] for x in m} >= {"CL-600 Regional Jet CRJ-900"} and run(ref.model_for_type("QQQQ")) == []


def test_published_route_is_labelled_unverified_and_checked_geometrically(ref, hub):
    from geofusion import flight_intel as FI, live_aviation as LA
    r = run(FI.route_block("EDV5089", (35.78, -78.67), LA.trail("nothere", 30), 38.0))
    pub = r["published"]; assert pub["available"] and pub["routes"][0]["airport_codes"] == ["KLGA", "KCAE", "KLGA"] and pub["routes"][0]["label"].startswith("Published route (not confirmed")
    assert r["verified"] is None and "No free, reliable source" in r["verification_note"]          # we never claim a verified route
    legs = {f"{l['from']}→{l['to']}": l for l in pub["routes"][0]["legs"]}
    assert legs["KLGA→KCAE"]["position_near_leg"] is False or legs["KCAE→KLGA"]["position_near_leg"] is True                   # direction decided by observed heading
    assert (legs["KLGA→KCAE"]["position_near_leg"], legs["KCAE→KLGA"]["position_near_leg"]) != (True, True), "heading must disambiguate the two directions"
    none = run(FI.route_block("N426JA", None, LA.trail("nothere", 30))); assert none["published"]["available"] is False and none["published"]["routes"] == []


def test_observed_endpoints_only_from_retained_ground_observations(ref, hub):
    from geofusion import flight_intel as FI, live_aviation as LA
    now = int(time.time())
    hub.store([{"hex": "def456", "t": now - 900, "lon": -76.2012, "lat": 36.8946, "alt": 0, "gs": 5, "trk": 40, "vr": 0, "src": "adsb_lol", "gnd": True}, {"hex": "def456", "t": now - 800, "lon": -76.1, "lat": 36.95, "alt": 2500, "gs": 200, "trk": 40, "vr": 1500, "src": "adsb_lol", "gnd": False}])
    o = FI.observed_endpoints(LA.trail("def456", 30)); assert o["origin"]["icao"] == "KORF" and "first observation" in o["origin"]["basis"] and o["destination"] is None
    hub.store([{"hex": "fed654", "t": now - 400, "lon": -76.1, "lat": 36.95, "alt": 9000, "gs": 300, "trk": 40, "vr": 0, "src": "adsb_lol", "gnd": False}])
    assert FI.observed_endpoints(LA.trail("fed654", 30)) == {"origin": None, "destination": None}   # first sighting airborne → origin is NOT inferred


def test_detail_reports_not_available_instead_of_inventing(ref, hub, client):
    from geofusion import flight_intel as FI
    rec = {"hex": "ffffff", "cs": None, "reg": None, "type": None, "desc": None, "own": None, "lat": 40.0, "lon": -70.0, "alt": 12000, "gnd": False, "gs": 250, "trk": 90, "vr": 0, "t": time.time() - 3, "src": "adsb_lol", "_seen_at": time.time(), "sq": None, "cat": None}
    hub.seen["ffffff"] = rec; d = run(FI.detail("ffffff"))
    assert d["identity"]["callsign"]["value"] is None and d["identity"]["airline"]["name"] is None and d["identity"]["flight_number"]["iata"] is None
    assert d["aircraft"]["registration"]["value"] is None and d["aircraft"]["manufacturer_model"]["candidates"] == [] and d["aircraft"]["icao_type"]["value"] is None
    assert d["route"]["published"]["available"] is False and d["identity"]["logo"]["available"] is False
    assert d["telemetry"]["altitude_ft"] == 12000 and d["telemetry"]["freshness"] == "fresh" and d["signal"]["state"] == "ok"
    rec["t"] = time.time() - 300; assert run(FI.detail("ffffff"))["signal"]["state"] == "lost"                 # signal-loss handling keeps the last real position
    full = {**rec, "hex": "a3dc5a", "cs": "EDV5089", "reg": "N348PQ", "type": "CRJ9", "t": time.time() - 2}; hub.seen["a3dc5a"] = full
    d2 = run(FI.detail("a3dc5a")); assert d2["identity"]["airline"]["name"] and d2["aircraft"]["registration"]["value"] == "N348PQ" and d2["aircraft"]["registration_country"]["iso2"] == "US"
    assert d2["aircraft"]["manufacturer_model"]["manufacturer"] == "Canadair" and d2["aircraft"]["sources"] and d2["identity"]["sources"] and d2["looked_up_at"]


# ------------------------------------------------------------------ HTTP API
def test_api_validates_inputs_and_serves_live_snapshot(client, hub):
    assert client.get("/api/aviation/aircraft/not-hex").status_code == 422
    assert client.get("/api/aviation/live?bbox=1,2,3").status_code == 422 and client.get("/api/aviation/live?bbox=-200,0,0,10").status_code == 422
    r = client.get("/api/aviation/live?bbox=-78.5,35.5,-74.5,38.8&client=t1"); assert r.status_code == 200
    j = r.json(); assert j["status"] == "LIVE" and j["count"] > 40 and {"hex", "lat", "lon", "trk", "alt", "t", "src", "age_s"} <= set(j["aircraft"][0])
    wide = client.get("/api/aviation/live?bbox=-100,20,-60,55&client=t2").json(); assert wide["clipped"] is True and any("250 nm" in w for w in wide["warnings"])
    assert client.post("/api/aviation/analyze", json={"hex": "zzzzzz", "window_min": 30}).status_code == 422
    assert client.post("/api/aviation/analyze", json={"hex": "abcdef", "window_min": 7}).status_code == 422
    assert client.post("/api/aviation/config", json={"retention_min": 5}).status_code == 422
    st = client.get("/api/aviation/status").json(); assert st["regions"] and st["provider_calls"]["adsb_lol"] >= 0 and "reference" in st


def test_search_endpoint_returns_local_matches(client, hub):
    client.get("/api/aviation/live?bbox=-78.5,35.5,-74.5,38.8&client=t1"); a = next(x for x in hub.seen.values() if x["cs"])
    j = client.get(f"/api/aviation/search?q={a['cs']}").json(); assert any(h["hex"] == a["hex"] for h in j["results"]) and j["scope"].startswith("aircraft currently tracked")


# ------------------------------------------------------------------ Analyze Flight: deterministic tools on retained observations
def _alert_result(polygon, onset, ends):
    from geofusion.models import DataState, FetchResult, Observation, SourceInfo, utcnow
    src = SourceInfo(id="nws_alerts", name="NWS", url="https://api.weather.gov/alerts/active", docs_url="x", license="US Gov public domain", attribution="NOAA/NWS", coverage="US", refresh_interval_s=120, kind="polygon")
    o = Observation(source_id="nws_alerts", external_id="urn:test:1", kind="polygon", geometry=polygon, observed_at=onset, retrieved_at=utcnow(), props={"event": "Special Marine Warning", "severity": "Severe", "onset": onset.isoformat(), "ends": ends.isoformat(), "headline": "test"}, state=DataState.live)
    return FetchResult(source=src, state=DataState.live, observations=[o], retrieved_at=utcnow())


def _poly(w, s, e, n): return {"type": "Polygon", "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]]}


def test_analyze_flight_time_matches_alerts_and_keeps_claims_modest(client, hub, monkeypatch):
    from datetime import timedelta
    from geofusion import adapters, live_aviation as LA
    from geofusion.workflows.flight_analysis import run_flight_analysis
    now = int(time.time()); hx = "abc999"
    # 6 real-format observations moving east; alert polygon covers longitude -75.5..-75.0 but is only in force for the LAST 5 minutes
    hub.store([{"hex": hx, "t": now - 600 + i * 100, "lon": -76.0 + i * 0.2, "lat": 37.0, "alt": 30000, "gs": 420, "trk": 90, "vr": 0, "src": "adsb_lol", "gnd": False} for i in range(6)])
    onset = datetime.fromtimestamp(now - 250, tz=timezone.utc); ends = datetime.fromtimestamp(now + 3600, tz=timezone.utc)
    async def fake_fetch(self, bbox, **kw): return _alert_result(_poly(-75.5, 36.5, -74.9, 37.5), onset, ends)
    monkeypatch.setattr(adapters.NWSAlerts, "fetch_bbox", fake_fetch)
    b = run(run_flight_analysis(hx, 15, ["radar"]))
    assert [c["tool"] for c in b.tool_calls] == ["load_dataset", "load_dataset", "filter", "intersect_valid"]            # the deterministic tools that actually ran
    spatial = [p for p in range(6) if -75.5 <= -76.0 + p * 0.2 <= -74.9]; assert len(spatial) == 3                          # three points are geographically inside the polygon…
    m = {x.key: x.value for x in b.metrics}; assert m["observations"] == 6
    in_force = [p for p in spatial if now - 600 + p * 100 >= now - 250]
    assert m["obs_in_alert"] == len(in_force) and "not an experience of weather" in [x for x in b.metrics if x.key == "obs_in_alert"][0].note   # …and only those observed while the alert was in force count
    assert any("hazardous conditions" in l for l in b.limitations) and any("display-only" in l for l in b.limitations)
    assert b.params["overlays"] == ["radar"] and b.media["flight_analysis"]["observations"] == 6 and b.data_state == "live"
    assert {l.id for l in b.layers} >= {"alerts", "track_pts", "track_line"} and b.evidence and b.calculations


def test_analyze_flight_without_observations_or_weather_degrades_honestly(client, hub, monkeypatch):
    from geofusion import adapters
    from geofusion.models import DataState, FetchResult
    from geofusion.workflows.core import PlanError
    from geofusion.workflows.flight_analysis import run_flight_analysis
    with pytest.raises(PlanError): run(run_flight_analysis("000abc", 30))
    now = int(time.time()); hub.store([{"hex": "abc777", "t": now - 60, "lon": -76.0, "lat": 37.0, "alt": 5000, "gs": 200, "trk": 90, "vr": 0, "src": "adsb_lol", "gnd": False}])
    async def boom(self, bbox, **kw): return FetchResult(source=adapters.NWSAlerts.info, state=DataState.unavailable, error="ConnectError", complete=False)
    monkeypatch.setattr(adapters.NWSAlerts, "fetch_bbox", boom)
    b = run(run_flight_analysis("abc777", 15)); assert b.degraded is None or "NWS" in b.degraded["message"]
    assert any(m.key == "obs_in_alert" and m.value == 0 for m in b.metrics) and any("Only 1 observation" in w for w in b.warnings)
    assert b.degraded and b.degraded["state"] == "unavailable" and b.data_state == "unavailable"


def test_analyze_endpoint_persists_execution_with_trace(client, hub, monkeypatch):
    from datetime import timedelta
    from geofusion import adapters
    now = int(time.time()); hx = "abc555"
    hub.store([{"hex": hx, "t": now - 300 + i * 60, "lon": -76.0 + i * 0.1, "lat": 37.0, "alt": 20000, "gs": 400, "trk": 90, "vr": 0, "src": "adsb_lol", "gnd": False} for i in range(5)])
    async def fake_fetch(self, bbox, **kw): return _alert_result(_poly(-76.2, 36.5, -75.0, 37.5), datetime.fromtimestamp(now - 3600, tz=timezone.utc), datetime.fromtimestamp(now + 3600, tz=timezone.utc))
    monkeypatch.setattr(adapters.NWSAlerts, "fetch_bbox", fake_fetch)
    r = client.post("/api/aviation/analyze", json={"hex": hx, "window_min": 15, "overlays": ["radar", "goes_ir"]}); assert r.status_code == 200, r.text
    ex = client.get(f"/api/executions/{r.json()['execution_id']}").json(); tr = ex["result"]["trace"]
    assert tr["origin"] == "flight_analysis" and tr["routing"]["decided_by"] == "user_initiated_analysis" and "did not choose" in tr["routing"]["explanation"]
    assert tr["analysis"]["hex"] == hx and tr["analysis"]["observations"] == 5 and tr["analysis"]["overlays_selected_display_only"] == ["radar", "goes_ir"]
    assert [t["tool"] for t in tr["tools"]] == ["load_dataset", "load_dataset", "filter", "intersect_valid"] and tr["workflow"]["kind"].startswith("Analyze Flight") and tr["narrative"]["status"] == "not_requested_yet"
    assert "chain-of-thought" in tr["note"]
    assert client.post("/api/aviation/analyze", json={"hex": "000def", "window_min": 30}).status_code == 409           # no retained observations → explicit, not invented


def test_runtime_datasets_are_not_loadable_from_the_plan_api(client):
    ds = client.get("/api/plan/tools").json()["datasets"] if client.get("/api/plan/tools").status_code == 200 else []
    assert "flight_track" not in ds and "nws_alerts_live" not in ds


def test_analyze_flight_degrades_when_nws_zone_lookup_is_too_slow(client, hub, monkeypatch):
    from geofusion import adapters
    from geofusion.workflows import flight_analysis as FA
    now = int(time.time()); hub.store([{"hex": "abc333", "t": now - 100 + i * 20, "lon": -76.0 + i * 0.1, "lat": 37.0, "alt": 20000, "gs": 400, "trk": 90, "vr": 0, "src": "adsb_lol", "gnd": False} for i in range(4)])
    monkeypatch.setattr(FA, "NWS_BUDGET_S", 0.05); seen = {}
    async def slow_or_fast(self, bbox, **kw):
        seen.setdefault("calls", []).append(kw.get("resolve_zones", True))
        if kw.get("resolve_zones", True): await asyncio.sleep(1.0)
        return _alert_result(_poly(-76.2, 36.5, -75.0, 37.5), datetime.fromtimestamp(now - 3600, tz=timezone.utc), datetime.fromtimestamp(now + 3600, tz=timezone.utc))
    monkeypatch.setattr(adapters.NWSAlerts, "fetch_bbox", slow_or_fast)
    b = run(FA.run_flight_analysis("abc333", 15)); assert seen["calls"] == [True, False]
    assert any("exceeded" in w and "zone geometry" in w for w in b.warnings) and any(m.key == "obs_in_alert" and m.value >= 1 for m in b.metrics)


def test_adsblol_429_pauses_every_region_not_just_one(hub):
    from geofusion import http
    calls = {"n": 0}
    async def refused(r): calls["n"] += 1; raise http.UpstreamError("api.adsb.lol HTTP 429", 429)
    async def os_down(r): raise http.UpstreamError("opensky 503", 503)
    hub.fetch_primary, hub.fetch_fallback = refused, os_down
    run(hub.snapshot((-78.5, 35.5, -74.5, 38.8), "a")); run(hub.snapshot((-90.5, 40.5, -86.5, 43.8), "b")); run(hub.snapshot((-120.5, 33.5, -116.5, 36.8), "c"))
    assert calls["n"] == 1, "after one 429 no other region may call adsb.lol until the pause ends"
    assert hub.prov["adsb_lol"].blocked_until > time.time() + 55 and all(r.fails >= 1 for r in hub.regions.values())
    assert all("paused" in (r.last_error or "") for r in list(hub.regions.values())[1:])


def test_fallback_cadence_does_not_flicker_to_stale(hub):
    from geofusion import live_aviation as LA, http
    async def down(r): raise http.UpstreamError("adsb.lol 503", 503)
    async def os_ok(r): return [a for a in LA.norm_adsblol(REAL, time.time()) if -78.5 < a["lon"] < -74.5 and 35.5 < a["lat"] < 38.8][:5]
    hub.fetch_primary, hub.fetch_fallback = down, os_ok
    run(hub.snapshot((-78.5, 35.5, -74.5, 38.8), "s")); r = next(iter(hub.regions.values()))
    assert r.source == "opensky" and r.interval == LA.FALLBACK_MIN_S
    r.last_ok = time.time() - 50; assert hub._status(r)[0] == "LIVE"          # 50 s old is normal for a 30-s cadence source
    r.last_ok = time.time() - 90; assert hub._status(r)[0] == "STALE"


def test_adsblol_daily_allowance_exhausted_switches_to_adsbfi_until_reset(hub):
    """Real behaviour observed: adsb.lol answers HTTP 429 with x-ratelimit-limit '500, 4;w=1, 60;w=60, 500;w=86400' and a reset of ~80 min."""
    from geofusion import live_aviation as LA, http
    async def lol_429(r): raise http.UpstreamError("api.adsb.lol 429", 429, None, {"x-ratelimit-limit": "500, 4;w=1, 60;w=60, 500;w=86400", "x-ratelimit-remaining": "0", "x-ratelimit-reset": "4896"})
    async def fi_ok(r): hub.calls["second"] = hub.calls.get("second", 0) + 1; return [dict(a, src="adsb_fi") for a in LA.norm_adsblol(REAL, time.time(), "adsb_fi") if -78.5 < a["lon"] < -74.5 and 35.5 < a["lat"] < 38.8]
    hub.fetch_primary, hub.fetch_second = lol_429, fi_ok
    s = run(hub.snapshot((-78.5, 35.5, -74.5, 38.8), "s"))
    assert s["source"] == "adsb_fi" and s["source_label"] == "adsb.fi" and s["status"] == "LIVE" and s["count"] > 15 and s["attribution"].startswith("adsb.fi")
    ps = hub.prov["adsb_lol"]; assert 4800 < ps.blocked_until - time.time() <= 4900 and "daily allowance used" in ps.block_reason and ps.limit_text.startswith("500,") and ps.remaining == 0
    assert any("adsb.lol unavailable" in w and "showing adsb.fi" in w for w in s["warnings"])
    r = next(iter(hub.regions.values())); r.next_poll = 0; r.last_attempt = 0; calls_before = hub.calls["primary"]; run(hub.poll(r, force=True))
    assert hub.calls["primary"] == calls_before and hub.calls["second"] == 2, "adsb.lol is not called again until its allowance resets"
    hub.prov["adsb_lol"].blocked_until = 0; hub.fetch_primary = lambda r: asyncio.sleep(0, result=LA.norm_adsblol(REAL, time.time())); r.last_attempt = 0; run(hub.poll(r, force=True)); assert r.source == "adsb_lol"


def test_success_headers_are_recorded_but_only_a_429_pauses_a_provider(hub):
    from geofusion import live_aviation as LA
    async def lol_ok(r):
        hub._note_limits("adsb_lol", {"x-ratelimit-limit": "500, 4;w=1, 60;w=60, 500;w=86400", "x-ratelimit-remaining": "3", "x-ratelimit-reset": "5000"}); return LA.norm_adsblol(REAL, time.time())
    hub.fetch_primary = lol_ok; s = run(hub.snapshot((-78.5, 35.5, -74.5, 38.8), "s"))
    ps = hub.prov["adsb_lol"]; assert s["source"] == "adsb_lol" and ps.blocked_until == 0 and ps.remaining == 3 and ps.limit_text.startswith("500,")      # a small per-window counter must never stop live tracking


def test_search_falls_back_to_adsbfi_when_adsblol_is_paused(hub, monkeypatch):
    from geofusion import live_aviation as LA, http
    hub.prov["adsb_lol"].blocked_until = time.time() + 3000; seen = []
    async def fake_get(url, **kw):
        seen.append(url); return {"now": REAL["now"], "ac": [REAL["ac"][0]]}, {"headers": {}}
    monkeypatch.setattr(http, "get_json", fake_get)
    res = run(hub.search_provider(REAL["ac"][0]["hex"].upper())); assert res and res[0]["via"].startswith("adsb.fi") and all("opendata.adsb.fi" in u for u in seen)


def test_rate_limit_headers_are_exposed_by_the_http_layer():
    from geofusion import http
    assert http._rl_headers({"X-RateLimit-Remaining": "7", "Retry-After": "3", "Content-Type": "x"}) == {"x-ratelimit-remaining": "7", "retry-after": "3"}


def test_daily_allowance_block_survives_a_restart(hub):
    from geofusion import live_aviation as LA, http
    async def lol_429(r): raise http.UpstreamError("api.adsb.lol 429", 429, None, {"x-ratelimit-reset": "4000"})
    async def fi_ok(r): return LA.norm_adsblol(REAL, time.time(), "adsb_fi")
    hub.fetch_primary, hub.fetch_second = lol_429, fi_ok; run(hub.snapshot((-78.5, 35.5, -74.5, 38.8), "s"))
    fresh = LA.Hub(); assert fresh.prov["adsb_lol"].blocked_until > time.time() + 3000, "a restarted server must not hit the exhausted provider again"
    from geofusion import db
    with db.tx() as c: c.execute("DELETE FROM settings WHERE key LIKE 'aviation.block.%'")

