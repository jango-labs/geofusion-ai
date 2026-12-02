"""Plan executor: validated, allowlisted tools over a closed dataset registry. Every number in a result bundle traces to a Calculation
record and, via Evidence, to a source dataset. The LLM never runs here — it can only *select* a template and bounded parameters."""
from __future__ import annotations
import time, uuid
from datetime import datetime, timezone
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator
from shapely.geometry import mapping, shape, Point, box
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union
from .. import config
from ..spatial import engine as E
from ..models import utcnow
from . import datasets as D
from .datasets import Feat, FeatureSet


# ------------------------------------------------------------------ result schema
class Metric(BaseModel):
    key: str; label: str; value: float | int | str | None; unit: str = ""; note: str = ""; calc: str | None = None; evidence: list[str] = []
    bounds: tuple[float, float] | None = None       # [lower, upper] where a range is the honest answer

class Layer(BaseModel):
    id: str; title: str; geojson: dict; geometry_type: str; style: dict[str, Any]; state: str; source_id: str; count: int
    attribution: str = ""; observed_range: str = ""; note: str = ""; legend: list[dict[str, str]] = []; default_visible: bool = True; opacity: float = 0.85
    stale: bool = False

class Table(BaseModel):
    id: str; title: str; columns: list[dict[str, str]]; rows: list[dict[str, Any]]; note: str = ""; row_geometry_layer: str | None = None

class Chart(BaseModel):
    id: str; title: str; type: Literal["bar", "line", "scatter", "hbar"]; x_label: str = ""; y_label: str = ""; categories: list[str] = []; series: list[dict[str, Any]]; note: str = ""
    bands: list[dict[str, Any]] = []

class Evidence(BaseModel):
    id: str; claim: str; kind: Literal["observation", "calculation", "dataset", "absence"]; source_id: str; record_ids: list[str] = []; observed_at: str | None = None
    retrieved_at: str | None = None; calc: str | None = None; url: str | None = None; state: str = ""

class Calculation(BaseModel):
    id: str; name: str; method: str; parameters: dict[str, Any] = {}; inputs: dict[str, Any] = {}; outputs: dict[str, Any] = {}

class SourceRef(BaseModel):
    source_id: str; name: str; url: str = ""; license: str = ""; attribution: str = ""; state: str; retrieved_at: str | None = None; as_of: str = ""; records: int = 0; pack: str | None = None; notes: list[str] = []

class ResultBundle(BaseModel):
    execution_id: str; template_key: str | None; title: str; question: str; mode: str; data_state: str
    viewport: dict[str, Any]; time_range: dict[str, Any] = {}; layers: list[Layer] = []; metrics: list[Metric] = []; tables: list[Table] = []; charts: list[Chart] = []
    evidence: list[Evidence] = []; calculations: list[Calculation] = []; sources: list[SourceRef] = []; warnings: list[str] = []; limitations: list[str] = []
    methodology: list[str] = []; tool_calls: list[dict[str, Any]] = []; params: dict[str, Any] = {}; narrative: dict[str, Any] | None = None
    degraded: dict[str, Any] | None = None; media: dict[str, Any] = {}; started_at: str = ""; finished_at: str = ""; duration_ms: int = 0
    trace: dict[str, Any] = {}                    # AI Execution Trace (recorded events; see geofusion/trace.py)
    investigate: list[dict[str, Any]] = []        # entry points: entities the user may open in an Investigation


# ------------------------------------------------------------------ context
class Budget(BaseModel):
    max_rows: int = config.MAX_ROWS
    max_steps: int = 24
    max_seconds: float = 40.0


