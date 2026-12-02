"""NWS alerts, USGS earthquakes, NDBC buoys, NHC storms, NASA FIRMS thermal detections, OpenFEMA declarations."""
from __future__ import annotations
import csv, io, json, re
from datetime import datetime, timezone
from shapely.geometry import shape, box, mapping
from .base import Adapter, BBox, parse_ts, freshness_state, validate_bbox, dedupe
from ..models import DataState, FetchResult, Observation, SourceInfo, utcnow, valid_lonlat
from .. import http

# ---------------------------------------------------------------- NWS alerts
NWS = SourceInfo(id="nws_alerts", name="NOAA/NWS Alerts API", url="https://api.weather.gov/alerts/active",
                 docs_url="https://www.weather.gov/documentation/services-web-api", license="US Government work — public domain",
                 attribution="NOAA National Weather Service", coverage="United States and marine zones",
                 refresh_interval_s=120, cadence_note="alerts are event-driven; NWS asks for modest polling", kind="polygon")

def normalize_nws(doc: dict, retrieved: datetime, zone_geoms: dict[str, dict] | None = None) -> list[Observation]:
    out = []
    for f in doc.get("features", []):
        p = f.get("properties", {}) or {}
        geom = f.get("geometry"); gsrc = "alert"
        if geom is None and zone_geoms:
            parts = [zone_geoms[z] for z in (p.get("affectedZones") or []) if z in zone_geoms]
            if parts:
                from shapely.ops import unary_union
                geom = mapping(unary_union([shape(g) for g in parts])); gsrc = "affected_zones"
        if geom is None:
            gsrc = "none"
        out.append(Observation(
            source_id=NWS.id, external_id=p.get("id") or f.get("id"), kind="polygon", geometry=geom,
            observed_at=parse_ts(p.get("sent")) , retrieved_at=retrieved,
            props={"event": p.get("event"), "severity": p.get("severity"), "certainty": p.get("certainty"),
                   "urgency": p.get("urgency"), "headline": p.get("headline"), "area_desc": p.get("areaDesc"),
                   "effective": p.get("effective"), "onset": p.get("onset"), "expires": p.get("expires"), "ends": p.get("ends"),
                   "sender": p.get("senderName"), "geometry_source": gsrc, "kind": "warning/watch/advisory (a forecast product, not a measured footprint)",
                   "affected_zones": p.get("affectedZones")},
            quality_flags=([] if geom else ["no_geometry"]) + (["zone_geometry_substituted"] if gsrc == "affected_zones" else []),
            record_url=p.get("@id") or f.get("id"), state=DataState.live))
    return out

def alert_is_expired(o: Observation, at: datetime) -> bool:
    exp = parse_ts(o.props.get("ends") or o.props.get("expires"))
    return bool(exp and exp < at)

class NWSAlerts(Adapter):
    info = NWS; capabilities = ("bbox", "polygon"); cache_ttl_s = 120; fresh_window_s = 600
    async def fetch_bbox(self, bbox: BBox, *, areas: list[str] | None = None, resolve_zones: bool = True, zone_cap: int = 150, **kw) -> FetchResult:
        """`areas`: NWS area codes (state abbreviations or marine regions such as AT/GM) to limit the upstream query.
        Alerts whose geometry cannot be resolved are dropped from spatial results and counted in warnings — never guessed."""
        validate_bbox(bbox)
        try:
            import re as _re
            if areas and not all(_re.fullmatch(r"[A-Z]{2}", a) for a in areas):
                return self.failed("invalid NWS area code", bbox)
            d, m = await http.get_json(NWS.url, params={"area": ",".join(areas)} if areas else None, ttl=self.cache_ttl_s, stale_ok_s=6 * 3600, headers={"Accept": "application/geo+json"})
            docs = [d]; metas = [m]
            retrieved = utcnow(); feats = {}
            for d in docs:
                for f in d.get("features", []): feats[f["id"]] = f
            doc = {"features": list(feats.values()), "updated": docs[0].get("updated"), "title": docs[0].get("title")}
            zones: dict[str, dict] = {}; warns = []
            if resolve_zones:
                need = sorted({z for f in doc["features"] if f.get("geometry") is None for z in (f["properties"].get("affectedZones") or [])})
                for z in need[:zone_cap]:
                    try:
                        zd, _ = await http.get_json(z, ttl=30 * 86400)
                        if zd.get("geometry"): zones[z] = zd["geometry"]
                    except Exception:
                        warns.append(f"zone geometry unavailable for {z.rsplit('/',1)[-1]}")
                if len(need) > zone_cap:
                    warns.append(f"{len(need)-zone_cap} zone geometries not resolved (per-run cap {zone_cap}); pass `areas` to narrow")
            obs = normalize_nws(doc, retrieved, zones)
            b = box(*bbox); dropped = 0; keep = []
            for o in obs:
                if o.geometry is None:
                    dropped += 1; continue
                if shape(o.geometry).intersects(b): keep.append(o)
            if dropped: warns.append(f"{dropped} alert(s) had no resolvable geometry and are excluded from spatial results")
            for o in keep:
                if alert_is_expired(o, retrieved):
                    o.quality_flags.append("expired"); o.state = DataState.cached
            return self.ok(keep, bbox=bbox, warnings=warns, stale=metas[0], cache_hit=all(m["cache_hit"] for m in metas), raw_meta={"updated": doc.get("updated"), "areas": areas}, complete=not dropped)
        except Exception as e:
            return self.failed(e, bbox)

