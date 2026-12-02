"""Maritime: AISStream (backend-only WebSocket, key supplied by the user) and NOAA MarineCadastre historical AIS."""
from __future__ import annotations
import asyncio, json
from datetime import datetime, timezone
from .base import Adapter, BBox, validate_bbox, bbox_area_km2
from ..models import DataState, FetchResult, Observation, SourceInfo, utcnow, valid_lonlat
from .. import config

AISSTREAM = SourceInfo(id="aisstream", name="AISStream.io WebSocket", url="wss://stream.aisstream.io/v0/stream", docs_url="https://aisstream.io/documentation",
    license="AISStream terms (free API key; beta; no SLA)", attribution="AISStream.io", coverage="Terrestrial AIS receivers only — sparse offshore; coverage varies",
    auth="key_required", refresh_interval_s=1, cadence_note="push stream; reconnect with backoff; destination is self-reported", kind="point")
MARINECAD = SourceInfo(id="marinecadastre_ais", name="NOAA/BOEM MarineCadastre AIS (historical)", url="https://marinecadastre.gov/ais/",
    docs_url="https://hub.marinecadastre.gov/pages/vesselcount", license="US Government work — public domain", attribution="BOEM & NOAA, MarineCadastre.gov",
    coverage="US waters, terrestrial+satellite AIS archive (annual lag)", refresh_interval_s=None, cadence_note="historical archive, not live", kind="point")

def norm_mmsi(v) -> str | None:
    s = str(v).strip().split(".")[0]
    return s.zfill(9) if s.isdigit() and 1 <= len(s) <= 9 else None