class ExecContext:
    def __init__(self, params: dict[str, Any], mode: str = "offline"):
        self.id = "ex_" + uuid.uuid4().hex[:12]
        self.params = params; self.mode = mode; self.vars: dict[str, Any] = {}
        self.layers: list[Layer] = []; self.metrics: list[Metric] = []; self.tables: list[Table] = []; self.charts: list[Chart] = []
        self.evidence: list[Evidence] = []; self.calcs: list[Calculation] = []; self.warnings: list[str] = []; self.limitations: list[str] = []
        self.methodology: list[str] = []; self.tool_calls: list[dict[str, Any]] = []; self.sources: dict[str, SourceRef] = {}
        self.budget = Budget(); self.t0 = time.monotonic(); self.investigate: list[dict[str, Any]] = []
        self.overrides: dict[str, FeatureSet] = {}      # live-fetched replacements for pack datasets
        self.degraded: dict[str, Any] | None = None; self.media: dict[str, Any] = {}

    # --- provenance helpers
    def ev(self, claim: str, source_id: str, *, kind="observation", records: list[str] | None = None, observed_at=None, retrieved_at=None, calc=None, url=None, state="") -> str:
        eid = f"E{len(self.evidence) + 1}"
        self.evidence.append(Evidence(id=eid, claim=claim, kind=kind, source_id=source_id, record_ids=(records or [])[:25], observed_at=_iso(observed_at), retrieved_at=_iso(retrieved_at), calc=calc, url=url, state=state))
        return eid

    def calc(self, name: str, method: str, parameters=None, inputs=None, outputs=None) -> str:
        cid = f"C{len(self.calcs) + 1}"
        self.calcs.append(Calculation(id=cid, name=name, method=method, parameters=_clean(parameters or {}), inputs=_clean(inputs or {}), outputs=_clean(outputs or {})))
        return cid

    def metric(self, key, label, value, unit="", note="", calc=None, evidence=None, bounds=None):
        self.metrics.append(Metric(key=key, label=label, value=value, unit=unit, note=note, calc=calc, evidence=evidence or [], bounds=bounds))

    def register_source(self, fs: FeatureSet):
        sid = fs.source_id
        if sid in self.sources:
            s = self.sources[sid]; s.records += len(fs)
            for n in fs.notes:
                if n not in s.notes: s.notes.append(n)
            return
        self.sources[sid] = SourceRef(source_id=sid, name=sid, url=fs.source_url, license=fs.license, attribution=fs.attribution, state=fs.state, retrieved_at=_iso(fs.retrieved_at), as_of=fs.as_of, records=len(fs), pack=fs.pack, notes=list(fs.notes))

    def check_budget(self):
        if time.monotonic() - self.t0 > self.budget.max_seconds:
            raise BudgetExceeded("compute budget exceeded")
        if len(self.tool_calls) >= self.budget.max_steps:
            raise BudgetExceeded("too many steps")

    def add_layer(self, layer_id, title, fs: FeatureSet, style: dict, *, legend=None, visible=True, opacity=0.85, note="", limit=6000, drop=()):
        feats = fs.to_fc(limit=limit, drop=drop)
        gt = "mixed"
        types = {f["geometry"]["type"] for f in feats["features"]}
        if types <= {"Point", "MultiPoint"}: gt = "point"
        elif types <= {"LineString", "MultiLineString"}: gt = "line"
        elif types <= {"Polygon", "MultiPolygon"}: gt = "polygon"
        obs = [f.observed_at for f in fs.feats if f.observed_at]
        rng = f"{min(obs).isoformat()} → {max(obs).isoformat()}" if obs else ""
        if len(fs) > limit: note = (note + f" Showing first {limit} of {len(fs)}.").strip()
        self.layers.append(Layer(id=layer_id, title=title, geojson=feats, geometry_type=gt, style=style, state=fs.state, source_id=fs.source_id, count=len(feats["features"]), attribution=fs.attribution,
                                 observed_range=rng, note=note, legend=legend or [], default_visible=visible, opacity=opacity))


class BudgetExceeded(Exception): ...
class PlanError(Exception): ...


def _iso(v):
    return v.isoformat() if isinstance(v, datetime) else (v if isinstance(v, str) else None)

def _clean(o):
    if isinstance(o, dict): return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)): return [_clean(v) for v in o]
    if isinstance(o, datetime): return o.isoformat()
    if isinstance(o, (int, float, str, bool)) or o is None: return o
    return str(o)


# ------------------------------------------------------------------ tool argument models (closed schemas)
Name = str

class _Args(BaseModel):
    model_config = {"extra": "forbid"}

class Filter(_Args):
    field: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,40}$")
    op: Literal["eq", "ne", "gte", "lte", "gt", "lt", "in", "contains", "notnull"]
    value: Any = None

class LoadDataset(_Args):
    dataset: str
    as_: Name = Field(alias="as", pattern=r"^[a-z][a-z0-9_]{0,30}$")
    bbox: Optional[tuple[float, float, float, float]] = None
    where: list[Filter] = Field(default_factory=list, max_length=6)
    @field_validator("dataset")
    @classmethod
    def _ds(cls, v):
        if v not in D.DATASETS: raise ValueError(f"unknown dataset {v}")
        return v