# ---------------------------------------------------------------- USGS
USGS = SourceInfo(id="usgs_earthquakes", name="USGS Earthquake Catalog (FDSN event)", url="https://earthquake.usgs.gov/fdsnws/event/1/query",
                  docs_url="https://earthquake.usgs.gov/fdsnws/event/1/", license="US Government work — public domain",
                  attribution="U.S. Geological Survey", coverage="Global (completeness varies with magnitude/region)",
                  refresh_interval_s=300, cadence_note="near-real-time; reviewed events may be revised", kind="point")

def normalize_usgs(doc: dict, retrieved: datetime, live_window_s: int = 3600) -> list[Observation]:
    out = []
    for f in doc.get("features", []):
        p = f.get("properties", {}); g = f.get("geometry") or {}
        c = g.get("coordinates") or [None, None, None]
        if not valid_lonlat(c[0], c[1]):
            continue
        t = parse_ts(p.get("time"))
        out.append(Observation(source_id=USGS.id, external_id=f.get("id"), kind="point", geometry={"type": "Point", "coordinates": [c[0], c[1]]},
            observed_at=t, retrieved_at=retrieved, props={"mag": p.get("mag"), "mag_type": p.get("magType"), "place": p.get("place"),
            "depth_km": c[2], "status": p.get("status"), "tsunami": p.get("tsunami"), "felt": p.get("felt"), "mmi": p.get("mmi"), "alert": p.get("alert"),
            "updated": parse_ts(p.get("updated")).isoformat() if p.get("updated") else None, "title": p.get("title")},
            original_units={"depth": "km", "mag": p.get("magType") or "unspecified"}, normalized_units={"depth_km": "km"},
            quality_flags=["reviewed"] if p.get("status") == "reviewed" else ["automatic"], record_url=p.get("url"),
            state=DataState.live if t and (retrieved - t).days < 7 else DataState.historical))   # fresh retrieval of a recent catalogue event; its own age is shown separately
    return out

class USGSEarthquakes(Adapter):
    info = USGS; capabilities = ("bbox", "time_window"); cache_ttl_s = 300
    async def fetch_bbox(self, bbox: BBox, *, days: int = 7, min_magnitude: float = 2.5, **kw) -> FetchResult:
        end = utcnow(); return await self.fetch_time_window(end.replace(microsecond=0) - __import__("datetime").timedelta(days=days), end, bbox, min_magnitude=min_magnitude)
    async def fetch_time_window(self, start, end, bbox=None, *, min_magnitude: float = 2.5, limit: int = 2000, **kw) -> FetchResult:
        params = {"format": "geojson", "starttime": start.strftime("%Y-%m-%dT%H:%M:%S"), "endtime": end.strftime("%Y-%m-%dT%H:%M:%S"),
                  "minmagnitude": min_magnitude, "orderby": "time", "limit": min(limit, 5000)}
        if bbox:
            validate_bbox(bbox); params.update(minlongitude=bbox[0], minlatitude=bbox[1], maxlongitude=bbox[2], maxlatitude=bbox[3])
        try:
            past = (utcnow() - end).total_seconds() > 86400
            doc, meta = await http.get_json(USGS.url, params=params, ttl=86400 * 30 if past else self.cache_ttl_s, stale_ok_s=6 * 3600)
            obs = normalize_usgs(doc, utcnow())
            w = [f"result truncated at {params['limit']} events"] if len(obs) >= params["limit"] else []
            return self.ok(obs, bbox=bbox, warnings=w, stale=meta, cache_hit=meta["cache_hit"], raw_meta={"count": doc.get("metadata", {}).get("count"), "generated": doc.get("metadata", {}).get("generated")},
                           state=DataState.historical if past else None, complete=not w)
        except Exception as e:
            return self.failed(e, bbox)