def normalize_ais_position(msg: dict, retrieved: datetime) -> Observation | None:
    """AISStream PositionReport / StandardClassBPositionReport."""
    meta = msg.get("MetaData", {}); mt = msg.get("MessageType"); body = (msg.get("Message") or {}).get(mt) or {}
    lat, lon = body.get("Latitude", meta.get("latitude")), body.get("Longitude", meta.get("longitude"))
    mmsi = norm_mmsi(meta.get("MMSI") or body.get("UserID"))
    if not mmsi or not valid_lonlat(lon, lat):
        return None
    # AIS sentinel values: SOG 102.3 = n/a, COG 360 = n/a, heading 511 = n/a
    sog = body.get("Sog"); cog = body.get("Cog"); hdg = body.get("TrueHeading")
    try:
        t = datetime.strptime(meta["time_utc"].split(" +")[0].split(".")[0], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    except Exception:
        t = retrieved
    age = (retrieved - t).total_seconds()
    return Observation(source_id=AISSTREAM.id, external_id=mmsi, kind="point", geometry={"type": "Point", "coordinates": [lon, lat]}, observed_at=t, retrieved_at=retrieved,
        props={"mmsi": mmsi, "name": (meta.get("ShipName") or "").strip() or None, "sog_kt": None if sog in (None, 102.3) else sog,
               "cog_deg": None if cog in (None, 360) else cog, "true_heading_deg": None if hdg in (None, 511) else hdg, "nav_status": body.get("NavigationalStatus"),
               "position_age_s": round(age), "last_reported_position": True},
        original_units={"speed": "kt", "course": "deg"}, quality_flags=["stale>10min"] if age > 600 else [], state=DataState.live if age <= 600 else DataState.cached)

def normalize_ais_static(msg: dict) -> tuple[str, dict] | None:
    """ShipStaticData (class A) / StaticDataReport (class B). Destination is SELF-REPORTED by the vessel and may be stale or wrong."""
    meta = msg.get("MetaData", {}); mt = msg.get("MessageType"); body = (msg.get("Message") or {}).get(mt) or {}
    mmsi = norm_mmsi(meta.get("MMSI") or body.get("UserID"))
    if not mmsi: return None
    if mt == "ShipStaticData":
        d = {"name": (body.get("Name") or "").strip() or None, "ship_type_code": body.get("Type"), "destination_self_reported": (body.get("Destination") or "").strip() or None, "call_sign": (body.get("CallSign") or "").strip() or None, "imo": body.get("ImoNumber") or None}
    elif mt == "StaticDataReport":
        ra, rb = body.get("ReportA") or {}, body.get("ReportB") or {}
        d = {"name": (ra.get("Name") or "").strip() or None, "ship_type_code": rb.get("ShipType"), "call_sign": (rb.get("CallSign") or "").strip() or None}
    else: return None
    return mmsi, {k: v for k, v in d.items() if v not in (None, 0, "")}


class AISStream(Adapter):
    """Collect a bounded window of messages for a bounding box, reconnecting with exponential backoff + jitter if the stream drops.
    Static/voyage messages are joined to positions by MMSI. Never runs without a user-supplied key; the key is never logged or returned."""
    info = AISSTREAM; capabilities = ("bbox", "stream", "static_join"); MAX_RECONNECTS = 6
    def auth_status(self): return "ok" if config.secret("AISSTREAM_API_KEY") else "missing_key"
    async def fetch_bbox(self, bbox: BBox, *, seconds: int = 20, max_msgs: int = 3000, url: str | None = None, backoff: tuple[float, ...] = (1, 2, 4, 8, 16, 30), **kw) -> FetchResult:
        validate_bbox(bbox)
        key = config.secret("AISSTREAM_API_KEY")
        if not key:
            r = self._unsupported("fetch without AISSTREAM_API_KEY")
            r.error = "AISStream needs a free API key (see DATA_SOURCES.md → provider registration). Falling back to historical AIS."
            r.warnings = [r.error]; return r
        if bbox_area_km2(bbox) > 60_000:
            return self.failed("bbox too large for a bounded AIS subscription (max ~60,000 km²)", bbox)
        import random, websockets
        from urllib.parse import urlparse
        target = url if (url and urlparse(url).hostname == "127.0.0.1") else AISSTREAM.url          # override honoured for local test servers only
        w, s, e, n = bbox; latest: dict[str, Observation] = {}; static: dict[str, dict] = {}
        loop = asyncio.get_event_loop(); deadline = loop.time() + seconds; got = 0; reconnects = 0; last_err = None
        sub = json.dumps({"APIKey": key, "BoundingBoxes": [[[s, w], [n, e]]], "FilterMessageTypes": ["PositionReport", "StandardClassBPositionReport", "ShipStaticData", "StaticDataReport"]})
        try:
            while loop.time() < deadline and got < max_msgs:
                try:
                    async with websockets.connect(target, max_size=2**20, open_timeout=10) as ws:
                        await ws.send(sub)
                        while loop.time() < deadline and got < max_msgs:
                            try: raw = await asyncio.wait_for(ws.recv(), timeout=max(0.05, deadline - loop.time()))
                            except asyncio.TimeoutError: break
                            got += 1; msg = json.loads(raw)
                            if msg.get("error"): raise ConnectionError("provider rejected the subscription")
                            o = normalize_ais_position(msg, utcnow())
                            if o: latest[o.external_id] = o
                            else:
                                st = normalize_ais_static(msg)
                                if st: static.setdefault(st[0], {}).update(st[1])
                        if loop.time() >= deadline or got >= max_msgs: break
                except (websockets.ConnectionClosed, ConnectionError, OSError, asyncio.TimeoutError) as ex:
                    last_err = type(ex).__name__; reconnects += 1
                    if reconnects > self.MAX_RECONNECTS: break
                    delay = min(backoff[min(reconnects - 1, len(backoff) - 1)] * (1 + random.random() * 0.25), max(0.0, deadline - loop.time()))
                    await asyncio.sleep(delay)
            joined = 0
            for mmsi, o in latest.items():
                sd = static.get(mmsi)
                if sd:
                    joined += 1; o.props.update({k: v for k, v in sd.items() if k != "name" or not o.props.get("name")}); o.props["static_joined"] = True
                    if sd.get("name") and not o.props.get("name"): o.props["name"] = sd["name"]
            warns = ["AIS coverage from terrestrial receivers is incomplete; absence of a vessel is not evidence it is absent.", "Destination, when shown, is self-reported by the vessel."]
            if reconnects: warns.append(f"The AIS stream dropped {reconnects} time(s) ({last_err}); reconnected with exponential backoff. Coverage in this window is partial.")
            if not latest and reconnects: return self.failed(f"AIS stream unavailable after {reconnects} reconnect attempt(s) ({last_err}); no vessels received", bbox)
            return self.ok(list(latest.values()), bbox=bbox, warnings=warns, complete=False, raw_meta={"messages": got, "reconnects": reconnects, "static_joined": joined})
        except Exception as ex:
            return self.failed(type(ex).__name__ + ": " + str(ex)[:80], bbox)

class MarineCadastre(Adapter):
    """Historical AIS is loaded from a locally built pack (see scripts/build_packs.py); live fetching of the 1+ GB daily files is deliberately not done at request time."""
    info = MARINECAD; capabilities = ("historical_pack",)
    async def fetch_bbox(self, bbox: BBox, **kw) -> FetchResult:
        return self._unsupported("live fetch; use the built historical pack")