class FilterTool(_Args):
    input: Name; as_: Name = Field(alias="as"); where: list[Filter] = Field(min_length=1, max_length=6)

class ValidAt(_Args):
    input: Name; as_: Name = Field(alias="as"); ref: Literal["snapshot", "now"] = "snapshot"

class Intersect(_Args):
    left: Name; right: Name; as_: Name = Field(alias="as"); annotate: list[str] = Field(default_factory=list, max_length=8)

class Buffer(_Args):
    input: Name; as_: Name = Field(alias="as"); km: float = Field(gt=0, le=500); union: bool = True

class WithinDistance(_Args):
    left: Name; right: Name; km: float = Field(gt=0, le=500); as_: Name = Field(alias="as")

class Nearest(_Args):
    origin: Name; targets: Name; k: int = Field(default=3, ge=1, le=10); as_: Name = Field(alias="as")

class Population(_Args):
    region: Name; tracts: Name; method: Literal["area_weighted", "whole_unit"] = "area_weighted"; as_: Name = Field(alias="as")

class Summarize(_Args):
    input: Name; stat: Literal["count", "sum", "mean", "min", "max"]; field: Optional[str] = None; group_by: Optional[str] = None; as_: Name = Field(alias="as")

class ActivateLayer(_Args):
    input: Name; id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,30}$"); title: str = Field(max_length=80); style: dict[str, Any] = Field(default_factory=dict); visible: bool = True

class SourceLookup(_Args):
    dataset: str

class EntityLookup(_Args):
    dataset: str; id: str = Field(max_length=120); as_: Name = Field(alias="as")
    @field_validator("dataset")
    @classmethod
    def _ds(cls, v):
        if v not in D.DATASETS: raise ValueError(f"unknown dataset {v}")
        return v

class GraphNeighbors(_Args):
    case_id: str = Field(pattern=r"^case_[a-f0-9]{6,16}$"); entity_id: str = Field(pattern=r"^ent_[a-f0-9]{6,20}$"); as_: Name = Field(alias="as")

class ReportGeneration(_Args):
    title: Optional[str] = Field(default=None, max_length=120)

class IntersectValid(_Args):
    """Point-in-polygon where each point is tested only against alerts whose validity window contains THAT POINT'S observation time."""
    left: Name; right: Name; as_: Name = Field(alias="as"); annotate: list[str] = Field(default_factory=list, max_length=8)

TOOLS: dict[str, type[_Args]] = {"load_dataset": LoadDataset, "filter": FilterTool, "valid_at": ValidAt, "intersect": Intersect, "buffer": Buffer, "within_distance": WithinDistance,
                                 "nearest": Nearest, "population": Population, "summarize": Summarize, "activate_layer": ActivateLayer, "source_lookup": SourceLookup,
                                 "entity_lookup": EntityLookup, "graph_neighbors": GraphNeighbors, "report_generation": ReportGeneration, "intersect_valid": IntersectValid}

def _get(ctx: ExecContext, name: str) -> FeatureSet:
    v = ctx.vars.get(name)
    if not isinstance(v, FeatureSet): raise PlanError(f"variable '{name}' is not a feature set (defined earlier?)")
    return v

def _ok_filter(f: Feat, flt: Filter) -> bool:
    v = f.props.get(flt.field)
    if flt.op == "notnull": return v is not None
    if v is None: return False
    try:
        if flt.op == "eq": return v == flt.value
        if flt.op == "ne": return v != flt.value
        if flt.op == "gte": return float(v) >= float(flt.value)
        if flt.op == "lte": return float(v) <= float(flt.value)
        if flt.op == "gt": return float(v) > float(flt.value)
        if flt.op == "lt": return float(v) < float(flt.value)
        if flt.op == "in": return v in (flt.value or [])
        if flt.op == "contains": return str(flt.value).lower() in str(v).lower()
    except (TypeError, ValueError):
        return False
    return False

def _derive(fs: FeatureSet, name: str, feats: list[Feat], note: str = "") -> FeatureSet:
    return FeatureSet(name, feats, fs.source_id, fs.state, fs.retrieved_at, fs.as_of, fs.license, fs.attribution, fs.source_url, list(fs.notes) + ([note] if note else []), fs.pack, fs.complete)


