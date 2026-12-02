"""Domain map data: every layer is real packaged geography with provenance, valid geometry, honest resolution labels and no election results / invented facilities."""
import json
import pytest
from shapely.geometry import shape

DOMAINS = ["population", "electoral", "infrastructure"]


@pytest.mark.parametrize("d", DOMAINS)
def test_layers_are_valid_sourced_geography(client, d):
    r = client.get(f"/api/domain/{d}/map"); assert r.status_code == 200, r.text
    j = r.json(); assert j["layers"] and j["unavailable"] and j["summary"] and len(j["bbox"]) == 4
    for l in j["layers"]:
        fs = l["geojson"]["features"]; assert fs and l["count"] == len(fs), l["id"]
        assert l["source_id"] and l["attribution"] and l["license"] and l["resolution"] and l["state"] in ("historical", "cached", "live"), l["id"]
        ids = set()
        for f in fs:
            g = shape(f["geometry"]); assert g.is_valid and not g.is_empty, (l["id"], f["properties"].get("_id"))
            x0, y0, x1, y1 = g.bounds; assert -180 <= x0 <= x1 <= 180 and -90 <= y0 <= y1 <= 90
            assert f["properties"]["_id"] not in ids and f["properties"]["_label"]; ids.add(f["properties"]["_id"])
        assert l["bbox"] and l["bbox"][0] <= l["bbox"][2]


def test_population_counts_resolution_and_no_county_statistics(client):
    j = client.get("/api/domain/population/map").json(); L = {l["id"]: l for l in j["layers"]}
    assert L["tracts"]["count"] == 544 and L["tracts"]["resolution"].startswith("Census tract") and j["summary"]["population_total"] == sum(f["properties"]["pop_2020"] or 0 for f in L["tracts"]["geojson"]["features"])
    cp = L["counties"]["geojson"]["features"][0]["properties"]; assert set(cp) == {"GEOID", "NAME", "NAMELSAD", "_id", "_label"}, "county layer carries boundaries only — no statistics"
    assert "boundaries only" in L["counties"]["resolution"].lower() and "No county statistics" in L["counties"]["note"]
    keys = {m["key"] for m in j["measures"]}; assert {"density_per_km2", "pop_2020", "svi_rpl_themes", "svi_ep_age65"} <= keys and j["default_measure"] == "density_per_km2"
    t = L["tracts"]["geojson"]["features"]; nulls = [f for f in t if f["properties"]["density_per_km2"] is None]; assert 0 < len(nulls) < 40      # water-only tracts have no land area: shown as 'no data', not as zero
    assert any("Block-group" in u["category"] for u in j["unavailable"])


def test_electoral_geography_has_vap_join_and_no_results(client):
    j = client.get("/api/domain/electoral/map").json(); L = {l["id"]: l for l in j["layers"]}
    assert L["vtd"]["count"] == 510 and L["cd118"]["count"] == 11 and L["counties"]["count"] == 133
    for f in L["vtd"]["geojson"]["features"]:
        p = f["properties"]; assert p["vap_2020"] is not None and p["vap_2020"] <= p["pop_2020"] and 0 <= p["vap_share"] <= 100          # the 18+ count can never exceed the total
    assert j["summary"]["vap_total"] == 1510431 and j["summary"]["population_total"] == 1923109
    blob = json.dumps(j).lower(); assert not any(w in blob for w in ("democrat", "republican", "party_", "turnout\":", "votes\":")), "no election results or political data may appear in this payload"
    cats = {u["category"] for u in j["unavailable"]}; assert any("Election results" in c for c in cats) and any("Precinct" in c for c in cats)
    assert "VTD" in L["vtd"]["resolution"] and "boundaries only" in L["cd118"]["resolution"]


def test_infrastructure_facilities_are_real_deduplicated_and_gaps_are_stated(client):
    j = client.get("/api/domain/infrastructure/map").json(); L = {l["id"]: l for l in j["layers"]}
    assert L["hospitals"]["count"] == 82 and L["airports"]["count"] == 18 and 9100 < L["nfhl"]["count"] <= 9173 and L["shakemap"]["count"] == 11
    hid = [f["properties"]["facility_id"] for f in L["hospitals"]["geojson"]["features"]]; assert len(hid) == len(set(hid))
    for f in L["hospitals"]["geojson"]["features"]:
        x, y = f["geometry"]["coordinates"]; assert -125 < x < -75 and 30 < y < 41 and f["properties"]["address"] and f["properties"]["_region"]      # geocoded from a real street address, inside a packaged study area
    assert L["hospitals"]["style"]["cluster"] and all(L[k]["default_visible"] is False for k in ("nfhl", "shakemap", "mainshock")) and "not a forecast" in L["nfhl"]["note"]
    cats = " ".join(u["category"] + u["reason"] for u in j["unavailable"]); assert "Energy" in cats and "EIA" in cats and "Broadband" in cats and "Current operating status" in cats
    assert set(j["regions"]) == {"Hampton Roads, VA", "San Francisco Bay Area, CA", "Northern California"}


def test_unknown_domain_and_vap_pack_are_handled(client):
    assert client.get("/api/domain/aviation/map").status_code == 404
    from geofusion import packs
    m = {f["path"]: f for f in packs.manifest("electoral")["files"]}["hr_vtd20_vap.json"]; assert m["record_count"] == 510 and "NOT registered voters" in m["note"]
