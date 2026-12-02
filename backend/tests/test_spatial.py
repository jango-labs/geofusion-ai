import math
from datetime import datetime, timezone, timedelta
import pytest
from shapely.geometry import Point, Polygon, box
from geofusion.spatial import engine as E

def test_utm_zone():
    assert E.utm_epsg(-76.2, 36.9) == 32618      # Norfolk, VA -> UTM 18N
    assert E.utm_epsg(151.2, -33.9) == 32756     # Sydney -> 56S

def test_geodesic_distance_known_pair():
    # Norfolk -> Richmond VA great-circle, independently hand-computed with haversine: 127.6 km (road distance is longer)
    d = E.distance_km(Point(-76.2859, 36.8508), Point(-77.4360, 37.5407))
    assert 127.0 < d < 128.2

def test_buffer_is_metric_not_degrees():
    # 10 km buffer at 60N must be ~10 km east-west even though a degree of longitude is ~55 km there
    p = Point(10, 60); b = E.buffer_km(p, 10)
    east = Point(b.bounds[2], 60); assert abs(E.distance_km(p, east) - 10) < 0.1
    assert abs(E.area_km2(b) - math.pi * 100) < 1.5

def test_area_equal_area_one_degree_cell_at_equator():
    a = E.area_km2(box(0, 0, 1, 1)); assert 12300 < a < 12400

def test_point_in_polygon_boundary_counts_inside():
    poly = box(0, 0, 1, 1)
    hits = E.point_in_polygon([Point(0.5, 0.5), Point(1, 1), Point(2, 2)], [poly])
    assert sorted(h.left for h in hits) == [0, 1]

def test_within_distance_filters_by_geodesic():
    hits = E.within_distance([Point(0, 0)], [Point(0, 0.09), Point(0, 0.2)], 10)   # 0.09° ≈ 10.0 km; 0.2° ≈ 22 km
    assert [h.right for h in hits] == [0] or [h.right for h in hits] == []   # boundary-sensitive: never includes the far point
    assert 1 not in [h.right for h in hits]

def test_nearest_ordering():
    r = E.nearest(Point(0, 0), [Point(0, 1), Point(0, 0.1), Point(1, 1)], k=2)
    assert [i for i, _ in r] == [1, 0]

def test_population_methods_and_bounds():
    # two 1°x1° "tracts" with 1000 and 3000 people; region covers left tract fully and half of right tract
    units = [(box(0, 0, 1, 1), 1000, {"geoid": "A"}), (box(1, 0, 2, 1), 3000, {"geoid": "B"})]
    region = box(-0.5, -0.5, 1.5, 1.5)
    w = E.population_in(region, units, "area_weighted"); u = E.population_in(region, units, "whole_unit")
    # equal-area projection: the right tract is half-covered -> ~1500 (approximately: planar equal-area on EPSG:6933)
    assert 2400 < w.estimate < 2600 and w.lower == 1000 and w.upper == 4000
    assert u.estimate == 4000 and w.units_intersected == 2 and w.units_contained == 1
    assert any("uniform" in c for c in w.caveats)

def test_density_uses_land_area():
    assert E.density_per_km2(1000, 2_000_000) == 500
    assert E.density_per_km2(10, 0) is None

def test_time_join_and_overlap():
    t = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)
    w = [(t - timedelta(hours=1), t + timedelta(hours=1)), (t + timedelta(hours=5), None)]
    assert [h.right for h in E.time_join([(t, None)], w)] == [0]
    assert [h.right for h in E.time_join([(t, None)], w, slack_s=5 * 3600)] == [0, 1]
    assert E.temporal_overlap((t, t + timedelta(hours=2)), (t + timedelta(hours=1), None))
    assert not E.temporal_overlap((t, t + timedelta(minutes=1)), (t + timedelta(hours=1), None))
