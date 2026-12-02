"""NOAA nowCOAST WMS (https://nowcoast.noaa.gov) — display-only weather overlays.
A deliberately SMALL curated subset is supported (see CATALOG); the service offers ~60 layers and we do not claim them all.
Tiles are requested by the user's browser directly from NOAA (never proxied or bulk-downloaded); this module only reads GetCapabilities
(cached, stale-tolerant) to learn which layers/frames exist so the UI can show real frame timestamps and ages."""
from __future__ import annotations
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from typing import Any
from .. import http
from ..models import DataState, SourceInfo, utcnow
from .base import parse_ts

WMS_URL = "https://nowcoast.noaa.gov/geoserver/ows"
INFO = SourceInfo(id="nowcoast_wms", name="NOAA nowCOAST WMS (display overlays)", url=WMS_URL, docs_url="https://nowcoast.noaa.gov/help/", license="US Government work — public domain (capabilities declare AccessConstraints: NONE, Fees: NONE)",
                  attribution="NOAA/NOS nowCOAST", coverage="Per layer (CONUS radar; GOES East/West; NWS alert polygons; global SST)", refresh_interval_s=300,
                  cadence_note="time-enabled layers advertise their own frames; imagery is display-only and never used in any calculation", kind="raster")

# id -> curated entry. max_age_min = age beyond which the UI warns the frame is stale.
CATALOG: dict[str, dict[str, Any]] = {
    "radar": {"layer": "weather_radar:conus_base_reflectivity_mosaic", "title": "Weather radar (CONUS base reflectivity)", "group": "Radar", "max_age_min": 20, "frames": True,
              "note": "Composite of NEXRAD radars; CONUS only. Precipitation echoes, not warnings."},
    "goes_ir": {"layer": "satellite:goes_longwave_imagery", "title": "GOES longwave infrared (cloud tops)", "group": "Satellite", "max_age_min": 30, "frames": True, "note": "GOES East/West infrared; works day and night."},
    "goes_vis": {"layer": "satellite:goes_visible_imagery", "title": "GOES visible (daylight only)", "group": "Satellite", "max_age_min": 30, "frames": True, "note": "Dark at night by nature, not an outage."},
    "warnings": {"layer": "alerts:watches_warnings_advisories", "title": "NWS watches, warnings & advisories (incl. marine)", "group": "Warnings", "max_age_min": None, "frames": False,
                 "note": "Polygons of current NWS products as drawn by nowCOAST; forecast/warning products, not measured footprints. No frame time is advertised."},
    "lightning": {"layer": "lightning_detection:ldn_lightning_strike_density", "title": "Lightning strike density", "group": "Coastal / marine", "max_age_min": 30, "frames": True, "note": "Recent cloud-to-ground strike density."},
    "sst": {"layer": "sea_surface_temperature:global_sea_surface_temperature", "title": "Sea-surface temperature (GFS)", "group": "Coastal / marine", "max_age_min": 60 * 36, "frames": True, "note": "Model-analysed daily field, not a buoy observation."},
}


def tile_template(layer: str, time: str | None = None) -> str:
    t = f"&time={time}" if time else ""
    return f"{WMS_URL}?service=WMS&version=1.1.1&request=GetMap&layers={layer}&styles=&format=image/png&transparent=true&srs=EPSG:3857&width=256&height=256&bbox={{bbox-epsg-3857}}{t}"


def _expand(extent: str, limit: int = 600) -> list[str]:
    """WMS time extents are comma lists and/or start/end/period ranges. Returns ISO strings (UTC)."""
    out: list[str] = []
    for part in [p.strip() for p in extent.replace("\n", " ").split(",") if p.strip()]:
        if "/" in part:
            a, b, per = (part.split("/") + [""])[:3]
            m = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?", per or "")
            d0, d1 = parse_ts(a), parse_ts(b)
            if d0 and d1 and m and (m.group(1) or m.group(2)):
                step = timedelta(hours=int(m.group(1) or 0), minutes=int(m.group(2) or 0)); t = d0
                while t <= d1 and len(out) < limit: out.append(t.isoformat().replace("+00:00", "Z")); t += step
            else:
                out += [x for x in (a, b) if x]
        else:
            out.append(part)
    return out[-limit:]


def parse_capabilities(xml: str, now: datetime | None = None) -> dict[str, dict[str, Any]]:
    """Return {catalog_id: {available, latest_frame, frames, age_min, stale, advertised_title}} for the curated layers only."""
    now = now or utcnow(); root = ET.fromstring(xml); found: dict[str, dict[str, Any]] = {}
    want = {v["layer"]: k for k, v in CATALOG.items()}
    for lay in root.iter("Layer"):
        name = (lay.findtext("Name") or "").strip()
        if name not in want: continue
        cid = want[name]; cfg = CATALOG[cid]; frames: list[str] = []; default = None
        for dim in list(lay.findall("Dimension")) + list(lay.findall("Extent")):
            if dim.get("name") == "time":
                default = dim.get("default"); frames = _expand(dim.text or "") or ([default] if default else [])
        latest = default or (frames[-1] if frames else None); age = None; stale = False
        if cfg["frames"] and latest:
            t = parse_ts(latest)
            if t: age = round((now - t).total_seconds() / 60, 1); stale = cfg["max_age_min"] is not None and age > cfg["max_age_min"]
        found[cid] = {"available": True, "latest_frame": latest, "frames": frames[-24:], "age_min": age, "stale": stale, "advertised_title": (lay.findtext("Title") or "").strip()}
    return found


async def layers_status() -> dict[str, Any]:
    """Live capabilities (cached 5 min; stale up to 1 h if NOAA is unreachable). Never raises."""
    retrieved = utcnow(); state = DataState.live; err = None; found: dict[str, dict] = {}; stale_info = None
    try:
        body, meta = await http.get(WMS_URL, params={"service": "WMS", "version": "1.1.1", "request": "GetCapabilities"}, ttl=300, stale_ok_s=3600, timeout=25, retries=1)
        found = parse_capabilities(body.decode("utf-8", "replace"), retrieved)
        if meta.get("stale"): state = DataState.cached; stale_info = int(meta["stale_age_s"] // 60)
    except Exception as e:
        state = DataState.unavailable; err = f"{type(e).__name__}: {str(e)[:100]}"
    out = []
    for cid, cfg in CATALOG.items():
        f = found.get(cid, {})
        out.append({"id": cid, "title": cfg["title"], "group": cfg["group"], "note": cfg["note"], "time_enabled": cfg["frames"], "available": bool(f.get("available")),
                    "latest_frame": f.get("latest_frame"), "frames": f.get("frames", []), "age_min": f.get("age_min"), "stale": bool(f.get("stale")), "wms_layer": cfg["layer"],
                    "tile_template": tile_template(cfg["layer"], f.get("latest_frame") if cfg["frames"] else None), "tile_template_untimed": tile_template(cfg["layer"]), "problem": None if f.get("available") else ("service unreachable" if err else "layer not advertised by NOAA right now")})
    return {"source": {"id": INFO.id, "name": INFO.name, "url": WMS_URL, "docs": INFO.docs_url, "license": INFO.license, "attribution": "NOAA/NOS nowCOAST (public domain)"},
            "state": state.value, "retrieved_at": retrieved.isoformat(), "stale_cache_age_min": stale_info, "error": err, "layers": out,
            "supported_note": f"{len(CATALOG)} curated layers are supported; nowCOAST publishes ~60 and the rest are intentionally not offered."}
