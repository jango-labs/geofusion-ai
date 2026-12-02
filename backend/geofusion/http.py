"""Safe outbound HTTP: fixed host allowlist (SSRF guard), timeouts, bounded retry with exponential backoff + jitter,
per-host concurrency/min-interval, response-size cap, and a quota-bounded disk cache. Adapters never take URLs from users."""
from __future__ import annotations
import asyncio, hashlib, json, random, time
from pathlib import Path
from urllib.parse import urlparse
import httpx
from . import config

class HostNotAllowed(Exception): ...
class UpstreamError(Exception):
    def __init__(self, msg, status=None, retry_after=None, headers=None):
        super().__init__(msg); self.status = status; self.retry_after = retry_after; self.headers = headers or {}


def _rl_headers(h) -> dict:
    """Rate-limit related response headers (e.g. adsb.lol: x-ratelimit-limit '500, 4;w=1, 60;w=60, 500;w=86400', -remaining, -reset)."""
    return {k.lower(): v for k, v in h.items() if k.lower().startswith("x-ratelimit") or k.lower() == "retry-after"}

# Every host any adapter may contact. Anything else is refused before a socket is opened.
ALLOWED_HOSTS: dict[str, float] = {      # host -> minimum seconds between requests
    "api.weather.gov": 0.5, "earthquake.usgs.gov": 0.3, "api.adsb.lol": 2.0, "opendata.adsb.fi": 1.1, "opensky-network.org": 5.0,
    "www.ndbc.noaa.gov": 0.5, "firms.modaps.eosdis.nasa.gov": 1.0, "www.fema.gov": 0.5, "hazards.fema.gov": 1.0,
    "data.cms.gov": 0.5, "tigerweb.geo.census.gov": 0.7, "www2.census.gov": 1.0, "geocoding.geo.census.gov": 1.0,
    "svi.cdc.gov": 1.0, "www.nhc.noaa.gov": 0.5, "nowcoast.noaa.gov": 0.5, "opengeo.ncep.noaa.gov": 0.5,
    "api.census.gov": 0.5, "stream.aisstream.io": 1.0, "coast.noaa.gov": 2.0, "marinecadastre.gov": 2.0,
    "services.arcgis.com": 1.0, "services1.arcgis.com": 1.0, "services2.arcgis.com": 1.0,
    "ourairports.com": 1.0, "davidmegginson.github.io": 1.0, "commons.wikimedia.org": 1.0, "upload.wikimedia.org": 1.0, "thumb.wikimedia.org": 1.0,
    "github.com": 1.0, "raw.githubusercontent.com": 1.0, "objects.githubusercontent.com": 1.0, "release-assets.githubusercontent.com": 1.0,
    "naciscdn.org": 1.0, "dataverse.harvard.edu": 1.0, "www.naturalearthdata.com": 1.0,
    "api.eia.gov": 1.0, "nowcoast.noaa.gov": 0.5, "mesonet.agron.iastate.edu": 1.5, "data.transportation.gov": 1.0, "gis.ngdc.noaa.gov": 1.0, "basemap.nationalmap.gov": 0.2,
}
_last: dict[str, float] = {}
_sems: dict[str, asyncio.Semaphore] = {}


def _guard(url: str) -> str:
    u = urlparse(url)
    if u.scheme != "https" and not (u.scheme == "http" and u.hostname in ("127.0.0.1", "localhost") and u.port == 11434):
        raise HostNotAllowed(f"scheme not allowed: {u.scheme}")
    host = u.hostname or ""
    if host not in ALLOWED_HOSTS and host not in ("127.0.0.1", "localhost"):
        raise HostNotAllowed(f"host not on allowlist: {host}")
    return host


def _cache_path(url: str, params: dict | None) -> Path:
    h = hashlib.sha256((url + json.dumps(params or {}, sort_keys=True)).encode()).hexdigest()[:40]
    return config.CACHE / h[:2] / h


def cache_usage() -> int:
    if not config.CACHE.exists():
        return 0
    return sum(f.stat().st_size for f in config.CACHE.rglob("*") if f.is_file())


def prune_cache(max_bytes: int = config.CACHE_QUOTA_BYTES) -> int:
    """Delete oldest entries until under quota. Returns bytes freed."""
    files = sorted((f for f in config.CACHE.rglob("*") if f.is_file()), key=lambda f: f.stat().st_mtime)
    total = sum(f.stat().st_size for f in files); freed = 0
    for f in files:
        if total <= max_bytes:
            break
        s = f.stat().st_size; f.unlink(missing_ok=True); total -= s; freed += s
    return freed


