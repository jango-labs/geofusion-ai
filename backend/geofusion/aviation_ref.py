"""Aviation reference data for Live Aviation, all from free, openly published datasets and cached locally (data/cache/aviation/ref.sqlite):
  * OurAirports airports.csv            — public domain (airport names, IATA/ICAO codes, coordinates)
  * wiedehopf/tar1090-db aircraft.csv.gz — community ICAO24 → registration/type/owner database (Mictronics lineage; licence NOT stated in the repo)
  * vradarserver/standing-data (CC0)     — airlines, ICAO24 address blocks (country), ICAO type → manufacturer/model, published airline routes
Nothing here is a live or verified fact about a particular flight: routes are *published* (schedule-style) data and are labelled as such by the caller."""
from __future__ import annotations
import asyncio, csv, gzip, io, math, sqlite3, threading, time
from bisect import bisect_right
from pathlib import Path
from . import config, http

REF_DIR = config.DATA / "cache" / "aviation"
REF_DB = REF_DIR / "ref.sqlite"
OURAIRPORTS = "https://davidmegginson.github.io/ourairports-data/airports.csv"
TAR1090 = "https://raw.githubusercontent.com/wiedehopf/tar1090-db/csv/aircraft.csv.gz"
SD = "https://raw.githubusercontent.com/vradarserver/standing-data/main"
MAX_AGE_S = 14 * 86400

SOURCES = {
    "ourairports": {"name": "OurAirports", "url": "https://ourairports.com/data/", "license": "Public domain (OurAirports)", "attribution": "OurAirports / David Megginson"},
    "tar1090_db": {"name": "tar1090-db aircraft database", "url": "https://github.com/wiedehopf/tar1090-db", "license": "Not stated in the repository (community data, Mictronics lineage); cached locally, not redistributed", "attribution": "wiedehopf/tar1090-db, Mictronics"},
    "standing_data": {"name": "Virtual Radar Server Standing Data", "url": "https://github.com/vradarserver/standing-data", "license": "CC0 1.0", "attribution": "Virtual Radar Server standing-data contributors"},
}