# ---------------------------------------------------------------- NDBC buoys
NDBC = SourceInfo(id="ndbc_latest", name="NOAA NDBC latest observations", url="https://www.ndbc.noaa.gov/data/latest_obs/latest_obs.txt",
                  docs_url="https://www.ndbc.noaa.gov/faq/rss_data.shtml", license="US Government work — public domain",
                  attribution="NOAA National Data Buoy Center", coverage="Buoys/C-MAN stations (coastal & ocean; sparse inland)",
                  refresh_interval_s=600, cadence_note="station reports hourly or more often; some stations are offline", kind="point")
_MM = {"MM", ""}

def _f(v: str):
    return None if v in _MM else float(v)

def normalize_ndbc(text: str, retrieved: datetime) -> list[Observation]:
    out = []
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        c = line.split()
        if len(c) < 19:
            continue
        try:
            lat, lon = float(c[1]), float(c[2]); t = datetime(int(c[3]), int(c[4]), int(c[5]), int(c[6]), int(c[7]), tzinfo=timezone.utc)
        except ValueError:
            continue
        if not valid_lonlat(lon, lat):
            continue
        wspd, gst = _f(c[9]), _f(c[10])
        age = (retrieved - t).total_seconds()
        out.append(Observation(source_id=NDBC.id, external_id=c[0], kind="point", geometry={"type": "Point", "coordinates": [lon, lat]},
            observed_at=t, retrieved_at=retrieved,
            props={"station": c[0], "wind_dir_deg": _f(c[8]), "wind_speed_ms": wspd, "wind_speed_kt": round(wspd * 1.943844, 1) if wspd is not None else None,
                   "gust_ms": gst, "wave_height_m": _f(c[11]), "dominant_period_s": _f(c[12]), "pressure_hpa": _f(c[15]),
                   "air_temp_c": _f(c[17]), "water_temp_c": _f(c[18]), "obs_age_min": round(age / 60)},
            original_units={"wind": "m/s", "wave": "m", "pressure": "hPa", "temp": "degC"},
            normalized_units={"wind_speed_kt": "kt", "wave_height_m": "m"},
            quality_flags=["stale>3h"] if age > 10800 else [], record_url=f"https://www.ndbc.noaa.gov/station_page.php?station={c[0]}",
            state=DataState.live if age <= 5400 else DataState.cached))
    return out

class NDBCLatest(Adapter):
    info = NDBC; capabilities = ("bbox",); cache_ttl_s = 600
    async def fetch_bbox(self, bbox: BBox, **kw) -> FetchResult:
        validate_bbox(bbox)
        try:
            body, meta = await http.get(NDBC.url, ttl=self.cache_ttl_s, stale_ok_s=6 * 3600)
            obs = normalize_ndbc(body.decode("latin-1"), utcnow())
            obs = [o for o in obs if bbox[0] <= o.geometry["coordinates"][0] <= bbox[2] and bbox[1] <= o.geometry["coordinates"][1] <= bbox[3]]
            return self.ok(obs, bbox=bbox, cache_hit=meta["cache_hit"], stale=meta)
        except Exception as e:
            return self.failed(e, bbox)

# ---------------------------------------------------------------- NHC
NHC = SourceInfo(id="nhc_storms", name="NOAA/NHC Current Storms", url="https://www.nhc.noaa.gov/CurrentStorms.json",
                 docs_url="https://www.nhc.noaa.gov/gis/", license="US Government work — public domain", attribution="NOAA National Hurricane Center",
                 coverage="Atlantic and Eastern/Central Pacific active tropical cyclones", refresh_interval_s=3600,
                 cadence_note="advisories every 6h (intermediate 3h); empty outside active storms", kind="point")

