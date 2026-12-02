"""Flight details for one aircraft. Every field carries its basis; anything that cannot be established is reported as unavailable — never guessed.
Route data comes in three clearly separated kinds:
  observed   – derived from this app's own retained observations (first/last observation on the ground at an airport)
  published  – a schedule-style route from public standing-data for the callsign (does NOT confirm what this aircraft is doing today)
  consistency check – whether the aircraft's current position lies near a published leg (a geometric check, not a confirmation)"""
from __future__ import annotations
import time
from datetime import datetime, timezone
from . import aviation_ref as REF, live_aviation as LA

UNAVAILABLE = "Not available"
CONSISTENT_KM = 80.0            # cross-track tolerance for "position is near this published leg"


def _iso(t: float | None) -> str | None:
    return datetime.fromtimestamp(t, tz=timezone.utc).isoformat() if t else None


def _feed(rec: dict | None) -> str:
    return LA.LABEL.get((rec or {}).get("src") or "", "live feed")


def _src(key: str, retrieved: float | None = None) -> dict:
    s = REF.SOURCES[key]; return {"id": key, "name": s["name"], "url": s["url"], "license": s["license"], "attribution": s["attribution"], "reference_data_built_at": _iso(retrieved)}


def observed_endpoints(trail: dict) -> dict:
    """Departure/arrival airports only where this app itself observed the aircraft on the ground (or at ≤ 300 ft with ≤ 80 kt) within 5 km of an airport."""
    pts = trail["points"]; res = {"origin": None, "destination": None}
    if not pts: return res
    def near(p):
        if not (p["gnd"] or ((p["alt_ft"] is not None and p["alt_ft"] <= 300) and (p["gs_kt"] is not None and p["gs_kt"] <= 80))): return None
        return REF.nearest_airport(p["lat"], p["lon"], 5.0)
    first, last = pts[0], pts[-1]
    a = near(first)
    if a: res["origin"] = {**a, "basis": "first observation retained by this app was on the ground near this airport", "observed_at": _iso(first["t"])}
    b = near(last) if (len(pts) > 1) else None
    if b and (not a or b["icao"] != a["icao"] or last["t"] - first["t"] > 600): res["destination"] = {**b, "basis": "latest retained observation is on the ground near this airport", "observed_at": _iso(last["t"])}
    return res


async def route_block(callsign: str | None, pos: tuple[float, float] | None, trail: dict, trk: float | None = None) -> dict:
    pub = await REF.published_routes(callsign)
    out = {"observed": observed_endpoints(trail), "published": {"available": False, "reason": pub["reason"], "routes": []}, "verified": None,
           "verification_note": "No free, reliable source of verified origin/destination or scheduled/estimated times is integrated, so no route is shown as verified. Scheduled or estimated departure/arrival times are not available.",
           "sources": [_src("standing_data"), _src("ourairports")]}
    if pub["available"]:
        routes = []
        for r in pub["routes"]:
            aps = [REF.airport(c) or {"icao": c, "name": None} for c in r["airport_codes"]]
            legs = []
            for i in range(len(aps) - 1):
                a, b = aps[i], aps[i + 1]
                if pos and a.get("lat") is not None and b.get("lat") is not None:
                    xt, frac = REF.leg_offset_km(pos[0], pos[1], (a["lat"], a["lon"]), (b["lat"], b["lon"]))
                    hd = None
                    if trk is not None:
                        diff = abs((REF.bearing_deg(pos[0], pos[1], b["lat"], b["lon"]) - trk + 180) % 360 - 180); hd = diff <= 60
                    legs.append({"from": a["icao"], "to": b["icao"], "cross_track_km": round(xt, 1), "along_fraction": round(frac, 3), "heading_toward_leg_end": hd,
                                 "position_near_leg": bool(xt <= CONSISTENT_KM and -0.05 <= frac <= 1.05 and hd is not False)})
                else: legs.append({"from": a.get("icao"), "to": b.get("icao"), "cross_track_km": None, "along_fraction": None, "position_near_leg": None})
            routes.append({"airport_codes": r["airport_codes"], "airports": aps, "legs": legs, "label": "Published route (not confirmed for this flight)",
                           "position_consistent_with": next((f"{l['from']}→{l['to']}" for l in legs if l["position_near_leg"]), None)})
        out["published"] = {"available": True, "reason": None, "routes": routes, "note": "Schedule-style data from the Virtual Radar Server standing-data community list. It can be outdated, and an airline may fly a different leg today. A position near a published leg is a geometric coincidence check, not confirmation."}
    return out


