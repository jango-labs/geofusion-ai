"""Query library: reusable definitions (query_templates) kept separate from execution records (query_executions)."""
from __future__ import annotations
import base64, json, uuid, zlib
from datetime import datetime
from . import db, packs
from .db import jd, jl
from .models import utcnow
from .workflows.templates import TEMPLATES, run_template, derive_params, card_status, PlanError
from .workflows.core import ResultBundle


MAX_UNPINNED_EXECUTIONS = 60        # retention: executions not referenced by a case or report are pruned oldest-first


def pack_result(obj) -> str:
    """Result bundles carry GeoJSON; store them zlib-compressed (≈8× smaller) so history stays cheap on disk."""
    return "z:" + base64.b64encode(zlib.compress(json.dumps(obj, default=str, separators=(",", ":")).encode(), 6)).decode()


def unpack_result(s):
    if not s: return None
    if s.startswith("z:"): return json.loads(zlib.decompress(base64.b64decode(s[2:])))
    return jl(s)


def prune_executions(keep: int = MAX_UNPINNED_EXECUTIONS) -> int:
    with db.tx() as c:
        pinned = {r[0] for r in c.execute("SELECT value FROM cases, json_each(cases.linked_executions)").fetchall()} | {r[0] for r in c.execute("SELECT execution_id FROM reports WHERE execution_id IS NOT NULL").fetchall()}
        rows = c.execute("SELECT id FROM query_executions ORDER BY finished_at DESC").fetchall()
        drop = [r[0] for r in rows[keep:] if r[0] not in pinned]
        for i in drop: c.execute("DELETE FROM query_executions WHERE id=?", (i,))
        return len(drop)


def seed_system_queries() -> None:
    now = utcnow().isoformat()
    with db.tx() as c:
        for key, t in TEMPLATES.items():
            c.execute("""INSERT INTO query_templates(id,title,description,category,prompt,geography,time_window,sources,layer_settings,plan,is_system,featured_key,capabilities,created_at,updated_at)
                         VALUES(?,?,?,?,?,?,?,?,?,?,1,?,?,?,?) ON CONFLICT(id) DO UPDATE SET title=excluded.title, description=excluded.description, prompt=excluded.prompt, geography=excluded.geography, sources=excluded.sources,
                         plan=excluded.plan, capabilities=excluded.capabilities, updated_at=excluded.updated_at""",
                      ("sys_" + key, t["title"], t["question"], "featured", t["prompt"], jd({"label": t["geography"]}), jd({}), jd(t["sources"]), jd({}),
                       jd({"base": key, "params": {p["key"]: p["default"] for p in t["params"]}, "steps": [s["tool"] for s in t["plan"]]}), key, jd(t["capabilities"]), now, now))


def _inflate(r: dict) -> dict:
    for k in ("geography", "time_window", "layer_settings", "plan"): r[k] = jl(r[k], {})
    for k in ("sources", "capabilities"): r[k] = jl(r[k], [])
    r["is_system"] = bool(r["is_system"]); return r


def list_queries(q: str | None = None, category: str | None = None) -> list[dict]:
    rows = [_inflate(r) for r in db.rows("SELECT * FROM query_templates ORDER BY is_system DESC, updated_at DESC")]
    if category: rows = [r for r in rows if r["category"] == category]
    if q:
        ql = q.lower(); rows = [r for r in rows if ql in (r["title"] + " " + r["description"] + " " + r["prompt"] + " " + r["category"]).lower()]
    for r in rows:
        ex = db.one("SELECT id,finished_at,status FROM query_executions WHERE template_id=? ORDER BY finished_at DESC LIMIT 1", (r["id"],)); r["last_run"] = ex
    return rows


def get_query(qid: str) -> dict | None:
    r = db.one("SELECT * FROM query_templates WHERE id=?", (qid,)); return _inflate(r) if r else None


def _validate_def(d: dict) -> dict:
    title = (d.get("title") or "").strip()[:140]
    if not title: raise ValueError("title is required")
    plan = d.get("plan") or {}; base = plan.get("base") or d.get("featured_key")
    if base not in TEMPLATES: raise ValueError("a custom query must be based on an approved scenario (base)")
    derive_params(TEMPLATES[base], plan.get("params") or {})         # raises PlanError on invalid values
    return {"title": title, "description": (d.get("description") or "")[:1000], "category": (d.get("category") or "custom")[:40], "prompt": (d.get("prompt") or TEMPLATES[base]["prompt"])[:500],
            "geography": d.get("geography") or {"label": TEMPLATES[base]["geography"]}, "time_window": d.get("time_window") or {}, "sources": TEMPLATES[base]["sources"], "layer_settings": d.get("layer_settings") or {},
            "plan": {"base": base, "params": plan.get("params") or {}, "steps": [s["tool"] for s in TEMPLATES[base]["plan"]]}, "capabilities": TEMPLATES[base]["capabilities"]}


