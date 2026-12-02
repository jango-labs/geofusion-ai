"""Dataset registry: a closed list of named datasets, each loadable from a pack (offline) or a live adapter, always with provenance."""
from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable
from shapely.geometry import shape
from shapely.validation import make_valid
from shapely.geometry.base import BaseGeometry
from .. import packs
from ..adapters.base import parse_ts
from ..models import DataState, utcnow


@dataclass
class Feat:
    id: str
    geom: BaseGeometry | None
    props: dict[str, Any]
    observed_at: datetime | None = None
    source_id: str = ""
    state: str = "cached"
    record_url: str | None = None

    def lonlat(self):
        g = self.geom
        if g is None: return None
        c = g.representative_point() if g.geom_type in ("Polygon", "MultiPolygon") else g.centroid
        return (c.x, c.y)


@dataclass
class FeatureSet:
    name: str
    feats: list[Feat]
    source_id: str
    state: str                       # live | cached | historical | simulated | unavailable
    retrieved_at: datetime | None
    as_of: str
    license: str
    attribution: str
    source_url: str = ""
    notes: list[str] = field(default_factory=list)
    pack: str | None = None
    complete: bool = True

    def __len__(self): return len(self.feats)

    def to_fc(self, limit: int | None = None, drop: tuple[str, ...] = (), simplify: float = 0.0004, precision: int = 4) -> dict:
        """GeoJSON for DISPLAY: polygons are simplified (~40 m) and coordinates rounded (~11 m). Analysis always uses the full-resolution geometry."""
        out = []
        from shapely.geometry import mapping
        def rnd(o):
            if isinstance(o, float): return round(o, precision)
            if isinstance(o, (list, tuple)): return [rnd(x) for x in o]
            if isinstance(o, dict): return {k: rnd(v) for k, v in o.items()}
            return o
        for f in (self.feats[:limit] if limit else self.feats):
            if f.geom is None: continue
            g = f.geom
            if simplify and g.geom_type in ("Polygon", "MultiPolygon", "LineString", "MultiLineString"):
                g = g.simplify(simplify, preserve_topology=True)
                if g.is_empty: g = f.geom
            p = {k: (round(v, 4) if isinstance(v, float) else v) for k, v in f.props.items() if k not in drop and not isinstance(v, (dict, list))}
            p.update(_id=f.id, _source=f.source_id, _state=f.state, _observed_at=f.observed_at.isoformat() if f.observed_at else None, _url=f.record_url)
            out.append({"type": "Feature", "geometry": rnd(mapping(g)), "properties": p})
        return {"type": "FeatureCollection", "features": out}


def _from_fc(fc: dict, name: str, source_id: str, state: str, meta: dict, pack: str, idkey="_id", fallback_idprefix="f") -> FeatureSet:
    feats = []
    for i, f in enumerate(fc.get("features", [])):
        p = dict(f.get("properties") or {})
        g = shape(f["geometry"]) if f.get("geometry") else None
        if g is not None and not g.is_valid:
            g = make_valid(g)          # repaired (source polygons can self-touch after simplification)
        oid = p.get("_id") or p.get("id") or p.get("geoid") or p.get("GEOID") or p.get("facility_id") or p.get("ident") or f"{fallback_idprefix}{i}"
        feats.append(Feat(str(oid), g, p, parse_ts(p.get("_observed_at") or p.get("time")), p.get("_source") or source_id, p.get("_state") or state, p.get("_url") or p.get("record_url")))
    ret = parse_ts(meta.get("retrieved_at"))
    return FeatureSet(name, feats, source_id, state, ret, meta.get("as_of", ""), meta.get("license", ""), meta.get("attribution", ""), meta.get("source_url", ""), pack=pack)


def _meta(pack: str, fname: str) -> dict:
    m = packs.file_meta(pack, fname)
    return {"retrieved_at": m.get("retrieved_at"), "as_of": m.get("as_of", ""), "license": m.get("license", ""), "attribution": m.get("attribution", ""), "source_url": m.get("source_url", ""), "state": m.get("state", "cached")}


