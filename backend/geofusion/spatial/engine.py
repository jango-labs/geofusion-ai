"""Deterministic geospatial engine. Every public function documents its method so results can carry a methodology note.
All inputs/outputs are WGS84 lon/lat (EPSG:4326); measurements happen in an appropriate projected CRS."""
from __future__ import annotations
import math
from dataclasses import dataclass, field
from datetime import datetime
from functools import lru_cache
from typing import Any, Iterable, Sequence
from pyproj import CRS, Geod, Transformer
from shapely import STRtree
from shapely.geometry import Point, shape, mapping
from shapely.geometry.base import BaseGeometry
from shapely.ops import transform

GEOD = Geod(ellps="WGS84")
EQUAL_AREA = "EPSG:6933"          # WGS 84 / NSIDC EASE-Grid 2.0 Global (equal-area, global)
KM = 1000.0


def utm_epsg(lon: float, lat: float) -> int:
    zone = int((lon + 180) // 6) + 1
    return (32600 if lat >= 0 else 32700) + min(max(zone, 1), 60)


@lru_cache(maxsize=256)
def _tf(src: str, dst: str) -> Transformer:
    return Transformer.from_crs(src, dst, always_xy=True)


def project(g: BaseGeometry, dst: str, src: str = "EPSG:4326") -> BaseGeometry:
    return transform(_tf(src, dst).transform, g)


def geom(obj: Any) -> BaseGeometry:
    return obj if isinstance(obj, BaseGeometry) else shape(obj)


def centroid_lonlat(g: BaseGeometry) -> tuple[float, float]:
    c = g.representative_point() if g.geom_type in ("Polygon", "MultiPolygon") else g.centroid
    return c.x, c.y


# ---------------------------------------------------------------- distance / buffer
def distance_km(a: BaseGeometry, b: BaseGeometry) -> float:
    """Geodesic distance between two points; between non-point geometries, planar distance in a local azimuthal-equidistant CRS
    centred on `a` (error well under 0.5% at <500 km)."""
    if a.geom_type == "Point" and b.geom_type == "Point":
        return GEOD.inv(a.x, a.y, b.x, b.y)[2] / KM
    lon, lat = centroid_lonlat(a)
    crs = CRS.from_proj4(f"+proj=aeqd +lat_0={lat} +lon_0={lon} +datum=WGS84 +units=m")
    f = Transformer.from_crs("EPSG:4326", crs, always_xy=True).transform
    return transform(f, a).distance(transform(f, b)) / KM


def buffer_km(g: BaseGeometry, km: float) -> BaseGeometry:
    """Buffer by `km` kilometres in the UTM zone of the geometry's centre (never degrees). Valid for features within one zone's
    reasonable range; geometries spanning >6° of longitude are buffered in their central zone with reduced accuracy (flagged by caller)."""
    if km <= 0:
        raise ValueError("buffer must be positive")
    lon, lat = centroid_lonlat(g)
    epsg = f"EPSG:{utm_epsg(lon, lat)}"
    return project(project(g, epsg).buffer(km * KM, quad_segs=24), "EPSG:4326", epsg)


def area_km2(g: BaseGeometry) -> float:
    """Geodesic-quality area using an equal-area projection."""
    return project(g, EQUAL_AREA).area / 1e6


# ---------------------------------------------------------------- joins
@dataclass
class Hit:
    left: int
    right: int
    detail: dict[str, Any] = field(default_factory=dict)


def point_in_polygon(points: Sequence[BaseGeometry], polys: Sequence[BaseGeometry]) -> list[Hit]:
    """Exact point-in-polygon (boundary counts as inside). Uses an STRtree over polygons."""
    if not polys:
        return []
    tree = STRtree(list(polys)); hits = []
    for i, p in enumerate(points):
        for j in tree.query(p, predicate="intersects"):
            hits.append(Hit(i, int(j)))
    return hits


def intersect(left: Sequence[BaseGeometry], right: Sequence[BaseGeometry]) -> list[Hit]:
    if not right:
        return []
    tree = STRtree(list(right)); hits = []
    for i, g in enumerate(left):
        for j in tree.query(g, predicate="intersects"):
            hits.append(Hit(i, int(j)))
    return hits


def within_distance(points: Sequence[BaseGeometry], targets: Sequence[BaseGeometry], km: float) -> list[Hit]:
    """Pairs with distance <= km, geodesic. Candidate search via UTM-projected STRtree buffered query (km + 1% slack), final test geodesic."""
    out = []
    for i, p in enumerate(points):
        box = buffer_km(p, km * 1.01) if p.geom_type == "Point" else buffer_km(p, km * 1.01)
        for j, t in enumerate(targets):
            if box.intersects(t):
                d = distance_km(p, t)
                if d <= km:
                    out.append(Hit(i, j, {"distance_km": round(d, 3)}))
    return out


def nearest(point: BaseGeometry, targets: Sequence[BaseGeometry], k: int = 3) -> list[tuple[int, float]]:
    ds = sorted(((j, distance_km(point, t)) for j, t in enumerate(targets)), key=lambda x: x[1])
    return [(j, round(d, 3)) for j, d in ds[:k]]


# ---------------------------------------------------------------- population
@dataclass
class PopEstimate:
    method: str
    estimate: float
    lower: float
    upper: float
    units_intersected: int
    units_contained: int
    detail: list[dict[str, Any]]
    caveats: list[str]


def population_in(region: BaseGeometry, units: Sequence[tuple[BaseGeometry, float, dict]], method: str = "area_weighted") -> PopEstimate:
    """Estimate population inside `region` from tract-level counts.
    - `whole_unit`: counts any unit whose geometry intersects `region` in full (upper bound; overstates).
    - `area_weighted`: pop_i * area(unit ∩ region)/area(unit), equal-area CRS. Assumes people are spread uniformly inside each unit,
      which is false (water, parks, industrial land) — the estimate is a screening figure with [lower, upper] bounds where
      lower = only units fully contained, upper = all intersecting units.
    Units: (geometry, population, props)."""
    reg = project(region, EQUAL_AREA)
    parts = list(reg.geoms) if reg.geom_type in ("MultiPolygon", "GeometryCollection") else [reg]
    ptree = STRtree(parts)            # region parts are disjoint after a union, so part-wise areas add exactly
    ug = [project(g, EQUAL_AREA) for g, _, _ in units]
    tree = STRtree(ug)
    est = lower = upper = 0.0; n = c = 0; detail = []
    from shapely.geometry import box as _box
    for j in tree.query(_box(*reg.bounds)):            # cheap bbox candidates; exact tests below use the per-part tree (far faster than querying with one huge multipolygon)
        g, (_, pop, props) = ug[int(j)], units[int(j)]
        hit_parts = ptree.query(g, predicate="intersects")
        if len(hit_parts) == 0:
            continue
        if not pop:
            pop = 0
        inter = sum(parts[int(i)].intersection(g).area for i in hit_parts)
        frac = min(1.0, inter / g.area) if g.area else 0.0
        contained = frac > 0.9999
        upper += pop; n += 1
        if contained:
            lower += pop; c += 1
        w = pop * frac if method == "area_weighted" else pop
        est += w
        detail.append({"id": props.get("geoid") or props.get("id"), "name": props.get("name"), "pop": pop, "fraction_in_region": round(frac, 4), "contribution": round(w, 1)})
    caveats = ["Tract counts are 2020 decennial (differentially private); small-area noise is expected.",
               "Population is assumed uniformly distributed within each tract; this is an approximation." if method == "area_weighted"
               else "Whole-unit inclusion counts entire tracts that merely touch the region and overstates exposure."]
    return PopEstimate(method, round(est), round(lower), round(upper), n, c, sorted(detail, key=lambda d: -d["contribution"]), caveats)


def density_per_km2(pop: float, land_area_m2: float) -> float | None:
    """People per km² of *land* area (ALAND). Water area is excluded from the denominator."""
    return None if not land_area_m2 else pop / (land_area_m2 / 1e6)


# ---------------------------------------------------------------- time
def in_window(t: datetime | None, start: datetime | None, end: datetime | None) -> bool:
    if t is None:
        return False
    return (start is None or t >= start) and (end is None or t <= end)


def temporal_overlap(a: tuple[datetime, datetime | None], b: tuple[datetime, datetime | None]) -> bool:
    a0, a1 = a[0], a[1] or a[0]; b0, b1 = b[0], b[1] or b[0]
    return a0 <= b1 and b0 <= a1


def time_join(events: Sequence[tuple[datetime, datetime | None]], windows: Sequence[tuple[datetime | None, datetime | None]], slack_s: float = 0) -> list[Hit]:
    from datetime import timedelta
    out = []
    for i, (t0, t1) in enumerate(events):
        for j, (w0, w1) in enumerate(windows):
            lo = t0 - timedelta(seconds=slack_s); hi = (t1 or t0) + timedelta(seconds=slack_s)
            if (w0 is None or hi >= w0) and (w1 is None or lo <= w1):
                out.append(Hit(i, j))
    return out


def bbox_of(geoms: Iterable[BaseGeometry]) -> tuple[float, float, float, float] | None:
    b = [g.bounds for g in geoms if g is not None and not g.is_empty]
    if not b:
        return None
    return (min(x[0] for x in b), min(x[1] for x in b), max(x[2] for x in b), max(x[3] for x in b))