def create_query(d: dict) -> dict:
    v = _validate_def(d); qid = "q_" + uuid.uuid4().hex[:10]; now = utcnow().isoformat()
    with db.tx() as c:
        c.execute("INSERT INTO query_templates(id,title,description,category,prompt,geography,time_window,sources,layer_settings,plan,is_system,featured_key,capabilities,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,0,NULL,?,?,?)",
                  (qid, v["title"], v["description"], v["category"], v["prompt"], jd(v["geography"]), jd(v["time_window"]), jd(v["sources"]), jd(v["layer_settings"]), jd(v["plan"]), jd(v["capabilities"]), now, now))
    return get_query(qid)


def update_query(qid: str, d: dict) -> dict:
    cur = get_query(qid)
    if not cur: raise LookupError("not found")
    if cur["is_system"]: raise PermissionError("featured system queries are read-only; duplicate to edit")
    v = _validate_def({**cur, **d, "plan": d.get("plan") or cur["plan"]})
    with db.tx() as c:
        c.execute("UPDATE query_templates SET title=?,description=?,category=?,prompt=?,geography=?,time_window=?,layer_settings=?,plan=?,updated_at=? WHERE id=?",
                  (v["title"], v["description"], v["category"], v["prompt"], jd(v["geography"]), jd(v["time_window"]), jd(v["layer_settings"]), jd(v["plan"]), utcnow().isoformat(), qid))
    return get_query(qid)


def delete_query(qid: str) -> bool:
    cur = get_query(qid)
    if not cur: return False
    if cur["is_system"]: raise PermissionError("featured system queries cannot be deleted")
    with db.tx() as c: c.execute("DELETE FROM query_templates WHERE id=?", (qid,))
    return True


def duplicate_query(qid: str) -> dict:
    cur = get_query(qid)
    if not cur: raise LookupError("not found")
    return create_query({"title": cur["title"] + " (copy)", "description": cur["description"], "category": "custom", "prompt": cur["prompt"], "geography": cur["geography"], "time_window": cur["time_window"],
                         "layer_settings": cur["layer_settings"], "plan": cur["plan"]})


def persist_bundle(b: ResultBundle, *, template_id: str | None, prompt: str | None, origin: str, intent: dict | None, started: str) -> None:
    from .trace import build_trace
    b.trace = build_trace(b, origin=origin, prompt=prompt, intent=intent, template_id=template_id)
    status = "degraded" if b.degraded else "ok"
    prov = {"sources": [{"id": s.source_id, "state": s.state, "retrieved_at": s.retrieved_at, "as_of": s.as_of, "records": s.records, "pack": s.pack} for s in b.sources],
            "packs": {p: (packs.manifest(p) or {}).get("built_at") for p in {s.pack for s in b.sources if s.pack}}}
    with db.tx() as c:
        c.execute("INSERT INTO query_executions(id,template_id,prompt,params,status,mode,started_at,finished_at,result,provenance,tool_calls,warnings,narrative,error) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,NULL,NULL)",
                  (b.execution_id, template_id, prompt, jd(b.params), status, b.mode, started, b.finished_at, pack_result(b.model_dump(mode="json")), jd(prov), jd(b.tool_calls), jd(b.warnings)))
    prune_executions(); import gc; gc.collect()


async def execute(base_key: str, params: dict | None, mode: str, *, template_id: str | None, prompt: str | None, origin: str = "featured_card", intent: dict | None = None) -> tuple[str, ResultBundle]:
    """Run + persist an execution. A failure is recorded as such (never silently dropped)."""
    started = utcnow().isoformat()
    try:
        b = await run_template(base_key, params or {}, mode)
        persist_bundle(b, template_id=template_id, prompt=prompt, origin=origin, intent=intent, started=started)
        return b.execution_id, b
    except Exception as e:
        eid = "ex_" + uuid.uuid4().hex[:12]
        with db.tx() as c:
            c.execute("INSERT INTO query_executions(id,template_id,prompt,params,status,mode,started_at,finished_at,result,provenance,tool_calls,warnings,narrative,error) VALUES(?,?,?,?,?,?,?,?,NULL,NULL,NULL,NULL,NULL,?)",
                      (eid, template_id, prompt, jd(params or {}), "error", mode, started, utcnow().isoformat(), f"{type(e).__name__}: {e}"[:400]))
        raise


def get_execution(eid: str) -> dict | None:
    r = db.one("SELECT * FROM query_executions WHERE id=?", (eid,))
    if not r: return None
    for k in ("params", "provenance", "tool_calls", "warnings", "narrative"): r[k] = jl(r[k])
    r["result"] = unpack_result(r["result"])
    return r


def recent_executions(limit: int = 12) -> list[dict]:
    rows = db.rows("SELECT id,template_id,prompt,status,mode,finished_at,params,result FROM query_executions WHERE status!='error' ORDER BY finished_at DESC LIMIT ?", (limit,))
    out = []
    for r in rows:
        res = unpack_result(r["result"]) or {}
        out.append({"id": r["id"], "template_id": r["template_id"], "template_key": res.get("template_key"), "title": res.get("title"), "prompt": r["prompt"], "status": r["status"], "mode": r["mode"], "data_state": res.get("data_state"), "finished_at": r["finished_at"], "params": jl(r["params"], {})})
    return out


def save_narrative(eid: str, narrative: dict) -> None:
    with db.tx() as c: c.execute("UPDATE query_executions SET narrative=? WHERE id=?", (jd(narrative), eid))