def normalize_nhc(doc: dict, retrieved: datetime) -> list[Observation]:
    out = []
    for s in doc.get("activeStorms", []):
        lat, lon = s.get("latitudeNumeric"), s.get("longitudeNumeric")
        if not valid_lonlat(lon, lat):
            continue
        out.append(Observation(source_id=NHC.id, external_id=s.get("id"), kind="point", geometry={"type": "Point", "coordinates": [lon, lat]},
            observed_at=parse_ts(s.get("lastUpdate")), retrieved_at=retrieved,
            props={"name": s.get("name"), "classification": s.get("classification"), "intensity_kt": s.get("intensity"), "pressure_mb": s.get("pressure"),
                   "movement_dir_deg": s.get("movementDir"), "movement_speed_kt": s.get("movementSpeed"),
                   "note": "current analysed position (observation-based); forecast track/cone are separate forecast products"},
            original_units={"intensity": "kt", "pressure": "mb"}, record_url="https://www.nhc.noaa.gov/", state=DataState.live))
    return out

class NHCStorms(Adapter):
    info = NHC; capabilities = ("bbox",); cache_ttl_s = 900
    async def fetch_bbox(self, bbox: BBox, **kw) -> FetchResult:
        try:
            doc, meta = await http.get_json(NHC.url, ttl=self.cache_ttl_s)
            obs = [o for o in normalize_nhc(doc, utcnow()) if bbox[0] <= o.geometry["coordinates"][0] <= bbox[2] and bbox[1] <= o.geometry["coordinates"][1] <= bbox[3]]
            return self.ok(obs, bbox=bbox, cache_hit=meta["cache_hit"], warnings=([] if doc.get("activeStorms") else ["No active tropical cyclones in the NHC feed."]))
        except Exception as e:
            return self.failed(e, bbox)

# ---------------------------------------------------------------- NHC forecast (cone + track) — FORECAST products
NHCF = SourceInfo(id="nhc_forecast", name="NOAA/NHC forecast track & cone (GIS)", url="https://www.nhc.noaa.gov/CurrentStorms.json",
                  docs_url="https://www.nhc.noaa.gov/gis/", license="US Government work — public domain", attribution="NOAA National Hurricane Center",
                  coverage="Active Atlantic / E-Central Pacific storms; advisory-based", refresh_interval_s=3600,
                  cadence_note="new advisory every 3–6 h; these are FORECASTS, not observations; the cone shows uncertainty of the centre track, not the extent of impacts", kind="mixed")

def normalize_nhc_forecast(layers: dict, storm: dict, retrieved: datetime) -> list[Observation]:
    """layers: {'cone': GeoDataFrame, 'track': GeoDataFrame, 'points': GeoDataFrame} (WGS84). Everything emitted is state=forecast, except TAU=0 analysis points."""
    from shapely.geometry import mapping as _m
    out = []; sid = storm.get("id"); name = storm.get("name"); adv = (storm.get("trackCone") or {}).get("advNum"); issued = parse_ts((storm.get("trackCone") or {}).get("issuance"))
    url = "https://www.nhc.noaa.gov/gis/"
    base = {"storm_id": sid, "storm": name, "advisory": adv, "issued": issued.isoformat() if issued else None}
    for _, r in layers.get("cone", []).iterrows() if layers.get("cone") is not None else []:
        out.append(Observation(source_id=NHCF.id, external_id=f"{sid}:cone:{adv}", kind="polygon", geometry=_m(r.geometry), observed_at=issued, retrieved_at=retrieved,
            props={**base, "product": "forecast cone", "note": "uncertainty of the forecast CENTRE track (≈2/3 of historical errors); NOT the area of impacts"}, quality_flags=["forecast"], record_url=url, state=DataState.forecast))
    for _, r in layers.get("track", []).iterrows() if layers.get("track") is not None else []:
        out.append(Observation(source_id=NHCF.id, external_id=f"{sid}:track:{adv}", kind="line", geometry=_m(r.geometry), observed_at=issued, retrieved_at=retrieved,
            props={**base, "product": "forecast track", "note": "forecast positions joined by line; not an observed path"}, quality_flags=["forecast"], record_url=url, state=DataState.forecast))
    for i, (_, r) in enumerate(layers.get("points", []).iterrows() if layers.get("points") is not None else []):
        tau = r.get("TAU") if "TAU" in r else r.get("FCSTPRD")
        try: tau = int(tau)
        except (TypeError, ValueError): tau = None
        out.append(Observation(source_id=NHCF.id, external_id=f"{sid}:pt:{adv}:{i}", kind="point", geometry=_m(r.geometry), observed_at=issued, retrieved_at=retrieved,
            props={**base, "product": "analysis position" if tau == 0 else "forecast position", "forecast_hour": tau, "max_wind_kt": r.get("MAXWIND"), "valid_label": r.get("DATELBL") or r.get("VALIDTIME"), "storm_type": r.get("TCDVLP") or r.get("SSNUM")},
            quality_flags=[] if tau == 0 else ["forecast"], record_url=url, state=DataState.live if tau == 0 else DataState.forecast))
    return out

