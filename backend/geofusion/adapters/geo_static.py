"""Census TIGERweb (2020 decennial counts + geometry), CDC SVI 2022, CMS hospitals (+ Census geocoder), OurAirports, FEMA NFHL flood zones."""
from __future__ import annotations
import csv, io, json, re
from datetime import datetime
from .base import Adapter, BBox, validate_bbox, parse_ts
from ..models import DataState, FetchResult, Observation, SourceInfo, utcnow, valid_lonlat
from .. import http

TIGERWEB = SourceInfo(id="census_tigerweb_2020", name="Census TIGERweb 2020 Census tracts (POP100/HU100)",
    url="https://tigerweb.geo.census.gov/arcgis/rest/services/Census2020/Tracts_Blocks/MapServer/0/query",
    docs_url="https://tigerweb.geo.census.gov/arcgis/rest/services/Census2020/Tracts_Blocks/MapServer", license="US Government work — public domain",
    attribution="U.S. Census Bureau, 2020 Census (P.L. 94-171 counts)", coverage="All US census tracts; decennial counts (not ACS)", cadence_note="static: April 1, 2020 counts (differential privacy applied)", kind="polygon")
SVI = SourceInfo(id="cdc_svi_2022", name="CDC/ATSDR Social Vulnerability Index 2022 (tract)", url="https://svi.cdc.gov/Documents/Data/2022/csv/states/{state}.csv",
    docs_url="https://www.atsdr.cdc.gov/place-health/php/svi/svi-data-documentation-download.html", license="US Government work — public domain",
    attribution="CDC/ATSDR Geospatial Research, Analysis & Services Program, SVI 2022", coverage="US tracts; ACS 2018–2022 5-yr estimates with MOE (E_/M_ columns)",
    cadence_note="static vintage 2022; percentile rankings are state-vs-nation specific (RPL_*)", kind="table")
CMS = SourceInfo(id="cms_hospitals", name="CMS Hospital General Information", url="https://data.cms.gov/provider-data/api/1/datastore/query/xubh-q36u/0",
    docs_url="https://data.cms.gov/provider-data/dataset/xubh-q36u", license="CMS open data (public)", attribution="Centers for Medicare & Medicaid Services",
    coverage="Medicare-certified hospitals (not all facilities); NO coordinates — locations are geocoded from addresses",
    cadence_note="refreshed periodically; presence ≠ current operating status", kind="table")
GEOCODER = SourceInfo(id="census_geocoder", name="Census Geocoder (batch)", url="https://geocoding.geo.census.gov/geocoder/locations/addressbatch",
    docs_url="https://geocoding.geo.census.gov/geocoder/Geocoding_Services_API.html", license="US Government work — public domain", attribution="U.S. Census Bureau Geocoder",
    coverage="US addresses; match quality recorded", cadence_note="batch ≤10,000 per file", kind="table")
AIRPORTS = SourceInfo(id="ourairports", name="OurAirports", url="https://davidmegginson.github.io/ourairports-data/airports.csv",
    docs_url="https://ourairports.com/data/", license="Public Domain (OurAirports dedication)", attribution="OurAirports (David Megginson)",
    coverage="Global airports/heliports; community maintained, may lag", kind="point")
NFHL = SourceInfo(id="fema_nfhl", name="FEMA National Flood Hazard Layer (flood zones)", url="https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer/28/query",
    docs_url="https://www.fema.gov/flood-maps/national-flood-hazard-layer", license="FEMA open data (public)", attribution="FEMA NFHL",
    coverage="Mapped communities only — unmapped areas have no data (not 'no hazard'); effective maps may be outdated", cadence_note="effective-map vintage varies by community", kind="polygon")

# ---------------------------------------------------------------- TIGERweb
def normalize_tigerweb(doc: dict, retrieved: datetime) -> list[Observation]:
    out = []
    for f in doc.get("features", []):
        p = f.get("properties", {}); g = f.get("geometry")
        if not g or not p.get("GEOID"):
            continue
        land_m2 = p.get("AREALAND") or 0
        pop = p.get("POP100")
        out.append(Observation(source_id=TIGERWEB.id, external_id=p["GEOID"], kind="polygon", geometry=g, observed_at=datetime(2020, 4, 1, tzinfo=__import__("datetime").timezone.utc), retrieved_at=retrieved,
            props={"geoid": p["GEOID"], "name": p.get("NAME"), "state": p.get("STATE"), "county": p.get("COUNTY"), "pop_2020": pop, "housing_units_2020": p.get("HU100"),
                   "land_area_m2": land_m2, "land_area_km2": round(land_m2 / 1e6, 3), "density_per_km2": round(pop / (land_m2 / 1e6), 1) if pop is not None and land_m2 else None,
                   "unit": "census tract", "vintage": "2020 decennial (P.L. 94-171)", "centroid": [p.get("INTPTLON"), p.get("INTPTLAT")]},
            original_units={"area": "m2"}, normalized_units={"area": "km2"}, record_url="https://www.census.gov/programs-surveys/decennial-census/decade/2020/2020-census-main.html", state=DataState.historical))
    return out