# ------------------------------------------------------------------ tool implementations
def t_load_dataset(ctx, a: LoadDataset):
    ov = ctx.overrides.get(a.dataset)             # an EMPTY override (e.g. a successful query with zero alerts) is still the override
    fs = ov if ov is not None else D.load(a.dataset)
    if a.bbox:
        b = box(*a.bbox)
        if E.area_km2(b) > config.MAX_QUERY_AREA_KM2: raise PlanError("bbox exceeds maximum extent")
        fs = _derive(fs, a.as_, [f for f in fs.feats if f.geom is not None and f.geom.intersects(b)])
    if a.where:
        fs = _derive(fs, a.as_, [f for f in fs.feats if all(_ok_filter(f, w) for w in a.where)])
    if len(fs) > ctx.budget.max_rows: raise PlanError(f"row limit {ctx.budget.max_rows} exceeded")
    fs.name = a.as_; ctx.vars[a.as_] = fs; ctx.register_source(ov if ov is not None else (D.load(a.dataset) if (a.bbox or a.where) else fs))
    return f"{a.dataset}: {len(fs)} features ({fs.state})"

def t_filter(ctx, a: FilterTool):
    fs = _get(ctx, a.input); out = _derive(fs, a.as_, [f for f in fs.feats if all(_ok_filter(f, w) for w in a.where)])
    ctx.vars[a.as_] = out; return f"{len(fs)} → {len(out)}"

def _window(f: Feat):
    p = f.props
    from ..adapters.base import parse_ts
    start = parse_ts(p.get("onset") or p.get("effective")); end = parse_ts(p.get("ends") or p.get("expires"))
    return start, end

def t_valid_at(ctx, a: ValidAt):
    fs = _get(ctx, a.input)
    ref = (fs.retrieved_at or utcnow()) if a.ref == "snapshot" else utcnow()
    keep, drop = [], []
    for f in fs.feats:
        s, e = _window(f)
        (drop if (e is not None and e < ref) or (s is not None and s > ref) else keep).append(f)
    out = _derive(fs, a.as_, keep, f"validity evaluated at {ref.isoformat()} ({'snapshot retrieval time' if a.ref=='snapshot' else 'now'})")
    ctx.vars[a.as_] = out; ctx.vars[a.as_ + "_excluded"] = len(drop); ctx.vars[a.as_ + "_ref"] = ref
    return f"{len(fs)} → {len(keep)} valid at {ref.isoformat()} ({len(drop)} expired/not yet effective)"

def t_intersect(ctx, a: Intersect):
    L, R = _get(ctx, a.left), _get(ctx, a.right)
    lg = [f for f in L.feats if f.geom is not None]; rg = [f for f in R.feats if f.geom is not None]
    hits = E.intersect([f.geom for f in lg], [f.geom for f in rg])
    out, seen = [], {}
    for h in hits:
        l, r = lg[h.left], rg[h.right]
        if l.id not in seen:
            nf = Feat(l.id, l.geom, dict(l.props), l.observed_at, l.source_id, l.state, l.record_url); nf.props["_matched"] = []; seen[l.id] = nf; out.append(nf)
        m = {"id": r.id, **{k: r.props.get(k) for k in a.annotate}}
        seen[l.id].props["_matched"].append(m)
    res = _derive(L, a.as_, out); ctx.vars[a.as_] = res; return f"{len(L)} × {len(R)} → {len(out)} left features intersect"

def t_buffer(ctx, a: Buffer):
    fs = _get(ctx, a.input)
    if not fs.feats: ctx.vars[a.as_] = _derive(fs, a.as_, []); return "empty input"
    if a.union:
        # Buffer in one UTM zone for the whole set only if the extent is < ~6°; otherwise per-feature (flagged)
        geoms = [E.buffer_km(f.geom, a.km) for f in fs.feats if f.geom is not None]
        u = unary_union(geoms)
        out = [Feat(f"{a.as_}_union", u, {"buffer_km": a.km, "inputs": len(geoms), "area_km2": round(E.area_km2(u), 2)}, None, fs.source_id, fs.state)]
        ctx.vars[a.as_] = _derive(fs, a.as_, out, f"{a.km} km buffer, UTM-projected per feature, unioned"); return f"{len(geoms)} buffers → union {out[0].props['area_km2']} km²"
    out = [Feat(f.id, E.buffer_km(f.geom, a.km), dict(f.props, buffer_km=a.km), f.observed_at, f.source_id, f.state) for f in fs.feats if f.geom is not None]
    ctx.vars[a.as_] = _derive(fs, a.as_, out); return f"{len(out)} buffers"