class NHCForecast(Adapter):
    info = NHCF; capabilities = ("bbox", "polygon", "line"); cache_ttl_s = 900
    async def fetch_bbox(self, bbox: BBox, **kw) -> FetchResult:
        import tempfile, zipfile, io as _io
        import geopandas as gpd
        try:
            doc, meta = await http.get_json(NHC.url, ttl=self.cache_ttl_s)
            retrieved = utcnow(); obs = []; warns = []
            for st in doc.get("activeStorms", []):
                zurl = (st.get("trackCone") or {}).get("zipFile")
                if not zurl: warns.append(f"{st.get('name')}: no forecast GIS advertised"); continue
                try: body, _ = await http.get(zurl, ttl=self.cache_ttl_s, timeout=40)
                except Exception as e: warns.append(f"{st.get('name')}: forecast GIS unavailable ({str(e)[:60]})"); continue
                d = tempfile.mkdtemp(prefix="gf_nhc_"); zf = zipfile.ZipFile(_io.BytesIO(body)); zf.extractall(d)
                import glob
                def rd(suffix):
                    f = glob.glob(f"{d}/*{suffix}.shp")
                    return gpd.read_file(f[0]).to_crs(4326) if f else None
                obs += normalize_nhc_forecast({"cone": rd("_pgn"), "track": rd("_lin"), "points": rd("_pts")}, st, retrieved)
            w, s_, e, n = bbox
            from shapely.geometry import box as _box, shape as _sh
            b = _box(w, s_, e, n); obs = [o for o in obs if _sh(o.geometry).intersects(b)]
            if not doc.get("activeStorms"): warns.append("No active tropical cyclones in the NHC feed, so there are no forecast products.")
            return self.ok(obs, bbox=bbox, warnings=warns, cache_hit=meta["cache_hit"], state=DataState.forecast if obs else None)
        except Exception as e:
            return self.failed(e, bbox)

# ---------------------------------------------------------------- FIRMS
FIRMS = SourceInfo(id="firms_viirs", name="NASA FIRMS VIIRS S-NPP active fire (US, 24h)",
                   url="https://firms.modaps.eosdis.nasa.gov/data/active_fire/suomi-npp-viirs-c2/csv/SUOMI_VIIRS_C2_USA_contiguous_and_Hawaii_24h.csv",
                   docs_url="https://firms.modaps.eosdis.nasa.gov/active_fire/", license="NASA open data (cite FIRMS)",
                   attribution="NASA FIRMS / LANCE (VIIRS 375 m)", coverage="Contiguous US + Hawaii, last 24 h (keyless file); full API needs a free MAP_KEY",
                   auth="none", refresh_interval_s=3600, cadence_note="near-real-time; detections are thermal anomalies, not fire perimeters", kind="point")

