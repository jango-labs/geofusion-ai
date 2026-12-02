"""Live Aviation hub: ONE shared, server-side poller for ADS-B regions so any number of browser sessions never multiply provider requests.
Browsers ask for a viewport; the hub snaps it to a shared *region* (circle ≤ 250 nm), polls that region on a provider-friendly cadence only while someone is
looking, retains genuine observations in SQLite for trails, and reports honest LIVE / STALE / OFFLINE status. Positions are last-reported, never extrapolated."""
from __future__ import annotations
import asyncio, math, time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from . import aviation_ref as REF, config, db, http

ADSBLOL_POINT = "https://api.adsb.lol/v2/point"
ADSBLOL_V2 = "https://api.adsb.lol/v2"
ADSBFI_POINT = "https://opendata.adsb.fi/api/v3/lat/{lat:.4f}/lon/{lon:.4f}/dist/{nm}"
ADSBFI_V2 = "https://opendata.adsb.fi/api/v2"
PROVIDERS = ("adsb_lol", "adsb_fi", "opensky")
LABEL = {"adsb_lol": "adsb.lol", "adsb_fi": "adsb.fi", "opensky": "OpenSky"}
ATTRIBUTION = {"adsb_lol": "adsb.lol contributors — ODbL 1.0", "adsb_fi": "adsb.fi open data — personal, non-commercial use; https://adsb.fi",
               "opensky": "The OpenSky Network (anonymous access; research/non-commercial terms)"}
CADENCE_S = {"adsb_lol": None, "adsb_fi": None, "opensky": 30.0}        # None = POLL_INTERVAL_S
RADIUS_STEPS_NM = (25, 50, 100, 150, 200, 250)
POLL_INTERVAL_S = max(8.0, config.AVIATION_POLL_S)
INTEREST_TTL_S = 45.0              # a region is polled only while some browser asked for it in the last 45 s
REGION_KEEP_S = 600.0              # keep an idle region's last data this long (labelled by age)
MAX_ACTIVE_REGIONS = 6
FALLBACK_MIN_S = 30.0              # OpenSky anonymous access is credit-limited: at most one call per region per 30 s
def provider_order() -> tuple[str, ...]:
    o = tuple(x for x in (config.AVIATION_PROVIDERS or "").replace(" ", "").split(",") if x in PROVIDERS)
    return o or PROVIDERS
SEEN_KEEP_S = 900                  # last-known record kept for "signal lost" handling
STALE_AFTER_S = max(30.0, 3 * POLL_INTERVAL_S)
OFFLINE_AFTER_S = 600.0
DEFAULTS = {"retention_min": 120, "max_rows": 1_500_000}


class ZoomIn(ValueError): ...


def _now() -> float: return time.time()


def get_retention_min() -> int:
    r = db.one("SELECT value FROM settings WHERE key='aviation.retention_min'")
    try: return max(15, min(1440, int(r["value"]))) if r else DEFAULTS["retention_min"]
    except (TypeError, ValueError): return DEFAULTS["retention_min"]


def set_retention_min(v: int) -> int:
    v = max(15, min(1440, int(v)))
    with db.tx() as c: c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES('aviation.retention_min',?)", (str(v),))
    return v


# ------------------------------------------------------------------ geometry → shared region
def _hav_nm(lat1, lon1, lat2, lon2) -> float:
    return REF.haversine_km(lat1, lon1, lat2, lon2) / 1.852


def region_for(bbox: tuple[float, float, float, float]) -> tuple[str, float, float, int, bool]:
    """Snap a viewport to a shared region: centre on a 0.5° grid, radius from a fixed ladder. Nearby viewports therefore share one provider poll.
    A viewport needing more than the provider's 250 nm limit is clipped to the central 250 nm circle (flagged, never silently)."""
    w, s, e, n = bbox
    lat = round(((s + n) / 2) * 2) / 2; lon = round(((w + e) / 2) * 2) / 2
    need = max(_hav_nm(lat, lon, la, lo) for la in (s, n) for lo in (w, e))
    for r in RADIUS_STEPS_NM:
        if need <= r: return f"{lat:.1f},{lon:.1f},{r}", lat, lon, r, False
    return f"{lat:.1f},{lon:.1f},{RADIUS_STEPS_NM[-1]}", lat, lon, RADIUS_STEPS_NM[-1], True


