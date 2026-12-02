"""Failure-mode tests: network down (offline start), stale cache, disconnected AIS stream, unavailable imagery model, rate limit."""
import asyncio, json, os, time, pytest, respx, httpx
from pathlib import Path
from geofusion import http, config
from geofusion.adapters import hazards as H, maritime as M
from geofusion.models import DataState

CARDS = ["aviation_weather", "maritime_weather", "wildfire_exposure", "quake_infrastructure", "population_insights", "electoral_geography", "infrastructure_resilience", "computer_vision"]

def test_all_eight_cards_work_with_the_network_completely_down(client, monkeypatch):
    async def down(*a, **k): raise http.UpstreamError("network unreachable (simulated)")
    monkeypatch.setattr(http, "get", down); monkeypatch.setattr(http, "get_json", down)
    from geofusion import ollama
    async def no_ollama(*a, **k): return {"up": False, "model_present": False, "models": [], "model": "x"}
    monkeypatch.setattr(ollama, "available", no_ollama)
    for k in CARDS:
        r = client.post(f"/api/run/card/{k}", json={}); assert r.status_code == 200, (k, r.text[:200]); b = r.json()
        assert b["metrics"] and not (b["degraded"] and b["degraded"]["component"] == "workflow"), k
    # live refresh with the network down falls back to the cached snapshot and says so
    b = client.post("/api/run/card/aviation_weather", json={"mode": "live"}).json()
    assert b["mode"] == "offline" and b["data_state"] == "cached" and any("Live refresh failed" in w and "not evidence" in w for w in b["warnings"])
    # live endpoints report unavailable (never an empty success)
    r = client.get("/api/live/earthquakes", params={"bbox": "-125,32,-114,42"}).json(); assert r["error"] and r["state"] == "unavailable" and r["complete"] is False