def normalize_firms(text: str, retrieved: datetime) -> list[Observation]:
    out = []
    for i, r in enumerate(csv.DictReader(io.StringIO(text))):
        try:
            lat, lon = float(r["latitude"]), float(r["longitude"])
            t = datetime.strptime(r["acq_date"] + r["acq_time"].zfill(4), "%Y-%m-%d%H%M").replace(tzinfo=timezone.utc)
        except (KeyError, ValueError):
            continue
        if not valid_lonlat(lon, lat):
            continue
        out.append(Observation(source_id=FIRMS.id, external_id=f"{r.get('satellite','')}{r['acq_date']}{r['acq_time']}_{lat:.5f}_{lon:.5f}", kind="point",
            geometry={"type": "Point", "coordinates": [lon, lat]}, observed_at=t, retrieved_at=retrieved,
            props={"frp_mw": float(r["frp"]) if r.get("frp") else None, "confidence": r.get("confidence"), "satellite": r.get("satellite"),
                   "brightness_ti4_k": float(r["bright_ti4"]) if r.get("bright_ti4") else None, "daynight": r.get("daynight"), "version": r.get("version"),
                   "label": "thermal anomaly (satellite detection), not a fire perimeter"},
            original_units={"frp": "MW", "brightness": "K"}, record_url="https://firms.modaps.eosdis.nasa.gov/map/",
            state=freshness_state(t, retrieved, 26 * 3600)))       # provider serves a rolling 24 h file; fresh fetch of a detection inside it is live ingestion (age shown)
    return out

class FIRMSActive(Adapter):
    info = FIRMS; capabilities = ("bbox",); cache_ttl_s = 1800; fresh_window_s = 6 * 3600
    async def fetch_bbox(self, bbox: BBox, **kw) -> FetchResult:
        validate_bbox(bbox)
        try:
            body, meta = await http.get(FIRMS.url, ttl=self.cache_ttl_s, stale_ok_s=12 * 3600)
            obs = [o for o in normalize_firms(body.decode("utf-8", "replace"), utcnow())
                   if bbox[0] <= o.geometry["coordinates"][0] <= bbox[2] and bbox[1] <= o.geometry["coordinates"][1] <= bbox[3]]
            return self.ok(obs, bbox=bbox, cache_hit=meta["cache_hit"], stale=meta)
        except Exception as e:
            return self.failed(e, bbox)

# ---------------------------------------------------------------- OpenFEMA declarations
FEMA = SourceInfo(id="openfema_declarations", name="OpenFEMA Disaster Declarations Summaries v2", url="https://www.fema.gov/api/open/v2/DisasterDeclarationsSummaries",
                  docs_url="https://www.fema.gov/about/openfema/api", license="US Government work — public domain", attribution="FEMA OpenFEMA",
                  coverage="US states, territories, tribes; county-level designations", refresh_interval_s=86400, kind="table")

def normalize_fema(doc: dict, retrieved: datetime) -> list[Observation]:
    out = []
    for r in doc.get("DisasterDeclarationsSummaries", []):
        out.append(Observation(source_id=FEMA.id, external_id=f"{r.get('disasterNumber')}-{r.get('fipsStateCode')}{r.get('fipsCountyCode')}", kind="table",
            geometry=None, observed_at=parse_ts(r.get("declarationDate")), retrieved_at=retrieved,
            props={k: r.get(k) for k in ("femaDeclarationString", "disasterNumber", "state", "declarationType", "incidentType", "declarationTitle",
                   "incidentBeginDate", "incidentEndDate", "designatedArea", "fipsStateCode", "fipsCountyCode")},
            record_url=f"https://www.fema.gov/disaster/{r.get('disasterNumber')}", state=DataState.historical))
    return out

class OpenFEMADeclarations(Adapter):
    info = FEMA; capabilities = ("time_window", "filter_state"); cache_ttl_s = 86400
    async def fetch_bbox(self, bbox: BBox, **kw) -> FetchResult:
        return self._unsupported("bbox (declarations are county-coded, not geometries; use state/county FIPS)")
    async def fetch_state(self, state: str, *, since: str = "2015-01-01", top: int = 1000) -> FetchResult:
        if not re.fullmatch(r"[A-Z]{2}", state):
            return self.failed("invalid state code")
        try:
            doc, meta = await http.get_json(FEMA.url, params={"$filter": f"state eq '{state}' and declarationDate ge '{since}T00:00:00.000z'", "$top": top, "$orderby": "declarationDate desc"}, ttl=self.cache_ttl_s)
            return self.ok(normalize_fema(doc, utcnow()), cache_hit=meta["cache_hit"], state=DataState.historical)
        except Exception as e:
            return self.failed(e)