async def aircraft_block(rec: dict | None, hexid: str) -> dict:
    row = REF.aircraft_by_hex(hexid) if REF.REF_DB.exists() else None
    typ = (rec or {}).get("type") or (row or {}).get("type")
    models = await REF.model_for_type(typ)
    desc = (rec or {}).get("desc") or (row or {}).get("desc")
    ctry = REF.country_for_hex(hexid)
    cat = (rec or {}).get("cat")
    species = models[0]["species"] if models and len({m["species"] for m in models}) == 1 else None
    return {
        "registration": {"value": (rec or {}).get("reg") or (row or {}).get("reg") or None, "basis": f"{_feed(rec)} receiver feed" if (rec or {}).get("reg") else ("tar1090-db (ICAO24 lookup)" if (row or {}).get("reg") else None)},
        "icao24": hexid.lower(),
        "icao_type": {"value": typ, "basis": f"{_feed(rec)} receiver feed" if (rec or {}).get("type") else ("tar1090-db" if (row or {}).get("type") else None)},
        "description": {"value": desc, "basis": f"tar1090-db / {_feed(rec)}" if desc else None},
        "manufacturer_model": {"candidates": models[:6], "manufacturer": models[0]["manufacturer"] if models and len({m["manufacturer"] for m in models}) == 1 else None,
                               "model": models[0]["model"] if models and len(models) == 1 else None, "basis": "ICAO type designator → standing-data model list" if models else None,
                               "note": "An ICAO type designator can cover several variants; only a unique match is shown as 'model', otherwise candidates are listed." if len(models) > 1 else None},
        "year_built": {"value": (row or {}).get("year") or None, "basis": "tar1090-db" if (row or {}).get("year") else None},
        "registered_owner": {"value": (row or {}).get("owner") or (rec or {}).get("own") or None, "basis": "tar1090-db" if (row or {}).get("owner") else (_feed(rec) if (rec or {}).get("own") else None),
                             "note": "Registered owner/operator per the community database; can be a leasing company and may be out of date."},
        "category": {"adsb_emitter": cat, "adsb_emitter_text": REF.EMITTER.get(cat or ""), "species": REF.SPECIES.get(species or "") if species else None,
                     "engines": (f"{models[0]['engines']}× {REF.ENGINE.get(models[0]['engine_type'] or '', models[0]['engine_type'])}" if models and len({(m['engines'], m['engine_type']) for m in models}) == 1 and models[0]["engines"] else None),
                     "basis": "ADS-B emitter category reported by the aircraft (self-declared) + standing-data type table"},
        "registration_country": {"value": ctry["country"] if ctry else None, "iso2": ctry["iso2"] if ctry else None, "basis": ctry["basis"] if ctry else None,
                                 "note": "Derived from the ICAO24 address block; shown as the issuing state, which normally matches the registration country." if ctry else None, "military_block": ctry["military_block"] if ctry else None},
        "database_flags": {"value": (row or {}).get("flags"), "note": "tar1090-db flags (bit0 military, bit1 interesting, bit2 PIA, bit3 LADD)." if (row or {}).get("flags") not in (None, "00", "0") else None},
        "sources": [_src("tar1090_db", (REF.meta("aircraft") or {}).get("built_at")), _src("standing_data", REF._mem.get("standing_built"))],
    }