# ------------------------------------------------------------------ normalisation (compact records; only what the provider reported)
def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def norm_adsblol(doc: dict, retrieved: float, src: str = "adsb_lol") -> list[dict]:
    """readsb-style v2/v3 JSON (adsb.lol and adsb.fi share it). `now` is epoch ms (or s in older v2 replies)."""
    nw = doc.get("now") or retrieved * 1000; now = (nw / 1000.0) if nw > 1e11 else float(nw); out = []
    for a in (doc.get("ac") or doc.get("aircraft") or []):
        lat, lon, hx = _num(a.get("lat")), _num(a.get("lon")), a.get("hex")
        if hx is None or lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180) or hx.startswith("~"): continue
        seen = _num(a.get("seen_pos", a.get("seen"))); t = now - seen if seen is not None else now
        ab = a.get("alt_baro"); ground = ab == "ground"
        trk = _num(a.get("track")); hsrc = "track"
        if trk is None:
            trk = _num(a.get("true_heading")) if _num(a.get("true_heading")) is not None else _num(a.get("mag_heading")); hsrc = "heading" if trk is not None else None
        out.append({"hex": hx.lower(), "cs": (a.get("flight") or "").strip() or None, "reg": a.get("r"), "type": a.get("t"), "desc": a.get("desc"), "own": a.get("ownOp"),
                    "lat": lat, "lon": lon, "alt": 0 if ground else _num(ab), "gnd": ground, "alt_geom": _num(a.get("alt_geom")), "gs": _num(a.get("gs")), "trk": trk, "hsrc": hsrc,
                    "vr": _num(a.get("baro_rate", a.get("geom_rate"))), "sq": a.get("squawk"), "cat": a.get("category"), "emg": a.get("emergency") if a.get("emergency") not in (None, "none") else None,
                    "t": round(t, 1), "src": src, "mlat": bool(a.get("mlat")), "tisb": str(a.get("type", "")).startswith("tisb"), "dbf": a.get("dbFlags")})
    return out


def norm_opensky(doc: dict, retrieved: float) -> list[dict]:
    from .adapters.aviation import normalize_opensky
    out = []
    for o in normalize_opensky(doc, datetime.fromtimestamp(retrieved, tz=timezone.utc)):
        p = o.props; lon, lat = o.geometry["coordinates"]
        out.append({"hex": p["hex"], "cs": p.get("callsign"), "reg": None, "type": None, "desc": None, "own": None, "lat": lat, "lon": lon, "alt": p.get("alt_baro_ft"), "gnd": bool(p.get("on_ground")), "alt_geom": None,
                    "gs": p.get("ground_speed_kt"), "trk": p.get("track_deg"), "hsrc": "track" if p.get("track_deg") is not None else None, "vr": p.get("vertical_rate_fpm"), "sq": None, "cat": None, "emg": None,
                    "t": o.observed_at.timestamp(), "src": "opensky", "mlat": False, "tisb": False, "dbf": None})
    return out


@dataclass
class Region:
    key: str; lat: float; lon: float; r_nm: int
    aircraft: dict = field(default_factory=dict)
    seq: int = 0; last_ok: float | None = None; last_attempt: float = 0.0; last_error: str | None = None; fails: int = 0
    next_poll: float = 0.0; source: str | None = None; provider_total: int | None = None
    interest: dict = field(default_factory=dict)           # client id -> expiry (epoch)
    fallback_last: float = 0.0; polls: int = 0; last_used: float = 0.0
    warnings: list = field(default_factory=list)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock); interval: float = 10.0

    def active(self, now: float) -> bool: return any(exp > now for exp in self.interest.values())

    def bbox(self) -> tuple[float, float, float, float]:
        dl = self.r_nm / 60.0; dn = dl / max(0.1, math.cos(math.radians(self.lat)))
        return (self.lon - dn, self.lat - dl, self.lon + dn, self.lat + dl)