@pytest.mark.asyncio
@respx.mock
async def test_stale_cache_served_and_labelled_when_provider_down(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CACHE", tmp_path); monkeypatch.setattr(http, "ALLOWED_HOSTS", {**http.ALLOWED_HOSTS, "earthquake.usgs.gov": 0.0})
    fx = (Path(__file__).parent / "fixtures/usgs_events.json").read_text()
    respx.get(url__regex=r"https://earthquake\.usgs\.gov/.*").mock(return_value=httpx.Response(200, text=fx))
    adapter = H.USGSEarthquakes(); a = await adapter.fetch_bbox((-180, -60, 180, 60), days=7); assert a.observations and a.state != DataState.unavailable
    # age the cache past ttl, then take the provider down
    for f in tmp_path.rglob("*"):
        if f.is_file(): os.utime(f, (time.time() - 3600, time.time() - 3600))
    respx.get(url__regex=r"https://earthquake\.usgs\.gov/.*").mock(return_value=httpx.Response(503))
    async def fast(s): return None
    monkeypatch.setattr(http.asyncio, "sleep", fast)
    b = await adapter.fetch_bbox((-180, -60, 180, 60), days=7)
    assert b.observations and b.state == DataState.cached and any("stale cache" in w for w in b.warnings) and all("stale_cache" in o.quality_flags for o in b.observations)

@pytest.mark.asyncio
async def test_ais_stream_disconnect_is_reported_not_swallowed(monkeypatch):
    monkeypatch.setattr("geofusion.config.secret", lambda n: "test-key")
    import websockets
    class Dead:
        async def __aenter__(self): raise ConnectionRefusedError("stream closed")
        async def __aexit__(self, *a): return False
    monkeypatch.setattr(websockets, "connect", lambda *a, **k: Dead())
    r = await M.AISStream().fetch_bbox((-77, 36, -75, 38), seconds=2)
    assert r.state == DataState.unavailable and r.complete is False and r.observations == [] and "absence" in " ".join(r.warnings).lower()

@pytest.mark.asyncio
async def test_ais_stream_reconnects_with_backoff_joins_static_data_and_bounds_subscription(monkeypatch):
    """Local fake AIS server: drops the first connection after some messages, serves more on the second. Verifies reconnect + static join + bounded bbox subscription."""
    import websockets
    monkeypatch.setattr("geofusion.config.secret", lambda n: "k-test-123")
    subs = []
    def pos(mmsi, lat, lon, name=None):
        return json.dumps({"MessageType": "PositionReport", "MetaData": {"MMSI": mmsi, "ShipName": name or "", "time_utc": "2026-10-19 23:50:00.0 +0000 UTC"}, "Message": {"PositionReport": {"Sog": 6.0, "Cog": 80, "TrueHeading": 81, "Latitude": lat, "Longitude": lon}}})
    static = json.dumps({"MessageType": "ShipStaticData", "MetaData": {"MMSI": 366111111}, "Message": {"ShipStaticData": {"UserID": 366111111, "Name": "SEA TEST", "Type": 70, "Destination": "NORFOLK ", "CallSign": "WXYZ"}}})
    conns = {"n": 0}
    async def handler(ws):
        conns["n"] += 1; subs.append(json.loads(await ws.recv()))
        if conns["n"] == 1:
            await ws.send(pos(366111111, 36.9, -76.3)); await ws.send(static); await ws.send(pos(366222222, 37.0, -76.2)); await ws.close(code=1011)       # abrupt drop
        else:
            await ws.send(pos(366333333, 36.95, -76.25)); await asyncio.sleep(10)          # stays open past the collection window
    async with websockets.serve(handler, "127.0.0.1", 0) as srv:
        port = srv.sockets[0].getsockname()[1]
        r = await M.AISStream().fetch_bbox((-77, 36, -75, 38), seconds=3, url=f"ws://127.0.0.1:{port}", backoff=(0.05,))
    ids = {o.external_id for o in r.observations}; assert ids == {"366111111", "366222222", "366333333"}, ids
    a = next(o for o in r.observations if o.external_id == "366111111"); assert a.props["name"] == "SEA TEST" and a.props["destination_self_reported"] == "NORFOLK" and a.props["static_joined"] is True
    assert r.raw_meta["reconnects"] == 1 and r.raw_meta["static_joined"] == 1 and r.complete is False and any("reconnected with exponential backoff" in w for w in r.warnings) and any("self-reported" in w for w in r.warnings)
    assert conns["n"] == 2 and all(sub["BoundingBoxes"] == [[[36, -77], [38, -75]]] for sub in subs) and subs[0]["APIKey"] == "k-test-123"
    assert "k-test-123" not in r.model_dump_json()           # the key never appears in results

@pytest.mark.asyncio
async def test_ais_stream_gives_up_after_bounded_reconnects(monkeypatch):
    monkeypatch.setattr("geofusion.config.secret", lambda n: "k")
    import websockets
    async def handler(ws): await ws.close(code=1011)
    async with websockets.serve(handler, "127.0.0.1", 0) as srv:
        port = srv.sockets[0].getsockname()[1]
        r = await M.AISStream().fetch_bbox((-77, 36, -75, 38), seconds=8, url=f"ws://127.0.0.1:{port}", backoff=(0.01,))
    assert r.state == DataState.unavailable and "reconnect attempt" in (r.error or "") and r.observations == []

@pytest.mark.asyncio
async def test_ais_stream_override_url_is_ignored_for_non_local_hosts(monkeypatch):
    monkeypatch.setattr("geofusion.config.secret", lambda n: "k")
    import websockets; seen = {}
    class Dead:
        def __init__(self, u): seen["url"] = u
        async def __aenter__(self): raise ConnectionRefusedError()
        async def __aexit__(self, *a): return False
    monkeypatch.setattr(websockets, "connect", lambda u, **k: Dead(u))
    await M.AISStream().fetch_bbox((-77, 36, -75, 38), seconds=1, url="wss://evil.example/stream", backoff=(0.01,))
    assert seen["url"] == "wss://stream.aisstream.io/v0/stream"

@pytest.mark.asyncio
async def test_ais_stream_partial_messages_then_disconnect_keeps_valid_ones(monkeypatch):
    monkeypatch.setattr("geofusion.config.secret", lambda n: "test-key")
    import websockets
    msg = json.dumps({"MessageType": "PositionReport", "MetaData": {"MMSI": 366123456, "ShipName": "TEST", "time_utc": "2026-10-19 23:50:00.0 +0000 UTC"}, "Message": {"PositionReport": {"Sog": 5.1, "Cog": 90, "TrueHeading": 91, "Latitude": 36.9, "Longitude": -76.3}}})
    class WS:
        def __init__(self): self.n = 0
        async def __aenter__(self): return self
        async def __aexit__(self, *a): return False
        async def send(self, m): self.sent = json.loads(m)
        async def recv(self):
            self.n += 1
            if self.n == 1: return msg
            raise websockets.ConnectionClosedError(None, None)
    monkeypatch.setattr(websockets, "connect", lambda *a, **k: WS())
    r = await M.AISStream().fetch_bbox((-77, 36, -75, 38), seconds=3, backoff=(0.01,))
    # a closed stream after some data: the valid vessel is kept, but the result is flagged incomplete (via failed()) rather than presented as full coverage
    assert r.observations and r.observations[0].external_id == "366123456".zfill(9) and r.complete is False and any("dropped" in w and "Coverage in this window is partial" in w for w in r.warnings)

def test_missing_detection_model_degrades_gracefully(client, monkeypatch):
    from geofusion.cv import detector as DET
    monkeypatch.setattr(DET, "MODEL_PATH", Path("/nonexistent/yolox.onnx")); DET._sess = None
    b = client.post("/api/run/card/computer_vision", json={}).json()
    assert b["degraded"]["state"] == "unavailable" and "model" in b["degraded"]["message"] and b["data_state"] == "unavailable"
    import io; from PIL import Image
    buf = io.BytesIO(); Image.new("RGB", (100, 100)).save(buf, "PNG")
    r = client.post("/api/cv/detect", files={"file": ("a.png", buf.getvalue(), "image/png")}); assert r.status_code == 503 and "model" in r.text.lower()

@pytest.mark.asyncio
async def test_ais_key_readiness_end_to_end_via_api_with_secrets_file(client, tmp_path, monkeypatch):
    """Drop a key into data/runtime/secrets.json (no code/config change) → Sources shows it ready → Live Map AIS layer returns vessels and can open a case."""
    import websockets
    from geofusion import config
    monkeypatch.delenv("AISSTREAM_API_KEY", raising=False)
    monkeypatch.setattr(config, "RUNTIME", tmp_path); (tmp_path / "secrets.json").write_text(json.dumps({"AISSTREAM_API_KEY": "file-key-xyz"}))
    assert config.secret("AISSTREAM_API_KEY") == "file-key-xyz"
    src = client.get("/api/sources").json(); a = next(x for x in src["adapters"] if x["id"] == "aisstream"); assert a["auth_status"] == "ok" and "file-key-xyz" not in json.dumps(src)
    def pos(m, la, lo): return json.dumps({"MessageType": "PositionReport", "MetaData": {"MMSI": m, "ShipName": "VESSEL", "time_utc": "2026-10-20 12:00:00.0 +0000 UTC"}, "Message": {"PositionReport": {"Sog": 4.0, "Cog": 10, "TrueHeading": 11, "Latitude": la, "Longitude": lo}}})
    async def handler(ws):
        await ws.recv(); await ws.send(pos(366000001, 36.95, -76.3)); await ws.send(pos(366000002, 36.97, -76.25)); await asyncio.sleep(6)
    async with websockets.serve(handler, "127.0.0.1", 0) as srv:
        port = srv.sockets[0].getsockname()[1]
        monkeypatch.setattr(M.AISSTREAM, "url", f"ws://127.0.0.1:{port}")
        import functools; orig = M.AISStream.fetch_bbox; monkeypatch.setattr(M.AISStream, "fetch_bbox", functools.partialmethod(lambda self, bbox, **k: orig(self, bbox, **{**k, "seconds": 2})))
        r = await asyncio.get_event_loop().run_in_executor(None, lambda: client.get("/api/live/ais", params={"bbox": "-76.6,36.7,-75.9,37.2"}).json())
    assert r["error"] is None and r["count"] == 2 and r["spec"]["id"] == "ais" and r["complete"] is False and any("incomplete" in w for w in r["warnings"])