_lock = threading.RLock()
_conn: sqlite3.Connection | None = None
_mem: dict = {}              # small in-memory tables (airlines, countries, code blocks, per-letter model types, route files)
_loading: dict[str, asyncio.Lock] = {}

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(name TEXT PRIMARY KEY, built_at REAL, rows INTEGER, source_url TEXT);
CREATE TABLE IF NOT EXISTS airports(ident TEXT PRIMARY KEY, type TEXT, name TEXT, lat REAL, lon REAL, elev_ft REAL, country TEXT, municipality TEXT, gps TEXT, iata TEXT, scheduled INTEGER);
CREATE INDEX IF NOT EXISTS ix_ap_iata ON airports(iata); CREATE INDEX IF NOT EXISTS ix_ap_gps ON airports(gps);
CREATE TABLE IF NOT EXISTS aircraft(hex TEXT PRIMARY KEY, reg TEXT, type TEXT, flags TEXT, desc TEXT, year TEXT, owner TEXT);
CREATE INDEX IF NOT EXISTS ix_ac_reg ON aircraft(reg);
"""


def conn() -> sqlite3.Connection:
    global _conn
    with _lock:
        if _conn is None:
            REF_DIR.mkdir(parents=True, exist_ok=True)
            _conn = sqlite3.connect(REF_DB, check_same_thread=False); _conn.row_factory = sqlite3.Row
            _conn.executescript(SCHEMA)
        return _conn


def reset_for_tests(path: Path | None = None) -> None:
    global _conn, REF_DB
    with _lock:
        if _conn is not None: _conn.close()
        _conn = None; _mem.clear()
        if path is not None: REF_DB = path


def q(sql: str, args: tuple = ()) -> list[dict]:
    with _lock:
        return [dict(r) for r in conn().execute(sql, args).fetchall()]


def meta(name: str) -> dict | None:
    r = q("SELECT * FROM meta WHERE name=?", (name,)); return r[0] if r else None


def status() -> dict:
    out = {}
    for n in ("airports", "aircraft"):
        m = meta(n); out[n] = {"rows": m["rows"], "built_at": m["built_at"], "source_url": m["source_url"]} if m else None
    return {"tables": out, "sources": SOURCES}


# ------------------------------------------------------------------ builders (run in a thread: pure parsing + bulk insert)
def _build_airports(raw: bytes) -> int:
    rd = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))); rows = []
    for r in rd:
        if r.get("type") == "closed" or not r.get("ident"): continue
        try: lat, lon = float(r["latitude_deg"]), float(r["longitude_deg"])
        except (KeyError, ValueError): continue
        try: el = float(r["elevation_ft"]) if r.get("elevation_ft") else None
        except ValueError: el = None
        rows.append((r["ident"].upper(), r["type"], r["name"], lat, lon, el, r.get("iso_country"), r.get("municipality"), (r.get("gps_code") or "").upper() or None, (r.get("iata_code") or "").upper() or None, 1 if r.get("scheduled_service") == "yes" else 0))
    with _lock:
        c = conn(); c.execute("DELETE FROM airports"); c.executemany("INSERT OR REPLACE INTO airports VALUES(?,?,?,?,?,?,?,?,?,?,?)", rows)
        c.execute("INSERT OR REPLACE INTO meta VALUES('airports',?,?,?)", (time.time(), len(rows), OURAIRPORTS)); c.commit()
    return len(rows)


def _build_aircraft(raw: bytes) -> int:
    text = gzip.decompress(raw).decode("utf-8", "replace"); rows = []
    for line in text.splitlines():
        p = line.split(";")
        if len(p) < 7 or len(p[0]) != 6: continue
        if p[6].startswith("Miscode") and not p[1] and not p[2]: continue      # placeholder rows ("Miscode - VARIOUS") carry no information
        rows.append((p[0].lower(), p[1] or None, p[2] or None, p[3] or None, p[4] or None, p[5] or None, p[6] or None))
    with _lock:
        c = conn(); c.execute("DELETE FROM aircraft"); c.executemany("INSERT OR REPLACE INTO aircraft VALUES(?,?,?,?,?,?,?)", rows)
        c.execute("INSERT OR REPLACE INTO meta VALUES('aircraft',?,?,?)", (time.time(), len(rows), TAR1090)); c.commit()
    return len(rows)


async def _ensure(name: str, url: str, builder) -> bool:
    m = meta(name)
    if m and time.time() - m["built_at"] < MAX_AGE_S: return True
    lk = _loading.setdefault(name, asyncio.Lock())
    async with lk:
        m = meta(name)
        if m and time.time() - m["built_at"] < MAX_AGE_S: return True
        try:
            raw, _ = await http.get(url, ttl=3600, retries=2, timeout=90, stale_ok_s=60 * 86400)
            await asyncio.to_thread(builder, raw); return True
        except Exception:
            return bool(m)          # keep serving an older local copy if the download failed


async def ensure_airports() -> bool: return await _ensure("airports", OURAIRPORTS, _build_airports)
async def ensure_aircraft_db() -> bool: return await _ensure("aircraft", TAR1090, _build_aircraft)


async def warm() -> dict:
    a, b = await asyncio.gather(ensure_airports(), ensure_aircraft_db()); await ensure_standing(); return {"airports": a, "aircraft_db": b}


# ------------------------------------------------------------------ standing-data (small tables kept in memory)
def _csv(raw: bytes) -> list[dict]:
    return list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))


async def ensure_standing() -> None:
    if "airlines" in _mem: return
    try:
        al, cb, co = await asyncio.gather(*(http.get(f"{SD}/{p}", ttl=86400, retries=2, stale_ok_s=60 * 86400) for p in
                                            ("airlines/schema-01/airlines.csv", "code-blocks/schema-01/code-blocks.csv", "countries/schema-01/countries.csv")))
    except Exception:
        return
    _mem["airlines"] = {r["ICAO"].upper(): {"name": r["Name"], "iata": r.get("IATA") or None} for r in _csv(al[0]) if r.get("ICAO")}
    blocks = sorted(((int(r["Start"], 16), int(r["Finish"], 16), r["CountryISO2"], r["IsMilitary"] == "1") for r in _csv(cb[0])), key=lambda b: b[0])
    _mem["blocks"] = blocks; _mem["block_starts"] = [b[0] for b in blocks]
    _mem["countries"] = {r["ISO"]: r["Name"] for r in _csv(co[0])}
    _mem["standing_built"] = time.time()


def airline_for_callsign(callsign: str | None) -> dict | None:
    """ICAO-style callsigns are a 3-letter airline designator + flight number (e.g. SWA2627). Other callsigns (tail numbers, etc.) give no airline."""
    if not callsign or len(callsign) < 4: return None
    cs = callsign.strip().upper(); p = cs[:3]
    if not (p.isalpha() and cs[3].isdigit()): return None
    a = (_mem.get("airlines") or {}).get(p)
    if not a: return None
    num = cs[3:]
    return {"icao": p, "name": a["name"], "iata": a["iata"], "flight_number_iata": f"{a['iata']}{num.lstrip('0') or '0'}" if a["iata"] and num.isdigit() else None, "flight_number_icao": cs}


def country_for_hex(hexid: str) -> dict | None:
    """ICAO24 address-block allocation. This is the state the address block was issued to — not proof of where the aircraft is registered or based."""
    if "blocks" not in _mem: return None
    try: v = int(hexid, 16)
    except ValueError: return None
    best = None
    i = bisect_right(_mem["block_starts"], v)
    for b in _mem["blocks"][:i]:
        if b[0] <= v <= b[1] and b[2] != "ZZ" and (best is None or (b[1] - b[0]) < (best[1] - best[0])): best = b
    if not best: return None
    return {"iso2": best[2], "country": _mem["countries"].get(best[2], best[2]), "military_block": best[3], "basis": "ICAO24 address-block allocation (standing-data code-blocks)"}


async def model_for_type(icao_type: str | None) -> list[dict]:
    if not icao_type: return []
    t = icao_type.upper(); L = t[0] if t[0].isalpha() else "-"
    key = f"mt_{L}"
    if key not in _mem:
        try:
            raw, _ = await http.get(f"{SD}/model-type/schema-01/{L}.csv", ttl=86400, retries=1, stale_ok_s=60 * 86400)
            _mem[key] = _csv(raw)
        except Exception:
            _mem[key] = []
    return [{"manufacturer": r["Manufacturer"], "model": r["Model"], "engines": r.get("Engines"), "engine_type": r.get("EngineTypeCode"), "species": r.get("SpeciesCode"), "wake": r.get("WakeTurbulenceCode")}
            for r in _mem[key] if r["ICAO"].upper() == t and r.get("IsActive", "1") != "0"]


SPECIES = {"L": "Landplane", "S": "Seaplane", "A": "Amphibian", "H": "Helicopter", "G": "Gyrocopter", "T": "Tiltrotor"}
ENGINE = {"J": "jet", "T": "turboprop/turboshaft", "P": "piston", "E": "electric", "R": "rocket"}
EMITTER = {"A0": "No ADS-B emitter category information", "A1": "Light (< 15,500 lb)", "A2": "Small (15,500–75,000 lb)", "A3": "Large (75,000–300,000 lb)", "A4": "High-vortex large (e.g. B-757)",
           "A5": "Heavy (> 300,000 lb)", "A6": "High performance (> 5 g, > 400 kt)", "A7": "Rotorcraft", "B1": "Glider / sailplane", "B2": "Lighter-than-air", "B3": "Parachutist / skydiver",
           "B4": "Ultralight / hang-glider / paraglider", "B6": "Unmanned aerial vehicle", "B7": "Space / trans-atmospheric vehicle", "C1": "Surface vehicle — emergency", "C2": "Surface vehicle — service", "C3": "Point obstacle", "C4": "Cluster obstacle", "C5": "Line obstacle"}


def aircraft_by_hex(hexid: str) -> dict | None:
    r = q("SELECT * FROM aircraft WHERE hex=?", (hexid.lower(),)); return r[0] if r else None


def hex_by_reg(reg: str) -> list[dict]:
    return q("SELECT * FROM aircraft WHERE reg=? COLLATE NOCASE LIMIT 5", (reg.strip().upper(),))


def owners_like(text: str, limit: int = 20) -> list[dict]:
    if len(text.strip()) < 4: return []
    return q("SELECT * FROM aircraft WHERE owner LIKE ? LIMIT ?", (f"%{text.strip()}%", limit))


def airport(code: str | None) -> dict | None:
    if not code: return None
    c = code.strip().upper()
    r = q("SELECT * FROM airports WHERE ident=? OR gps=? OR iata=? ORDER BY scheduled DESC, CASE type WHEN 'large_airport' THEN 0 WHEN 'medium_airport' THEN 1 ELSE 2 END LIMIT 1", (c, c, c))
    if not r: return None
    a = r[0]; return {"icao": a["gps"] or a["ident"], "ident": a["ident"], "iata": a["iata"], "name": a["name"], "city": a["municipality"], "country": a["country"], "type": a["type"], "lat": a["lat"], "lon": a["lon"], "elevation_ft": a["elev_ft"]}


def nearest_airport(lat: float, lon: float, max_km: float = 5.0) -> dict | None:
    dl = max_km / 111.0; dn = dl / max(0.2, math.cos(math.radians(lat)))
    best = None
    for a in q("SELECT * FROM airports WHERE lat BETWEEN ? AND ? AND lon BETWEEN ? AND ? AND type IN ('large_airport','medium_airport','small_airport','seaplane_base','balloonport')", (lat - dl, lat + dl, lon - dn, lon + dn)):
        d = haversine_km(lat, lon, a["lat"], a["lon"])
        if d <= max_km and (best is None or d < best[0]): best = (d, a)
    if not best: return None
    d, a = best; return {"icao": a["gps"] or a["ident"], "iata": a["iata"], "name": a["name"], "city": a["municipality"], "distance_km": round(d, 2), "lat": a["lat"], "lon": a["lon"]}


def haversine_km(lat1, lon1, lat2, lon2) -> float:
    p = math.pi / 180; a = math.sin((lat2 - lat1) * p / 2) ** 2 + math.cos(lat1 * p) * math.cos(lat2 * p) * math.sin((lon2 - lon1) * p / 2) ** 2
    return 2 * 6371.0088 * math.asin(math.sqrt(a))


def bearing_deg(lat1, lon1, lat2, lon2) -> float:
    p = math.pi / 180; y = math.sin((lon2 - lon1) * p) * math.cos(lat2 * p)
    x = math.cos(lat1 * p) * math.sin(lat2 * p) - math.sin(lat1 * p) * math.cos(lat2 * p) * math.cos((lon2 - lon1) * p)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def leg_offset_km(lat, lon, a: tuple[float, float], b: tuple[float, float]) -> tuple[float, float]:
    """(cross-track distance km, along-track fraction 0..1 of the leg) of a point relative to the great circle a→b."""
    R = 6371.0088; p = math.pi / 180
    d13 = haversine_km(a[0], a[1], lat, lon) / R
    def brg(x, y):
        return math.atan2(math.sin((y[1] - x[1]) * p) * math.cos(y[0] * p), math.cos(x[0] * p) * math.sin(y[0] * p) - math.sin(x[0] * p) * math.cos(y[0] * p) * math.cos((y[1] - x[1]) * p))
    th13, th12 = brg(a, (lat, lon)), brg(a, b)
    xt = math.asin(max(-1, min(1, math.sin(d13) * math.sin(th13 - th12)))) * R
    at = math.acos(max(-1, min(1, math.cos(d13) / max(1e-12, math.cos(xt / R))))) * R * (1 if math.cos(th13 - th12) >= 0 else -1)
    L = haversine_km(a[0], a[1], b[0], b[1])
    return abs(xt), (at / L if L else 0.0)


async def published_routes(callsign: str | None) -> dict:
    """Published (schedule-style) route(s) for an airline callsign from standing-data. NOT a confirmation of what a given aircraft is flying."""
    al = airline_for_callsign(callsign)
    if not al: return {"available": False, "reason": "callsign is not an airline-style callsign (3-letter designator + number)", "routes": []}
    key = f"routes_{al['icao']}"
    if key not in _mem:
        try:
            raw, meta_ = await http.get(f"{SD}/routes/schema-01/{al['icao'][0]}/{al['icao']}-all.csv", ttl=86400, retries=1, stale_ok_s=30 * 86400)
            _mem[key] = {r["Callsign"].upper(): r["AirportCodes"] for r in _csv(raw)}
            while sum(1 for k in _mem if k.startswith("routes_")) > 40: _mem.pop(next(k for k in _mem if k.startswith("routes_")))
        except http.UpstreamError as e:
            _mem[key] = {}; return {"available": False, "reason": f"no published route file for airline {al['icao']} ({e})", "routes": []}
        except Exception as e:
            return {"available": False, "reason": f"route dataset unreachable ({type(e).__name__})", "routes": []}
    codes = _mem[key].get((callsign or "").strip().upper())
    if not codes: return {"available": False, "reason": f"no published route for {callsign.strip().upper()} in the standing-data route list", "routes": []}
    seq = [c for c in codes.split("-") if c]
    return {"available": True, "routes": [{"airport_codes": seq, "text": codes}], "reason": None}
