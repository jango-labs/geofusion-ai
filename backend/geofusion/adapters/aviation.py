"""ADS-B: adsb.lol (primary, keyless) and OpenSky (anonymous fallback). airplanes.live requires emailed registration — not enabled."""
from __future__ import annotations
import math
from datetime import datetime, timedelta, timezone
from .base import Adapter, BBox, validate_bbox, dedupe
from ..models import DataState, FetchResult, Observation, SourceInfo, utcnow, valid_lonlat
from .. import http

ADSBLOL = SourceInfo(id="adsb_lol", name="adsb.lol community ADS-B", url="https://api.adsb.lol/v2/point",
    docs_url="https://api.adsb.lol/docs", license="ODbL 1.0 (data); see adsb.lol terms", attribution="adsb.lol contributors",
    coverage="Where volunteer receivers exist; no global completeness; MLAT/TIS-B mixed", refresh_interval_s=15,
    cadence_note="per-position age in `seen_pos`; keep polling >=10 s apart", kind="point")
OPENSKY = SourceInfo(id="opensky", name="OpenSky Network (anonymous)", url="https://opensky-network.org/api/states/all",
    docs_url="https://openskynetwork.github.io/opensky-api/", license="OpenSky terms (research/non-commercial)", attribution="The OpenSky Network",
    coverage="Receiver-limited; anonymous: 10 s resolution, small daily credit budget", auth="optional_key", refresh_interval_s=10, kind="point")

def bbox_to_circle(b: BBox) -> tuple[float, float, float]:
    """(lat, lon, radius_nm) of a circle covering the bbox — adsb.lol max 250 nm."""
    w, s, e, n = b
    lat, lon = (s + n) / 2, (w + e) / 2
    def hav(a, bb, c, d):
        p = math.pi / 180; x = math.sin((c - a) * p / 2) ** 2 + math.cos(a * p) * math.cos(c * p) * math.sin((d - bb) * p / 2) ** 2
        return 2 * 3440.065 * math.asin(math.sqrt(x))
    return lat, lon, max(hav(lat, lon, n, e), hav(lat, lon, s, w))

def _alt_ft(v):
    if v == "ground":
        return 0, True
    return (float(v), False) if isinstance(v, (int, float)) else (None, None)

def normalize_adsblol(doc: dict, retrieved: datetime, provider_now_ms: int | None = None) -> list[Observation]:
    now = datetime.fromtimestamp((provider_now_ms or doc.get("now") or retrieved.timestamp() * 1000) / 1000, tz=timezone.utc)
    out = []
    for a in doc.get("ac", []):
        lat, lon = a.get("lat"), a.get("lon")
        if not valid_lonlat(lon, lat) or not a.get("hex"):
            continue
        seen = a.get("seen_pos", a.get("seen"))
        obs_t = now - timedelta(seconds=float(seen)) if seen is not None else now
        alt, ground = _alt_ft(a.get("alt_baro"))
        age = (retrieved - obs_t).total_seconds()
        flags = []
        if age > 60: flags.append("stale>60s")
        if a.get("mlat"): flags.append("mlat_position")
        if a.get("type", "").startswith("tisb"): flags.append("tisb")
        out.append(Observation(source_id=ADSBLOL.id, external_id=a["hex"].lower(), kind="point", geometry={"type": "Point", "coordinates": [lon, lat]},
            observed_at=obs_t, retrieved_at=retrieved,
            props={"hex": a["hex"].lower(), "callsign": (a.get("flight") or "").strip() or None, "registration": a.get("r"), "type": a.get("t"),
                   "alt_baro_ft": alt, "on_ground": ground if ground is not None else None, "alt_geom_ft": a.get("alt_geom"), "ground_speed_kt": a.get("gs"),
                   "track_deg": a.get("track"), "vertical_rate_fpm": a.get("baro_rate", a.get("geom_rate")), "category": a.get("category"),
                   "position_age_s": round(age, 1), "last_reported_position": True, "emergency": a.get("emergency")},
            original_units={"altitude": "ft", "speed": "kt", "vertical_rate": "ft/min"}, normalized_units={"alt_m": "m"},
            quality_flags=flags, record_url=f"https://globe.adsb.lol/?icao={a['hex'].lower()}",
            state=DataState.live if age <= 60 else DataState.cached))
        out[-1].props["alt_baro_m"] = round(alt * 0.3048) if alt is not None else None
    return out