@dataclass
class ProviderState:
    name: str; blocked_until: float = 0.0; backoff: float = 60.0; fails: int = 0; calls: int = 0; last_ok: float | None = None; last_error: str | None = None
    limit_text: str | None = None; remaining: int | None = None; reset_at: float | None = None; block_reason: str | None = None


class Hub:
    def __init__(self):
        self.regions: dict[str, Region] = {}; self.seen: dict[str, dict] = {}; self.task: asyncio.Task | None = None; self._loop = None
        self.prov = {n: ProviderState(n) for n in PROVIDERS}; self.last_prune = 0.0
        self.fetchers = {"adsb_lol": self._fetch_adsblol, "adsb_fi": self._fetch_adsbfi, "opensky": self._fetch_opensky}      # replaceable in tests
        self.paused_global = False; self._load_blocks()

    def _load_blocks(self) -> None:
        """A daily-allowance block survives restarts, so a restarted server does not spend a request to rediscover it."""
        try:
            for n in PROVIDERS:
                r = db.one("SELECT value FROM settings WHERE key=?", (f"aviation.block.{n}",))
                if r:
                    until, _, reason = r["value"].partition("|")
                    if float(until) > _now(): self.prov[n].blocked_until = float(until); self.prov[n].block_reason = reason or "persisted block"
        except Exception: pass

    def _save_block(self, name: str) -> None:
        ps = self.prov[name]
        try:
            with db.tx() as c: c.execute("INSERT OR REPLACE INTO settings(key,value) VALUES(?,?)", (f"aviation.block.{name}", f"{ps.blocked_until}|{ps.block_reason or ''}"))
        except Exception: pass

    @property
    def provider_calls(self) -> dict: return {n: p.calls for n, p in self.prov.items()}
    # test/adapter hooks (kept for compatibility): primary = adsb.lol, second = adsb.fi, fallback = OpenSky
    fetch_primary = property(lambda self: self.fetchers["adsb_lol"], lambda self, f: self.fetchers.__setitem__("adsb_lol", f))
    fetch_second = property(lambda self: self.fetchers["adsb_fi"], lambda self, f: self.fetchers.__setitem__("adsb_fi", f))
    fetch_fallback = property(lambda self: self.fetchers["opensky"], lambda self, f: self.fetchers.__setitem__("opensky", f))

    def _note_limits(self, name: str, headers: dict | None) -> None:
        h = headers or {}; ps = self.prov[name]
        if "x-ratelimit-limit" in h: ps.limit_text = h["x-ratelimit-limit"]
        try: ps.remaining = int(h["x-ratelimit-remaining"]) if "x-ratelimit-remaining" in h else ps.remaining
        except ValueError: pass
        try: ps.reset_at = _now() + int(h["x-ratelimit-reset"]) if "x-ratelimit-reset" in h else ps.reset_at
        except ValueError: pass

    # ---------------- providers (server-side only; no credentials)
    async def _fetch_adsblol(self, r: Region) -> list[dict]:
        self.prov["adsb_lol"].calls += 1
        doc, meta = await http.get_json(f"{ADSBLOL_POINT}/{r.lat:.4f}/{r.lon:.4f}/{r.r_nm}", ttl=0, retries=0)
        self._note_limits("adsb_lol", meta.get("headers")); r.provider_total = doc.get("total")
        return norm_adsblol(doc, _now(), "adsb_lol")

    async def _fetch_adsbfi(self, r: Region) -> list[dict]:
        self.prov["adsb_fi"].calls += 1
        doc, meta = await http.get_json(ADSBFI_POINT.format(lat=r.lat, lon=r.lon, nm=r.r_nm), ttl=0, retries=0)
        r.provider_total = doc.get("total")
        return norm_adsblol(doc, _now(), "adsb_fi")

    async def _fetch_opensky(self, r: Region) -> list[dict]:
        self.prov["opensky"].calls += 1
        w, s, e, n = r.bbox()
        doc, _ = await http.get_json("https://opensky-network.org/api/states/all", params={"lamin": s, "lomin": w, "lamax": n, "lomax": e}, ttl=0, retries=0)
        return norm_opensky(doc, _now())

    # ---------------- lifecycle
    def ensure_running(self) -> None:
        loop = asyncio.get_running_loop()
        if self.task is None or self.task.done() or self._loop is not loop:
            self._loop = loop; self.task = loop.create_task(self._run())

    async def _run(self):
        while True:
            try:
                await asyncio.sleep(1.0); now = _now()
                if self.paused_global: continue
                due = [r for r in self.regions.values() if r.active(now) and r.next_poll <= now]
                for r in sorted(due, key=lambda x: x.next_poll)[:MAX_ACTIVE_REGIONS]:
                    await self.poll(r)
                self._gc(now)
                if now - self.last_prune > 60: self.last_prune = now; await asyncio.to_thread(self.prune)
            except asyncio.CancelledError: raise
            except Exception: pass

    def _gc(self, now: float):
        for k in [k for k, r in self.regions.items() if not r.active(now) and now - r.last_used > REGION_KEEP_S]: self.regions.pop(k, None)
        for h in [h for h, a in self.seen.items() if now - a["_seen_at"] > SEEN_KEEP_S]: self.seen.pop(h, None)

    # ---------------- polling one region
    async def poll(self, r: Region, *, force: bool = False) -> bool:
        async with r.lock:                         # concurrent callers (several sessions, loop + first view) wait for ONE provider request and share its result
            return await self._poll_locked(r, force)

    async def _poll_locked(self, r: Region, force: bool) -> bool:
        now = _now()
        if r.last_ok is not None and now - r.last_attempt < 1.0: return True          # a poll finished a moment ago — reuse it
        if not force and r.next_poll > now: return r.last_ok is not None
        r.last_attempt = now; r.polls += 1; r.warnings = []; items = None; failures: list[str] = []; order = provider_order()
        for name in order:
            ps = self.prov[name]
            if now < ps.blocked_until:                # a provider that refused or failed is paused for EVERY region, not just the one that noticed
                failures.append(f"{LABEL[name]} paused for another {int(ps.blocked_until - now)} s ({ps.block_reason or 'recent failure'})"); continue
            if name == "opensky" and now - r.fallback_last < FALLBACK_MIN_S: failures.append("OpenSky anonymous: at most one call per 30 s per region"); continue
            try:
                if name == "opensky": r.fallback_last = now
                items = await self.fetchers[name](r); r.source = name; ps.fails = 0; ps.backoff = 60.0; ps.last_ok = _now(); ps.last_error = None; ps.block_reason = None
                # NOTE: success-response x-ratelimit-* headers are recorded for the status page only. Their per-policy semantics (4/s, 60/min, 500/day) are not documented, so only an actual HTTP 429 pauses a provider.
                break
            except Exception as e:                    # noqa: BLE001 — every provider failure is handled, never raised into the loop
                status = getattr(e, "status", None); ps.last_error = str(e); ps.fails += 1; self._note_limits(name, getattr(e, "headers", None)); failures.append(f"{LABEL[name]}: {e}")
                if status == 429:
                    reset = max(0.0, (ps.reset_at or 0) - now) if ps.reset_at and ps.reset_at - now > 120 else 0.0
                    wait = min(86400.0, reset) if reset else (max(ps.backoff, 600.0) if name == "opensky" else ps.backoff); ps.blocked_until = now + wait; ps.backoff = min(300.0, ps.backoff * 2)
                    ps.block_reason = f"HTTP 429{' — daily allowance used, resets ' + datetime.fromtimestamp(ps.reset_at, tz=timezone.utc).strftime('%H:%M') + 'Z' if reset else ''}"
                    failures[-1] += f" — paused {int(wait)} s"
                    if wait >= 600: self._save_block(name)
                else: ps.blocked_until = now + min(120.0, 10.0 * 2 ** (ps.fails - 1)); ps.block_reason = "recent failure"
        r.last_error = "; ".join(failures) if failures else None
        if items is None:
            r.fails += 1; back = min(300.0, POLL_INTERVAL_S * (2 ** min(r.fails, 5)))
            soonest = min((self.prov[n].blocked_until - now for n in order if self.prov[n].blocked_until > now), default=back)
            r.next_poll = _now() + max(POLL_INTERVAL_S, min(back, soonest) if soonest > 0 else back); return False
        if r.source != order[0]: r.warnings.append(f"{LABEL[order[0]]} unavailable ({failures[0] if failures else 'paused'}) — showing {LABEL[r.source]}{' anonymous fallback (lower resolution, credit-limited)' if r.source == 'opensky' else ' (shared open data; personal, non-commercial use)'}")
        # success
        fetched = _now(); r.fails = 0; r.last_ok = fetched; r.last_error = None; r.interval = CADENCE_S[r.source] or POLL_INTERVAL_S; r.next_poll = fetched + r.interval
        for a in items: a["_seen_at"] = fetched
        r.aircraft = {a["hex"]: a for a in items}; r.seq += 1
        for a in items:
            old = self.seen.get(a["hex"])
            if old is None or a["t"] >= old["t"]: self.seen[a["hex"]] = a
        await asyncio.to_thread(self.store, items)
        return True

    # ---------------- retention
    def store(self, items: list[dict]) -> int:
        rows = [(a["hex"], int(round(a["t"])), a["lon"], a["lat"], a["alt"], a["gs"], a["trk"], a["vr"], a["src"], 1 if a["gnd"] else 0) for a in items]
        with db.tx() as c:
            c.executemany("INSERT OR IGNORE INTO ac_obs(hex,t,lon,lat,alt_ft,gs_kt,trk,vr_fpm,src,gnd) VALUES(?,?,?,?,?,?,?,?,?,?)", rows)
        return len(rows)

    def prune(self) -> int:
        cutoff = int(_now() - get_retention_min() * 60)
        with db.tx() as c:
            n = c.execute("DELETE FROM ac_obs WHERE t < ?", (cutoff,)).rowcount
            over = c.execute("SELECT COUNT(*) n FROM ac_obs").fetchone()["n"] - DEFAULTS["max_rows"]
            if over > 0: c.execute("DELETE FROM ac_obs WHERE rowid IN (SELECT rowid FROM ac_obs ORDER BY t ASC LIMIT ?)", (over,))
        return n

    # ---------------- browser-facing snapshot
    def _status(self, r: Region) -> tuple[str, float | None]:
        if r.last_ok is None: return ("OFFLINE", None)
        age = _now() - r.last_ok
        return ("LIVE" if age <= max(STALE_AFTER_S, 2.5 * r.interval) and r.fails == 0 else "STALE" if age <= OFFLINE_AFTER_S else "OFFLINE", round(age, 1))

    async def snapshot(self, bbox: tuple[float, float, float, float], client: str, *, since: str | None = None, force: bool = False, wait_s: float = 12.0) -> dict:
        self.ensure_running()
        key, lat, lon, rn, clipped = region_for(bbox); now = _now()
        r = self.regions.get(key)
        if r is None:
            while sum(1 for x in self.regions.values() if x.active(now)) >= MAX_ACTIVE_REGIONS:
                oldest = min((x for x in self.regions.values() if x.active(now)), key=lambda x: x.last_used)
                oldest.interest.clear()
            r = self.regions[key] = Region(key, lat, lon, rn)
        r.interest[client] = now + INTEREST_TTL_S; r.last_used = now
        for c in [c for c, e in r.interest.items() if e < now]: r.interest.pop(c, None)
        if r.last_ok is None and r.fails == 0:
            try: await asyncio.wait_for(asyncio.shield(self.poll(r, force=True)), timeout=wait_s)
            except asyncio.TimeoutError: pass
        elif force and now - r.last_attempt >= 5.0: await self.poll(r, force=True)
        status, age = self._status(r)
        w, s, e, n = bbox; mx, my = (e - w) * 0.05, (n - s) * 0.05
        base = {"region": {"key": r.key, "lat": r.lat, "lon": r.lon, "radius_nm": r.r_nm}, "seq": r.seq, "token": f"{r.key}:{r.seq}", "status": status, "age_s": age,
                "last_success_at": datetime.fromtimestamp(r.last_ok, tz=timezone.utc).isoformat() if r.last_ok else None, "source": r.source, "poll_interval_s": r.interval,
                "next_poll_in_s": max(0.0, round(r.next_poll - now, 1)) if r.last_ok or r.fails else None, "error": r.last_error, "warnings": r.warnings, "consecutive_failures": r.fails,
                "provider_total": r.provider_total, "server_time": now, "shared_clients": len([1 for c, x in r.interest.items() if x > now]),
                "attribution": ATTRIBUTION.get(r.source or "", None), "source_label": LABEL.get(r.source or "", None)}
        if clipped: base["warnings"] = [f"The map view is wider than the provider limit (250 nm radius): showing the central {r.r_nm} nm only — zoom in for the whole view."] + base["warnings"]
        base["clipped"] = clipped
        if since is not None and since == base["token"] and not force: return {**base, "unchanged": True}      # same region AND same sequence (a bare counter could collide across regions)
        ac = []
        for a in r.aircraft.values():
            if not (w - mx <= a["lon"] <= e + mx and s - my <= a["lat"] <= n + my): continue
            if clipped and _hav_nm(r.lat, r.lon, a["lat"], a["lon"]) > r.r_nm: continue
            rec = {k: a[k] for k in ("hex", "cs", "reg", "type", "lat", "lon", "alt", "gnd", "gs", "trk", "vr", "sq", "cat", "emg", "t", "src", "mlat", "tisb")}
            if a.get("hsrc") == "heading": rec["hsrc"] = "heading"
            rec["own"] = _owner(a); rec["age_s"] = round(max(0.0, (r.last_ok or now) - a["t"]) if r.last_ok else 0.0, 1)
            ac.append(rec)
        return {**base, "unchanged": False, "count": len(ac), "aircraft": ac}

    # ---------------- search across everything the hub currently holds, then the provider's global lookup endpoints
    def search_local(self, text: str, limit: int = 25) -> list[dict]:
        t = text.strip().lower()
        if len(t) < 2: return []
        out = {}
        for a in list(self.seen.values()):
            al = REF.airline_for_callsign(a["cs"]); hay = [a["hex"], (a["cs"] or "").lower(), (a["reg"] or "").lower(), (_owner(a) or "").lower(), (al["name"].lower() if al else ""), (al["flight_number_iata"] or "").lower() if al else ""]
            if any(t in h for h in hay if h):
                out[a["hex"]] = {k: a[k] for k in ("hex", "cs", "reg", "type", "lat", "lon", "alt", "gs", "trk", "t")} | {"own": _owner(a), "airline": al["name"] if al else None}
        return list(out.values())[:limit]

    async def search_provider(self, text: str) -> list[dict]:
        """Global hex / registration / callsign lookups (adsb.lol, then adsb.fi when adsb.lol is paused or empty). Used only when nothing local matched; cached 10 s."""
        t = text.strip().upper().replace(" ", "")
        if not (2 <= len(t) <= 12) or not t.replace("-", "").isalnum(): return []
        kinds = []
        if len(t) == 6 and all(c in "0123456789ABCDEF" for c in t): kinds.append(("hex", t.lower()))
        kinds += [("callsign", t), ("reg", t)]
        now = _now()
        for prov in [p for p in provider_order() if p in ("adsb_lol", "adsb_fi")]:
            if now < self.prov[prov].blocked_until: continue
            for kind, val in kinds:
                url = f"{ADSBLOL_V2}/{kind}/{val}" if prov == "adsb_lol" else f"{ADSBFI_V2}/{'registration' if kind == 'reg' else kind}/{val}"
                try:
                    self.prov[prov].calls += 1; doc, meta = await http.get_json(url, ttl=10, retries=0); self._note_limits(prov, meta.get("headers"))
                except Exception as e:                # noqa: BLE001
                    if getattr(e, "status", None) == 429: self.prov[prov].blocked_until = _now() + 60; self.prov[prov].block_reason = "HTTP 429 on lookup"; break
                    continue
                items = norm_adsblol(doc, _now(), prov)
                if items:
                    for a in items: a["_seen_at"] = _now(); self.seen.setdefault(a["hex"], a)
                    return [{k: a[k] for k in ("hex", "cs", "reg", "type", "lat", "lon", "alt", "gs", "trk", "t")} | {"own": _owner(a), "via": f"{LABEL[prov]} {kind} lookup"} for a in items[:10]]
        return []

    def last_known(self, hexid: str) -> dict | None:
        return self.seen.get(hexid.lower())


