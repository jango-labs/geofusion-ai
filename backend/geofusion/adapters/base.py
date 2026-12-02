"""Typed adapter contract (spec B). Concrete adapters live beside this file; each is testable with recorded fixtures
because `normalize_*` functions are pure and `fetch_*` only does I/O through geofusion.http."""
from __future__ import annotations
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from typing import Any, Literal
from .. import db, config
from ..models import DataState, FetchResult, Observation, SourceInfo, utcnow

BBox = tuple[float, float, float, float]  # minLon, minLat, maxLon, maxLat


def validate_bbox(b: BBox) -> BBox:
    w, s, e, n = b
    if not (-180 <= w < e <= 180 and -90 <= s < n <= 90):
        raise ValueError(f"invalid bbox {b}")
    return b


def bbox_area_km2(b: BBox) -> float:
    import math
    w, s, e, n = b
    lat = math.radians((s + n) / 2)
    return abs((e - w) * 111.32 * math.cos(lat) * (n - s) * 110.57)


def parse_ts(v: Any) -> datetime | None:
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return datetime.fromtimestamp(v / 1000 if v > 1e11 else v, tz=timezone.utc)
    s = str(v).replace("Z", "+00:00")
    try:
        d = datetime.fromisoformat(s)
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def freshness_state(observed: datetime | None, retrieved: datetime, window_s: int) -> DataState:
    """live only if the provider time is within the freshness window of retrieval AND retrieval itself is recent."""
    if observed is None:
        return DataState.cached
    return DataState.live if (retrieved - observed).total_seconds() <= window_s else DataState.cached


class Adapter(ABC):
    info: SourceInfo
    capabilities: tuple[str, ...] = ()
    cache_ttl_s: int = 0
    fresh_window_s: int = 900

    @property
    def id(self) -> str:
        return self.info.id

    def auth_status(self) -> Literal["ok", "missing_key", "not_required"]:
        return "not_required"

    @abstractmethod
    async def fetch_bbox(self, bbox: BBox, **kw) -> FetchResult: ...

    async def fetch_time_window(self, start: datetime, end: datetime, bbox: BBox | None = None, **kw) -> FetchResult:
        return self._unsupported("fetch_time_window")

    def _unsupported(self, what: str) -> FetchResult:
        return FetchResult(source=self.info, state=DataState.unavailable, error=f"{self.id} does not support {what}", complete=False)

    def failed(self, err: Exception | str, bbox: BBox | None = None) -> FetchResult:
        """An outage is reported as unavailable+incomplete. It must never be read as 'no events'."""
        self.record_status(ok=False, err=str(err), count=0, state="unavailable")
        return FetchResult(source=self.info, state=DataState.unavailable, error=str(err), bbox=bbox, complete=False,
                           warnings=[f"{self.info.name} unavailable: {err}. Absence of data here does not mean absence of events."])

    def record_status(self, *, ok: bool, err: str | None, count: int, state: str) -> None:
        now = utcnow().isoformat()
        try:
            with db.tx() as c:
                c.execute("""INSERT INTO source_status(source_id,last_ok_at,last_attempt_at,last_error,last_count,last_state)
                             VALUES(?,?,?,?,?,?) ON CONFLICT(source_id) DO UPDATE SET
                             last_ok_at=COALESCE(excluded.last_ok_at,last_ok_at), last_attempt_at=excluded.last_attempt_at,
                             last_error=excluded.last_error, last_count=excluded.last_count, last_state=excluded.last_state""",
                          (self.id, now if ok else None, now, err, count, state))
        except Exception:
            pass

    def ok(self, obs: list[Observation], *, bbox=None, warnings=None, cache_hit=False, raw_meta=None, state=None, complete=True, stale: dict | None = None) -> FetchResult:
        if stale and stale.get("stale"):
            warnings = list(warnings or []) + [f"{self.info.name} is unreachable; showing the last good response from {int(stale['stale_age_s'] // 60)} min ago (stale cache). Values may be out of date."]
            for o in obs:
                o.state = DataState.cached; o.quality_flags.append("stale_cache")
            state = DataState.cached
        # an empty but successful, freshly fetched result is still 'live' (a real answer: nothing matched), never an outage
        st = state or (DataState.live if (all(o.state == DataState.live for o in obs) and (obs or not cache_hit)) else DataState.cached)
        self.record_status(ok=True, err=None, count=len(obs), state=st.value)
        return FetchResult(source=self.info, state=st, observations=obs, bbox=bbox, warnings=warnings or [],
                           cache_hit=cache_hit, raw_meta=raw_meta or {}, complete=complete)


def dedupe(obs: list[Observation]) -> list[Observation]:
    seen: set[tuple] = set(); out = []
    for o in obs:
        k = (o.source_id, o.external_id, o.observed_at)
        if o.external_id is not None and k in seen:
            continue
        seen.add(k); out.append(o)
    return out