def identity_block(rec: dict | None, hexid: str) -> dict:
    cs = (rec or {}).get("cs"); al = REF.airline_for_callsign(cs)
    row = REF.aircraft_by_hex(hexid) if REF.REF_DB.exists() else None
    return {"callsign": {"value": cs, "basis": "broadcast by the aircraft (ADS-B)" if cs else None},
            "flight_number": {"iata": al["flight_number_iata"] if al else None, "icao": al["flight_number_icao"] if al else None,
                              "basis": "callsign with the airline's IATA designator substituted (standing-data airlines); an airline may use a different commercial flight number than its callsign" if al and al["flight_number_iata"] else ("callsign only" if cs else None)},
            "airline": {"name": al["name"] if al else None, "icao": al["icao"] if al else None, "iata": al["iata"] if al else None, "basis": "ICAO callsign prefix → standing-data airlines" if al else None},
            "operator": {"registered_owner": (row or {}).get("owner") or (rec or {}).get("own") or None, "basis": "tar1090-db registered owner" if (row or {}).get("owner") else None},
            "logo": {"available": False, "reason": "No free, licensed airline-logo source is integrated; logos are trademarks and are not fetched or displayed."},
            "sources": [_src("standing_data", REF._mem.get("standing_built")), _src("tar1090_db", (REF.meta("aircraft") or {}).get("built_at"))]}


def telemetry_block(rec: dict | None) -> dict | None:
    if not rec: return None
    now = time.time(); age = max(0.0, now - rec["t"])
    return {"lat": rec["lat"], "lon": rec["lon"], "altitude_ft": rec["alt"], "on_ground": rec["gnd"], "altitude_geometric_ft": rec.get("alt_geom"), "ground_speed_kt": rec["gs"], "heading_deg": rec["trk"],
            "heading_kind": "ground track" if rec.get("hsrc", "track") == "track" else "aircraft heading (no ground track reported)", "vertical_rate_fpm": rec["vr"], "squawk": rec.get("sq"), "emergency": rec.get("emg"),
            "observed_at": _iso(rec["t"]), "age_s": round(age, 1), "source": rec["src"], "position_flags": [f for f, v in (("mlat", rec.get("mlat")), ("tisb", rec.get("tisb"))) if v],
            "freshness": "fresh" if age <= 30 else "ageing" if age <= 120 else "stale"}


async def detail(hexid: str, minutes: int = 60) -> dict:
    hexid = hexid.lower(); rec = LA.HUB.last_known(hexid); tr = LA.trail(hexid, minutes)
    if rec is None and tr["points"]:
        p = tr["points"][-1]; rec = {"hex": hexid, "cs": None, "reg": None, "type": None, "desc": None, "own": None, "lat": p["lat"], "lon": p["lon"], "alt": p["alt_ft"], "gnd": bool(p["gnd"]), "gs": p["gs_kt"], "trk": p["trk"], "vr": p["vr_fpm"], "t": p["t"], "src": p["src"]}
    pos = (rec["lat"], rec["lon"]) if rec else None
    lost = (time.time() - rec["t"]) if rec else None
    return {"hex": hexid, "identity": identity_block(rec, hexid), "aircraft": await aircraft_block(rec, hexid), "route": await route_block((rec or {}).get("cs"), pos, tr, (rec or {}).get("trk")), "telemetry": telemetry_block(rec),
            "signal": {"state": "no_data" if rec is None else ("lost" if lost and lost > 120 else "ok"), "seconds_since_last_observation": round(lost, 1) if lost is not None else None},
            "trail": {"points": tr["n"], "first_t": tr["first_t"], "last_t": tr["last_t"], "retention_min": tr["retention_min"]}, "looked_up_at": _iso(time.time()),
            "unavailable_label": UNAVAILABLE}