class ADSBLol(Adapter):
    info = ADSBLOL; capabilities = ("bbox", "point_radius"); cache_ttl_s = 10; fresh_window_s = 60
    async def fetch_bbox(self, bbox: BBox, **kw) -> FetchResult:
        validate_bbox(bbox)
        lat, lon, r = bbox_to_circle(bbox)
        warns = []
        if r > 250:
            warns.append(f"bbox needs {r:.0f} nm radius; provider max is 250 nm — coverage truncated to the central circle")
            r = 250
        try:
            doc, meta = await http.get_json(f"{ADSBLOL.url}/{lat:.4f}/{lon:.4f}/{math.ceil(r)}", ttl=self.cache_ttl_s, retries=2, stale_ok_s=0)
            retrieved = utcnow()
            obs = dedupe(normalize_adsblol(doc, retrieved))
            w, s, e, n = bbox
            obs = [o for o in obs if w <= o.geometry["coordinates"][0] <= e and s <= o.geometry["coordinates"][1] <= n]
            return self.ok(obs, bbox=bbox, warnings=warns, cache_hit=meta["cache_hit"], complete=not warns,
                           raw_meta={"provider_total": doc.get("total"), "provider_msg": doc.get("msg")})
        except http.UpstreamError as e:
            if e.status == 429:
                return self.failed("rate limited (HTTP 429) — back off; showing no new data", bbox)
            return self.failed(e, bbox)
        except Exception as e:
            return self.failed(e, bbox)

_OS_COLS = ("icao24", "callsign", "origin_country", "time_position", "last_contact", "lon", "lat", "baro_alt_m", "on_ground", "velocity_ms",
            "true_track", "vertical_rate_ms", "sensors", "geo_alt_m", "squawk", "spi", "position_source")

def normalize_opensky(doc: dict, retrieved: datetime) -> list[Observation]:
    out = []
    for row in doc.get("states") or []:
        d = dict(zip(_OS_COLS, row))
        if not valid_lonlat(d.get("lon"), d.get("lat")):
            continue
        t = datetime.fromtimestamp(d["time_position"] or d["last_contact"], tz=timezone.utc)
        age = (retrieved - t).total_seconds()
        out.append(Observation(source_id=OPENSKY.id, external_id=d["icao24"], kind="point", geometry={"type": "Point", "coordinates": [d["lon"], d["lat"]]},
            observed_at=t, retrieved_at=retrieved,
            props={"hex": d["icao24"], "callsign": (d["callsign"] or "").strip() or None, "origin_country": d["origin_country"],
                   "alt_baro_m": d["baro_alt_m"], "alt_baro_ft": round(d["baro_alt_m"] / 0.3048) if d["baro_alt_m"] is not None else None,
                   "on_ground": d["on_ground"], "ground_speed_kt": round(d["velocity_ms"] * 1.943844, 1) if d["velocity_ms"] is not None else None,
                   "track_deg": d["true_track"], "vertical_rate_fpm": round(d["vertical_rate_ms"] * 196.85) if d["vertical_rate_ms"] is not None else None,
                   "position_age_s": round(age, 1), "last_reported_position": True},
            original_units={"altitude": "m", "speed": "m/s"}, quality_flags=["stale>60s"] if age > 60 else [],
            record_url=f"https://opensky-network.org/aircraft-profile?icao24={d['icao24']}", state=DataState.live if age <= 60 else DataState.cached))
    return out

class OpenSky(Adapter):
    info = OPENSKY; capabilities = ("bbox",); cache_ttl_s = 15
    async def fetch_bbox(self, bbox: BBox, **kw) -> FetchResult:
        validate_bbox(bbox)
        try:
            doc, meta = await http.get_json(OPENSKY.url, params={"lamin": bbox[1], "lomin": bbox[0], "lamax": bbox[3], "lomax": bbox[2]}, ttl=self.cache_ttl_s, retries=1)
            return self.ok(dedupe(normalize_opensky(doc, utcnow())), bbox=bbox, cache_hit=meta["cache_hit"])
        except Exception as e:
            return self.failed(e, bbox)

class AviationRouter:
    """Provider selection with graceful fallback; reports which provider answered."""
    def __init__(self): self.providers = [ADSBLol(), OpenSky()]
    async def fetch_bbox(self, bbox: BBox, prefer: str | None = None) -> FetchResult:
        order = sorted(self.providers, key=lambda p: 0 if p.id == prefer else 1)
        errs = []
        for p in order:
            r = await p.fetch_bbox(bbox)
            if r.error is None:
                r.warnings = errs + r.warnings
                return r
            errs.append(f"{p.info.name} failed ({r.error}); trying next provider")
        r.warnings = errs
        return r