def _owner(a: dict) -> str | None:
    if a.get("own"): return a["own"]
    r = REF.aircraft_by_hex(a["hex"]) if REF_ready() else None
    return (r or {}).get("owner") or None


def REF_ready() -> bool:
    return REF.REF_DB.exists()


HUB = Hub()


# ------------------------------------------------------------------ trail from retained observations (never reconstructed)
def trail(hexid: str, minutes: int) -> dict:
    minutes = max(1, min(get_retention_min(), int(minutes))); cutoff = int(_now() - minutes * 60)
    rows = db.rows("SELECT t, lon, lat, alt_ft, gs_kt, trk, vr_fpm, gnd, src FROM ac_obs WHERE hex=? AND t>=? ORDER BY t", (hexid.lower(), cutoff))
    segs, cur, gaps = [], [], []
    for r in rows:
        if cur and r["t"] - cur[-1]["t"] > 180:           # a gap > 3 min is signal loss: the line is NOT drawn across it
            gaps.append({"from": cur[-1]["t"], "to": r["t"], "seconds": r["t"] - cur[-1]["t"]}); segs.append(cur); cur = []
        cur.append(r)
    if cur: segs.append(cur)
    return {"hex": hexid.lower(), "minutes": minutes, "retention_min": get_retention_min(), "points": rows, "n": len(rows), "segments": [[[p["lon"], p["lat"]] for p in s] for s in segs if len(s) > 1], "gaps": gaps,
            "first_t": rows[0]["t"] if rows else None, "last_t": rows[-1]["t"] if rows else None,
            "note": ("Observed positions this app retained; the line is broken wherever observations are more than 3 minutes apart. Nothing is interpolated or reconstructed." if rows else
                     "No retained observations for this aircraft in the selected window — the trail starts from when this app first saw it.")}