async def get(url: str, *, params: dict | None = None, headers: dict | None = None, ttl: int = 0, stale_ok_s: int = 0,
              retries: int = 3, timeout: float = config.HTTP_TIMEOUT_S, max_bytes: int = config.HTTP_MAX_BYTES,
              client: httpx.AsyncClient | None = None) -> tuple[bytes, dict]:
    """Returns (body, meta). meta: status, cache_hit, fetched_at(epoch), url. Raises UpstreamError / HostNotAllowed."""
    host = _guard(url)
    cp = _cache_path(url, params)
    if ttl and cp.exists() and time.time() - cp.stat().st_mtime < ttl:
        return cp.read_bytes(), {"status": 200, "cache_hit": True, "fetched_at": cp.stat().st_mtime, "url": url}
    sem = _sems.setdefault(host, asyncio.Semaphore(2))
    hdr = {"User-Agent": config.USER_AGENT, "Accept": "*/*"}; hdr.update(headers or {})
    own = client is None; hdrs: dict = {}
    client = client or httpx.AsyncClient(follow_redirects=False, timeout=timeout)
    last_err: Exception | None = None
    try:
        for attempt in range(retries + 1):
            async with sem:
                gap = ALLOWED_HOSTS.get(host, 1.0) - (time.monotonic() - _last.get(host, 0))
                if gap > 0:
                    await asyncio.sleep(gap)
                _last[host] = time.monotonic()
                try:
                    cur, cur_params, hops = url, params, 0
                    while True:
                        async with client.stream("GET", cur, params=cur_params, headers=hdr, timeout=timeout) as r:
                            if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                                # redirects are followed manually so EVERY hop passes the host allow-list (no redirect-based SSRF)
                                hops += 1
                                if hops > 5: raise UpstreamError(f"{host} too many redirects")
                                from urllib.parse import urljoin
                                cur = urljoin(str(r.url), r.headers["location"]); cur_params = None; _guard(cur)
                                continue
                            hdrs = _rl_headers(r.headers)
                            if r.status_code in (429, 503, 502, 504):
                                ra = r.headers.get("retry-after")
                                raise UpstreamError(f"{host} {r.status_code}", r.status_code, float(ra) if ra and ra.isdigit() else None, hdrs)
                            if r.status_code >= 400:
                                raise UpstreamError(f"{host} HTTP {r.status_code}", r.status_code, None, hdrs)
                            buf = bytearray()
                            async for chunk in r.aiter_bytes():
                                buf.extend(chunk)
                                if len(buf) > max_bytes:
                                    raise UpstreamError(f"{host} response exceeds {max_bytes} bytes")
                            body = bytes(buf)
                        break
                except (httpx.TimeoutException, httpx.TransportError) as e:
                    last_err = UpstreamError(f"{host} transport error: {type(e).__name__}")
                    body = None
                except UpstreamError as e:
                    if e.status and e.status < 500 and e.status != 429:
                        raise
                    last_err = e; body = None
            if body is not None:
                if ttl:
                    cp.parent.mkdir(parents=True, exist_ok=True); cp.write_bytes(body)
                return body, {"status": 200, "cache_hit": False, "fetched_at": time.time(), "url": url, "headers": hdrs}
            if attempt < retries:
                ra = getattr(last_err, "retry_after", None)
                await asyncio.sleep(min(ra or (2 ** attempt) + random.random(), 30))
        if stale_ok_s and cp.exists() and time.time() - cp.stat().st_mtime <= stale_ok_s:
            age = time.time() - cp.stat().st_mtime       # provider unreachable: serve the last good response, clearly marked stale
            return cp.read_bytes(), {"status": 200, "cache_hit": True, "stale": True, "stale_age_s": age, "fetched_at": cp.stat().st_mtime, "url": url, "upstream_error": str(last_err)}
        raise last_err or UpstreamError("unknown failure")
    finally:
        if own:
            await client.aclose()


async def get_json(url: str, **kw):
    body, meta = await get(url, **kw)
    return json.loads(body), meta


async def stale_cache(url: str, params: dict | None = None) -> tuple[bytes, float] | None:
    """Return an expired cache entry (for outage fallback, always labelled cached)."""
    cp = _cache_path(url, params)
    if cp.exists():
        return cp.read_bytes(), cp.stat().st_mtime
    return None


async def post_multipart(url: str, *, files: dict, data: dict | None = None, timeout: float = 120.0) -> bytes:
    """POST for the Census batch geocoder only (host allowlisted). No retries on 4xx."""
    host = _guard(url)
    gap = ALLOWED_HOSTS.get(host, 1.0) - (time.monotonic() - _last.get(host, 0))
    if gap > 0:
        await asyncio.sleep(gap)
    _last[host] = time.monotonic()
    async with httpx.AsyncClient(follow_redirects=False, timeout=timeout) as c:
        r = await c.post(url, files=files, data=data, headers={"User-Agent": config.USER_AGENT})
        if r.status_code >= 400:
            raise UpstreamError(f"{host} HTTP {r.status_code}", r.status_code)
        return r.content
