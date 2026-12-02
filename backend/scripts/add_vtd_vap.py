"""Adds 2020 voting-age population (P.L. 94-171 table P3, total 18+) per Hampton Roads VTD as a NEW pack file (hr_vtd20_vap.json). The existing hr_vtd20.geojson is not modified.
Idempotent. Needs only the cached P.L. 94-171 zip (or network). Usage: python scripts/add_vtd_vap.py"""
import asyncio, hashlib, io, json, sys, zipfile
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from geofusion import config, http

URL = "https://www2.census.gov/programs-surveys/decennial/2020/data/01-Redistricting_File--PL_94-171/Virginia/va2020.pl.zip"


async def main():
    pl, _ = await http.get(URL, ttl=365 * 86400, timeout=180, max_bytes=200 * 1024 * 1024)
    z = zipfile.ZipFile(io.BytesIO(pl))
    vap = {l.split("|")[4]: int(l.split("|")[5]) for l in z.read("va000022020.pl").decode("latin-1").splitlines()}      # file 02, field 6 = P0030001
    tot = {l.split("|")[4]: int(l.split("|")[5]) for l in z.read("va000012020.pl").decode("latin-1").splitlines()}      # file 01, field 6 = P0010001
    pack = config.PACKS / "electoral"; hr = json.loads((pack / "hr_vtd20.geojson").read_text()); want = {f["properties"]["GEOID20"]: f["properties"]["pop_2020"] for f in hr["features"]}
    out = {}
    for l in z.read("vageo2020.pl").decode("latin-1").splitlines():
        c = l.split("|")
        if c[2] == "700" and c[9] in want:
            assert tot[c[7]] == want[c[9]], f"population mismatch for {c[9]}"          # same VTD, same total as the geometry pack → the join is right
            out[c[9]] = vap[c[7]]
    assert len(out) == len(want), "every VTD must be matched"
    body = json.dumps({"measure": "P0030001 — total population 18 years and over", "by_geoid20": out}, separators=(",", ":")).encode()
    (pack / "hr_vtd20_vap.json").write_bytes(body)
    m = json.loads((pack / "manifest.json").read_text()); m["files"] = [f for f in m["files"] if f["path"] != "hr_vtd20_vap.json"]
    m["files"].append({"path": "hr_vtd20_vap.json", "source_id": "census_pl9471_p3", "source_url": "https://www.census.gov/programs-surveys/decennial-census/about/rdo.html", "license": "US Government work — public domain",
                       "attribution": "U.S. Census Bureau 2020 P.L. 94-171 Redistricting Data, table P3 (voting-age population)", "retrieved_at": datetime.now(timezone.utc).isoformat(), "as_of": "2020 Census", "state": "historical",
                       "record_count": len(out), "bytes": len(body), "sha256": hashlib.sha256(body).hexdigest(), "note": "Voting-age population = residents aged 18+, a Census count. It is NOT registered voters, turnout or any election result."})
    (pack / "manifest.json").write_text(json.dumps(m, indent=2)); print("wrote", len(out), "VTD VAP values; total", sum(out.values()))

asyncio.run(main())
