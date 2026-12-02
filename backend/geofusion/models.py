"""Provenance-carrying data model shared by adapters, spatial engine, workflows and cases."""
from __future__ import annotations
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal
from pydantic import BaseModel, Field, field_validator


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class DataState(str, Enum):
    live = "live"                  # fetched inside its freshness window
    cached = "cached"              # real observation retrieved earlier; age shown
    historical = "historical"      # real past event/dataset with an as-of date
    simulated = "simulated"        # explicitly synthetic — never mixed into live
    forecast = "forecast"
    ai_inferred = "ai-inferred"
    unavailable = "unavailable"


class SourceInfo(BaseModel):
    id: str
    name: str
    url: str
    docs_url: str | None = None
    license: str
    attribution: str
    auth: Literal["none", "optional_key", "key_required", "registration_required"] = "none"
    coverage: str
    refresh_interval_s: int | None = None
    cadence_note: str = ""
    kind: Literal["point", "line", "polygon", "raster", "timeseries", "table", "mixed"] = "mixed"


class Observation(BaseModel):
    """One normalized record. Units are kept in both original and normalized form."""
    source_id: str
    external_id: str | None = None
    kind: Literal["point", "line", "polygon", "raster", "timeseries", "table"] = "point"
    geometry: dict[str, Any] | None = None          # GeoJSON, EPSG:4326 unless crs says otherwise
    crs: str = "EPSG:4326"
    observed_at: datetime | None = None             # when the world was observed (provider time)
    retrieved_at: datetime = Field(default_factory=utcnow)
    props: dict[str, Any] = Field(default_factory=dict)
    original_units: dict[str, str] = Field(default_factory=dict)
    normalized_units: dict[str, str] = Field(default_factory=dict)
    quality_flags: list[str] = Field(default_factory=list)
    record_url: str | None = None
    state: DataState = DataState.cached

    @field_validator("observed_at", "retrieved_at")
    @classmethod
    def _tz(cls, v):
        if v is not None and v.tzinfo is None:
            return v.replace(tzinfo=timezone.utc)
        return v

    def to_feature(self) -> dict[str, Any]:
        p = dict(self.props)
        p.update(_source=self.source_id, _id=self.external_id,
                 _observed_at=self.observed_at.isoformat() if self.observed_at else None,
                 _retrieved_at=self.retrieved_at.isoformat(), _state=self.state.value,
                 _flags=self.quality_flags, _url=self.record_url)
        return {"type": "Feature", "geometry": self.geometry, "properties": p}


class FetchResult(BaseModel):
    source: SourceInfo
    state: DataState
    observations: list[Observation] = Field(default_factory=list)
    retrieved_at: datetime = Field(default_factory=utcnow)
    bbox: tuple[float, float, float, float] | None = None
    warnings: list[str] = Field(default_factory=list)
    cache_hit: bool = False
    error: str | None = None
    raw_meta: dict[str, Any] = Field(default_factory=dict)
    # An outage never means "nothing happened" — callers must read this.
    complete: bool = True

    def feature_collection(self) -> dict[str, Any]:
        return {"type": "FeatureCollection", "features": [o.to_feature() for o in self.observations if o.geometry]}


def valid_lonlat(lon: float | None, lat: float | None) -> bool:
    return (lon is not None and lat is not None and -180 <= lon <= 180 and -90 <= lat <= 90
            and not (lon == 0 and lat == 0))