def t_within_distance(ctx, a: WithinDistance):
    L, R = _get(ctx, a.left), _get(ctx, a.right)
    lg = [f for f in L.feats if f.geom is not None]; rg = [f for f in R.feats if f.geom is not None]
    hits = E.within_distance([f.geom for f in rg], [f.geom for f in lg], a.km)    # R targets near L
    best: dict[str, float] = {}
    for h in hits:
        r = rg[h.left]; d = h.detail["distance_km"]; best[r.id] = min(best.get(r.id, 1e9), d)
    out = [Feat(r.id, r.geom, dict(r.props, nearest_distance_km=best[r.id]), r.observed_at, r.source_id, r.state, r.record_url) for r in rg if r.id in best]
    ctx.vars[a.as_] = _derive(R, a.as_, out); return f"{len(out)} of {len(rg)} '{a.right}' within {a.km} km of '{a.left}'"

def t_nearest(ctx, a: Nearest):
    O, T = _get(ctx, a.origin), _get(ctx, a.targets)
    tg = [f for f in T.feats if f.geom is not None]; rows = []
    # strongest origins first (fire radiative power or magnitude, when present), capped at 50
    origins = sorted([f for f in O.feats if f.geom is not None], key=lambda f: -(f.props.get("frp_mw") or f.props.get("mag") or 0))[:50]
    for o in origins:
        p = o.props; ll = o.lonlat()
        label = (p.get("name") or p.get("title") or (f"{p['frp_mw']:.0f} MW detection ({ll[1]:.2f}, {ll[0]:.2f})" if p.get("frp_mw") is not None else o.id))
        for j, d in E.nearest(o.geom, [t.geom for t in tg], a.k):
            rows.append({"origin": o.id, "origin_label": label, "target": tg[j].id, "target_name": tg[j].props.get("facility_name") or tg[j].props.get("name") or tg[j].id, "distance_km": d})
    ctx.vars[a.as_] = rows; return f"{len(rows)} nearest pairs"

def t_population(ctx, a: Population):
    R, T = _get(ctx, a.region), _get(ctx, a.tracts)
    if not R.feats: ctx.vars[a.as_] = None; return "empty region"
    region = unary_union([f.geom for f in R.feats if f.geom is not None])
    units = [(f.geom, f.props.get("pop_2020") or 0, f.props) for f in T.feats if f.geom is not None]
    pe = E.population_in(region, units, a.method); ctx.vars[a.as_] = pe
    return f"{a.method}: est {pe.estimate:,} (bounds {pe.lower:,}–{pe.upper:,}) across {pe.units_intersected} tracts"

def t_summarize(ctx, a: Summarize):
    fs = _get(ctx, a.input); groups: dict[Any, list[float]] = {}
    for f in fs.feats:
        k = f.props.get(a.group_by) if a.group_by else "all"
        v = 1 if a.stat == "count" else f.props.get(a.field)
        if v is None: continue
        groups.setdefault(k, []).append(float(v))
    agg = {"count": lambda x: len(x), "sum": sum, "mean": lambda x: sum(x) / len(x), "min": min, "max": max}[a.stat]
    ctx.vars[a.as_] = {str(k): agg(v) for k, v in groups.items()}; return f"{len(groups)} groups"

def t_activate_layer(ctx, a: ActivateLayer):
    fs = _get(ctx, a.input); ctx.add_layer(a.id, a.title, fs, a.style, visible=a.visible); return f"layer {a.id} ({len(fs)})"

def t_source_lookup(ctx, a: SourceLookup):
    fs = D.load(a.dataset); ctx.register_source(fs); return f"{a.dataset}: {fs.source_id}, {fs.state}, as of {fs.as_of}"

def t_entity_lookup(ctx, a: EntityLookup):
    ov = ctx.overrides.get(a.dataset); fs = ov if ov is not None else D.load(a.dataset); hit = [f for f in fs.feats if f.id == a.id]
    if not hit: raise PlanError(f"no entity '{a.id}' in dataset {a.dataset}")
    out = _derive(fs, a.as_, hit); ctx.vars[a.as_] = out; ctx.register_source(fs)
    ctx.ev(f"Entity {a.id} looked up in {a.dataset}", fs.source_id, kind="observation", records=[a.id], observed_at=hit[0].observed_at, retrieved_at=fs.retrieved_at, state=fs.state, url=hit[0].record_url)
    return f"{a.dataset}: found {a.id}"