def load_pack_fc(pack: str, fname: str, name: str, source_id: str, state: str | None = None, **kw) -> FeatureSet:
    fc = packs.load_json(pack, fname); m = _meta(pack, fname)
    fs = _from_fc(fc, name, source_id, state or m["state"], m, pack, **kw)
    note = m and packs.file_meta(pack, fname).get("note")
    if note: fs.notes.append(note)
    if isinstance(fc.get("meta"), dict) and fc["meta"].get("retrieved_at"):
        fs.retrieved_at = parse_ts(fc["meta"]["retrieved_at"]); fs.as_of = fc["meta"]["retrieved_at"]
    return fs


# name -> (pack, file, source_id, kind)
REGISTRY: dict[str, tuple[str, str, str]] = {
    "aircraft_snapshot": ("hamptonroads", "snapshot_aircraft.geojson", "adsb_lol"),
    "nws_alerts_snapshot": ("hamptonroads", "snapshot_nws_alerts.geojson", "nws_alerts"),
    "ndbc_snapshot": ("hamptonroads", "snapshot_ndbc.geojson", "ndbc_latest"),
    "marine_warnings_hist": ("hamptonroads", "hist_marine_warnings.geojson", "iem_vtec_archive"),
    "marine_warnings_hist_la": ("hamptonroads", "hist_marine_warnings_la.geojson", "iem_vtec_archive"),
    "firms_snapshot": ("wildfire", "firms_snapshot.geojson", "firms_viirs"),
    "tracts_wf": ("wildfire", "wf_tracts.geojson", "census_tigerweb_2020"),
    "hospitals_wf": ("wildfire", "wf_hospitals.geojson", "cms_hospitals"),
    "airports_wf": ("wildfire", "wf_airports.geojson", "ourairports"),
    "quake_main": ("quake", "mainshock.geojson", "usgs_earthquakes"),
    "quake_aftershocks": ("quake", "aftershocks.geojson", "usgs_earthquakes"),
    "shakemap_mmi": ("quake", "shakemap_mmi.geojson", "usgs_shakemap"),
    "tracts_eq": ("quake", "eq_tracts.geojson", "census_tigerweb_2020"),
    "hospitals_eq": ("quake", "eq_hospitals.geojson", "cms_hospitals"),
    "airports_eq": ("quake", "eq_airports.geojson", "ourairports"),
    "tracts_hr": ("population", "hr_tracts.geojson", "census_tigerweb_2020"),
    "hospitals_hr": ("population", "hr_hospitals.geojson", "cms_hospitals"),
    "airports_hr": ("population", "hr_airports.geojson", "ourairports"),
    "nfhl_core": ("resilience", "nfhl_core.geojson", "fema_nfhl"),
    "vtd_hr": ("electoral", "hr_vtd20.geojson", "census_tiger2020pl_vtd"),
    "va_counties": ("electoral", "va_counties.geojson", "census_cb_county_2022"),
    "va_cd118": ("electoral", "va_cd118.geojson", "census_cb_cd118_2022"),
}
RUNTIME_DATASETS = ("flight_track", "nws_alerts_live")      # supplied per execution by Analyze Flight (never loadable from a pack)
DATASETS = tuple(REGISTRY) + RUNTIME_DATASETS


def load(name: str) -> FeatureSet:
    if name not in REGISTRY:
        if name in RUNTIME_DATASETS: raise KeyError(f"dataset {name} exists only inside an Analyze Flight execution")
        raise KeyError(f"dataset not in allowlist: {name}")
    pack, fname, sid = REGISTRY[name]
    return load_pack_fc(pack, fname, name, sid)


PORT_FILES = {
    "norfolk": {"points": "hist_ais_points.parquet", "vessels": "hist_ais_vessels.json", "ndbc": "hist_ndbc.json", "density": "hist_ais_density.json", "warnings": "marine_warnings_hist", "label": "Chesapeake Bay / Hampton Roads"},
    "losangeles": {"points": "hist_ais_points_la.parquet", "vessels": "hist_ais_vessels_la.json", "ndbc": "hist_ndbc_la.json", "density": "hist_ais_density_la.json", "warnings": "marine_warnings_hist_la", "label": "Los Angeles / Long Beach"},
}


def ais_points(port: str = "norfolk"):
    """Return a DuckDB-ready path for historical AIS points of a study port."""
    return str(packs.pack_dir("hamptonroads") / PORT_FILES[port]["points"])