def replay_frames(bbox: tuple[float, float, float, float], minutes: int, step_s: int = 10, max_frames: int = 90, max_ac: int = 600) -> dict:
    """Frames built only from retained observations: at each step the latest observation at-or-before that time (≤ 120 s old) per aircraft. No interpolation."""
    minutes = max(1, min(get_retention_min(), int(minutes))); t1 = int(_now()); t0 = t1 - minutes * 60
    w, s, e, n = bbox
    rows = db.rows("SELECT hex, t, lon, lat, alt_ft, gs_kt, trk, gnd FROM ac_obs WHERE t>=? AND lon BETWEEN ? AND ? AND lat BETWEEN ? AND ? ORDER BY t", (t0 - 120, w, e, s, n))
    if not rows: return {"frames": [], "t0": t0, "t1": t1, "note": "No retained observations in this view and window."}
    step = max(step_s, math.ceil((t1 - t0) / max_frames)); by_hex: dict[str, list] = {}
    for r in rows: by_hex.setdefault(r["hex"], []).append(r)
    frames = []
    for ft in range(t0, t1 + 1, step):
        fr = []
        for hx, lst in by_hex.items():
            best = None
            for r in lst:
                if r["t"] <= ft: best = r
                else: break
            if best and ft - best["t"] <= 120: fr.append(best)
        frames.append({"t": ft, "aircraft": fr[:max_ac]})
    return {"frames": frames, "t0": t0, "t1": t1, "step_s": step, "note": "Replay of observations retained by this app. Each frame shows each aircraft's latest retained observation (≤ 2 min old); positions are never interpolated."}