def t_graph_neighbors(ctx, a: GraphNeighbors):
    from .. import db
    from ..db import jl
    if not db.one("SELECT 1 FROM entities WHERE id=? AND case_id=?", (a.entity_id, a.case_id)): raise PlanError("entity not found in that case")
    rows = db.rows("""SELECT r.id rel_id, r.relation, r.basis, r.method, r.result, e.id entity_id, e.type, e.label, e.source_id FROM relationships r
                      JOIN entities e ON e.id = CASE WHEN r.from_id=? THEN r.to_id ELSE r.from_id END WHERE r.case_id=? AND (r.from_id=? OR r.to_id=?) LIMIT 100""", (a.entity_id, a.case_id, a.entity_id, a.entity_id))
    for r in rows: r["result"] = jl(r["result"], {})
    ctx.vars[a.as_] = rows; return f"{len(rows)} neighbouring relationship(s)"

def t_report_generation(ctx, a: ReportGeneration):
    ctx.vars["__report__"] = a.title or True; return "report will be generated from the final result bundle"

def t_intersect_valid(ctx, a: IntersectValid):
    from ..adapters.base import parse_ts
    L, R = _get(ctx, a.left), _get(ctx, a.right)
    lg = [f for f in L.feats if f.geom is not None and f.observed_at is not None]; rg = [f for f in R.feats if f.geom is not None]
    hits = E.intersect([f.geom for f in lg], [f.geom for f in rg])
    out, seen, spatial_only = [], {}, 0
    for h in hits:
        l, r = lg[h.left], rg[h.right]; s, e = _window(r)
        if (s is not None and l.observed_at < s) or (e is not None and l.observed_at > e): spatial_only += 1; continue       # inside the polygon, but the alert was not in force at that observation time
        if l.id not in seen:
            nf = Feat(l.id, l.geom, dict(l.props), l.observed_at, l.source_id, l.state, l.record_url); nf.props["_matched"] = []; seen[l.id] = nf; out.append(nf)
        seen[l.id].props["_matched"].append({"id": r.id, **{k: r.props.get(k) for k in a.annotate}})
    res = _derive(L, a.as_, out); ctx.vars[a.as_] = res; ctx.vars[a.as_ + "_spatial_only"] = spatial_only
    return f"{len(L)} observations × {len(R)} alerts → {len(out)} observation(s) inside an alert polygon in force at the observation time ({spatial_only} spatial overlaps discarded because the alert was not in force then)"

IMPL = {"entity_lookup": t_entity_lookup, "graph_neighbors": t_graph_neighbors, "report_generation": t_report_generation, "load_dataset": t_load_dataset, "filter": t_filter, "valid_at": t_valid_at, "intersect": t_intersect, "buffer": t_buffer, "within_distance": t_within_distance, "nearest": t_nearest,
        "population": t_population, "summarize": t_summarize, "activate_layer": t_activate_layer, "source_lookup": t_source_lookup}
IMPL["intersect_valid"] = t_intersect_valid


def resolve(args: Any, params: dict[str, Any]):
    """Substitute "$param" strings with typed parameter values (the only dynamic part of a stored plan)."""
    if isinstance(args, str) and args.startswith("$"):
        k = args[1:]
        if k not in params: raise PlanError(f"missing parameter {k}")
        return params[k]
    if isinstance(args, dict): return {k: resolve(v, params) for k, v in args.items()}
    if isinstance(args, list): return [resolve(v, params) for v in args]
    return args


def run_step(ctx: ExecContext, step: dict[str, Any]):
    tool = step.get("tool")
    if tool not in TOOLS: raise PlanError(f"tool not in allowlist: {tool}")
    ctx.check_budget(); t0 = time.monotonic()
    raw = resolve(step.get("args", {}), ctx.params)
    try:
        args = TOOLS[tool].model_validate(raw)
    except ValidationError as e:
        raise PlanError(f"invalid arguments for {tool}: {e.errors()[0]['loc']} {e.errors()[0]['msg']}")
    summary = IMPL[tool](ctx, args)
    ctx.tool_calls.append({"tool": tool, "args": _clean(raw), "summary": summary, "ms": round((time.monotonic() - t0) * 1000, 1)})