class TigerwebTracts(Adapter):
    info = TIGERWEB; capabilities = ("bbox", "polygon"); cache_ttl_s = 90 * 86400
    async def fetch_bbox(self, bbox: BBox, *, page_size: int = 1000, max_features: int = 6000, **kw) -> FetchResult:
        validate_bbox(bbox)
        out: list[Observation] = []; offset = 0; warns = []
        try:
            while len(out) < max_features:
                params = {"where": "1=1", "geometry": f"{bbox[0]},{bbox[1]},{bbox[2]},{bbox[3]}", "geometryType": "esriGeometryEnvelope", "inSR": 4326, "spatialRel": "esriSpatialRelIntersects",
                          "outFields": "GEOID,STATE,COUNTY,NAME,POP100,HU100,AREALAND,INTPTLAT,INTPTLON", "outSR": 4326, "f": "geojson", "resultOffset": offset, "resultRecordCount": page_size, "geometryPrecision": 5}
                doc, meta = await http.get_json(TIGERWEB.url, params=params, ttl=self.cache_ttl_s, timeout=60)
                feats = normalize_tigerweb(doc, utcnow()); out.extend(feats)
                if len(doc.get("features", [])) < page_size and not doc.get("exceededTransferLimit"):
                    break
                offset += page_size
            if len(out) >= max_features:
                warns.append(f"truncated at {max_features} tracts"); 
            return self.ok(out, bbox=bbox, warnings=warns, state=DataState.historical, complete=not warns)
        except Exception as e:
            return self.failed(e, bbox)

# ---------------------------------------------------------------- SVI
_SVI_KEEP = ("RPL_THEMES", "RPL_THEME1", "RPL_THEME2", "RPL_THEME3", "RPL_THEME4", "EP_POV150", "EP_AGE65", "EP_AGE17", "EP_DISABL", "EP_NOVEH", "EP_MINRTY", "EP_UNINSUR", "E_TOTPOP", "M_TOTPOP", "AREA_SQMI")

def normalize_svi(text: str, retrieved: datetime) -> list[Observation]:
    out = []
    for r in csv.DictReader(io.StringIO(text.lstrip("﻿"))):
        fips = (r.get("FIPS") or "").zfill(11)
        if len(fips) != 11:
            continue
        def num(k):
            try:
                v = float(r[k]); return None if v <= -999 else v
            except (KeyError, ValueError):
                return None
        props = {k.lower(): num(k) for k in _SVI_KEEP}
        props.update(geoid=fips, county=r.get("COUNTY"), location=r.get("LOCATION"), vintage="CDC SVI 2022 (ACS 2018-2022 5-year)",
                     note="RPL_* are 0-1 percentile ranks vs all US tracts; -999 means suppressed")
        out.append(Observation(source_id=SVI.id, external_id=fips, kind="table", geometry=None, retrieved_at=retrieved, props=props,
                               record_url=SVI.docs_url, state=DataState.historical, quality_flags=["suppressed"] if props["rpl_themes"] is None else []))
    return out

class SVITract(Adapter):
    info = SVI; capabilities = ("state_table",); cache_ttl_s = 180 * 86400
    async def fetch_bbox(self, bbox, **kw): return self._unsupported("bbox (state files; join on GEOID)")
    async def fetch_state(self, state_name: str) -> FetchResult:
        if not re.fullmatch(r"[A-Za-z ]{4,20}", state_name):
            return self.failed("invalid state name")
        try:
            body, meta = await http.get(SVI.url.format(state=state_name.replace(" ", "")), ttl=self.cache_ttl_s, timeout=90)
            return self.ok(normalize_svi(body.decode("utf-8-sig", "replace"), utcnow()), cache_hit=meta["cache_hit"], state=DataState.historical)
        except Exception as e:
            return self.failed(e)

# ---------------------------------------------------------------- CMS hospitals + geocoder
def normalize_cms(doc: dict, retrieved: datetime) -> list[dict]:
    keep = ("facility_id", "facility_name", "address", "citytown", "state", "zip_code", "countyparish", "hospital_type", "hospital_ownership", "emergency_services", "hospital_overall_rating")
    return [{k: r.get(k) for k in keep} for r in doc.get("results", []) if r.get("facility_id")]

class CMSHospitals(Adapter):
    info = CMS; capabilities = ("state_table",); cache_ttl_s = 30 * 86400
    async def fetch_bbox(self, bbox, **kw): return self._unsupported("bbox (no coordinates in source)")
    async def fetch_state(self, state: str) -> list[dict]:
        if not re.fullmatch(r"[A-Z]{2}", state): raise ValueError("bad state")
        rows = []; off = 0
        while True:
            doc, _ = await http.get_json(CMS.url, params={"limit": 500, "offset": off, "conditions[0][property]": "state", "conditions[0][value]": state, "conditions[0][operator]": "="}, ttl=self.cache_ttl_s)
            got = normalize_cms(doc, utcnow()); rows += got
            if len(doc.get("results", [])) < 500: break
            off += 500
        return rows

async def batch_geocode(rows: list[dict]) -> dict[str, dict]:
    """rows: id,street,city,state,zip -> {id: {lon,lat,match,quality}}. Public Census geocoder; unmatched are reported, never guessed."""
    buf = io.StringIO(); w = csv.writer(buf)
    for r in rows:
        w.writerow([r["id"], r["street"], r["city"], r["state"], r["zip"]])
    body = await http.post_multipart(GEOCODER.url, files={"addressFile": ("a.csv", buf.getvalue().encode(), "text/csv")}, data={"benchmark": "Public_AR_Current"})
    out = {}
    for rec in csv.reader(io.StringIO(body.decode("utf-8", "replace"))):
        if len(rec) >= 6 and rec[2] == "Match" and rec[5]:
            try:
                lon, lat = (float(x) for x in rec[5].split(","))
            except ValueError:
                continue
            out[rec[0]] = {"lon": lon, "lat": lat, "match": rec[2], "quality": rec[3], "matched_address": rec[4]}
    return out

# ---------------------------------------------------------------- OurAirports
def normalize_airports(text: str, retrieved: datetime, bbox: BBox | None = None, types=("large_airport", "medium_airport")) -> list[Observation]:
    out = []
    for r in csv.DictReader(io.StringIO(text)):
        if r["type"] not in types or r["iso_country"] != "US":
            continue
        try:
            lat, lon = float(r["latitude_deg"]), float(r["longitude_deg"])
        except ValueError:
            continue
        if bbox and not (bbox[0] <= lon <= bbox[2] and bbox[1] <= lat <= bbox[3]):
            continue
        out.append(Observation(source_id=AIRPORTS.id, external_id=r["ident"], kind="point", geometry={"type": "Point", "coordinates": [lon, lat]}, retrieved_at=retrieved,
            props={"ident": r["ident"], "name": r["name"], "type": r["type"], "municipality": r["municipality"], "iata": r["iata_code"] or None, "scheduled_service": r["scheduled_service"],
                   "note": "static facility record; not operational status"}, record_url=f"https://ourairports.com/airports/{r['ident']}/", state=DataState.historical))
    return out

class Airports(Adapter):
    info = AIRPORTS; capabilities = ("bbox",); cache_ttl_s = 30 * 86400
    async def fetch_bbox(self, bbox: BBox, **kw) -> FetchResult:
        try:
            body, meta = await http.get(AIRPORTS.url, ttl=self.cache_ttl_s, timeout=60)
            return self.ok(normalize_airports(body.decode("utf-8"), utcnow(), bbox), bbox=bbox, state=DataState.historical, cache_hit=meta["cache_hit"])
        except Exception as e:
            return self.failed(e, bbox)

# ---------------------------------------------------------------- NFHL
def normalize_nfhl(doc: dict, retrieved: datetime) -> list[Observation]:
    out = []
    for f in doc.get("features", []):
        p = f.get("properties", {}); g = f.get("geometry")
        if not g:
            continue
        zone = p.get("FLD_ZONE"); sfha = p.get("SFHA_TF")
        out.append(Observation(source_id=NFHL.id, external_id=str(p.get("FLD_AR_ID") or p.get("OBJECTID")), kind="polygon", geometry=g, retrieved_at=retrieved,
            props={"zone": zone, "zone_subtype": p.get("ZONE_SUBTY"), "sfha": sfha, "static_bfe_ft": p.get("STATIC_BFE"), "dfirm_id": p.get("DFIRM_ID"),
                   "label": "regulatory flood zone (mapped hazard), not an observed or forecast flood"}, record_url=NFHL.docs_url, state=DataState.historical))
    return out

class NFHLZones(Adapter):
    info = NFHL; capabilities = ("bbox", "polygon"); cache_ttl_s = 30 * 86400
    async def fetch_bbox(self, bbox: BBox, *, max_features: int = 4000, where: str = "1=1", **kw) -> FetchResult:
        validate_bbox(bbox)
        out = []; offset = 0; truncated = False
        try:
            while len(out) < max_features:
                params = {"where": where, "geometry": f"{bbox[0]},{bbox[1]},{bbox[2]},{bbox[3]}", "geometryType": "esriGeometryEnvelope", "inSR": 4326, "spatialRel": "esriSpatialRelIntersects",
                          "outFields": "FLD_AR_ID,FLD_ZONE,ZONE_SUBTY,SFHA_TF,STATIC_BFE,DFIRM_ID,OBJECTID", "outSR": 4326, "f": "geojson", "resultOffset": offset, "resultRecordCount": 500, "geometryPrecision": 5, "maxAllowableOffset": 0.0003}
                doc, meta = await http.get_json(NFHL.url, params=params, ttl=self.cache_ttl_s, timeout=120, retries=5)
                out += normalize_nfhl(doc, utcnow())
                if len(doc.get("features", [])) < 500 and not doc.get("exceededTransferLimit"): break
                offset += 500
            else:
                truncated = True
            warns = ["Geometry simplified (~30 m) for display; unmapped communities have no NFHL polygons."]
            if truncated: warns.append(f"TRUNCATED at {max_features} features — results are incomplete")
            return self.ok(out, bbox=bbox, state=DataState.historical, warnings=warns, complete=not truncated)
        except Exception as e:
            return self.failed(e, bbox)
