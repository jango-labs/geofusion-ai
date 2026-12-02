"""Investigation cases: entities, derived relationships (with explicit derivation), evidence links, notes, hypotheses (AI proposals stay separate
from verified edges), timeline and export. Relationships are only created by deterministic rules or by the analyst; never by a model."""
from __future__ import annotations
import hashlib, json, uuid
from datetime import datetime, timezone
from typing import Any
from shapely.geometry import shape, mapping
from shapely.validation import make_valid
from . import db
from .db import jd, jl
from .models import utcnow
from .spatial import engine as E
from .adapters.base import parse_ts

LAYER_TYPE = {"aircraft": "aircraft", "aircraft_hits": "aircraft", "vessels": "vessel", "alerts": "weather_alert", "warnings": "marine_warning", "hospitals": "hospital", "airports": "airport", "aftershocks": "earthquake",
              "mainshock": "earthquake", "fire": "thermal_detection", "tracts": "tract", "vtd": "voting_district", "cd118": "congressional_district", "counties": "county", "sfha": "flood_zone", "buoys": "buoy", "buffer": "region"}
POINT_RADIUS_KM = {"hospital": 25, "airport": 25, "earthquake": 50, "thermal_detection": 10, "aircraft": 25, "vessel": 25, "buoy": 25}
MAX_EDGES = 60
BIG_BACKGROUND = {"tracts", "vtd", "counties", "cd118"}      # regions: used for "located-in", not as distance candidates


def _eid(case_id: str, etype: str, source: str, ext: str) -> str:
    return "ent_" + hashlib.sha1(f"{case_id}|{etype}|{source}|{ext}".encode()).hexdigest()[:14]


def label_of(p: dict, etype: str, fid: str) -> str:
    for k in ("callsign", "name", "facility_name", "event", "title", "place", "station", "ident", "hex", "mmsi", "NAMELSAD", "NAME", "geoid"):
        v = p.get(k)
        if v: return str(v)[:80]
    return f"{etype} {fid[:24]}"


def _window(p: dict):
    s = parse_ts(p.get("onset") or p.get("effective") or p.get("issued")); e = parse_ts(p.get("ends") or p.get("expires"))
    if s or e: return (s or e, e or s)
    t = parse_ts(p.get("_observed_at") or p.get("t") or p.get("time"))
    return (t, t) if t else None


def create_case(title: str, summary: str = "", tags: list[str] | None = None, map_state: dict | None = None, execution_id: str | None = None) -> dict:
    cid = "case_" + uuid.uuid4().hex[:10]; now = utcnow().isoformat()
    with db.tx() as c:
        c.execute("INSERT INTO cases(id,title,summary,tags,notes,bookmarks,map_state,timeline_range,linked_executions,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                  (cid, title[:200], summary[:2000], jd(tags or []), "", "[]", jd(map_state or {}), "{}", jd([execution_id] if execution_id else []), now, now))
    return get_case(cid)


def upsert_entity(case_id: str, etype: str, source: str, ext: str, geometry, props: dict, observed_at, state: str, url: str | None, label: str | None = None) -> dict:
    eid = _eid(case_id, etype, source, ext)
    with db.tx() as c:
        c.execute("""INSERT INTO entities(id,case_id,type,label,source_id,external_id,geometry,props,observed_at,state,record_url) VALUES(?,?,?,?,?,?,?,?,?,?,?)
                     ON CONFLICT(id) DO UPDATE SET props=excluded.props, label=excluded.label""",
                  (eid, case_id, etype, label or label_of(props, etype, ext), source, ext, jd(geometry) if geometry else None, jd({k: v for k, v in props.items() if not k.startswith("_matched")}), observed_at, state, url))
    return db.one("SELECT * FROM entities WHERE id=?", (eid,))


def add_evidence(case_id: str, entity_id: str, source_id: str, url, excerpt, observed_at, retrieved_at, execution_id) -> str:
    evid = "ev_" + hashlib.sha1(f"{case_id}|{entity_id}|{source_id}|{execution_id}".encode()).hexdigest()[:14]
    with db.tx() as c:
        c.execute("INSERT OR IGNORE INTO evidence_links(id,case_id,entity_id,source_id,record_url,excerpt,observed_at,retrieved_at,execution_id) VALUES(?,?,?,?,?,?,?,?,?)",
                  (evid, case_id, entity_id, source_id, url, excerpt[:400], observed_at, retrieved_at, execution_id))
    return evid


def add_relationship(case_id: str, a: str, b: str, relation: str, basis: str, method: str, params: dict, result: dict, evidence_ids: list[str], status: str = "verified") -> dict | None:
    if a == b: return None
    for eid in evidence_ids:                                     # no orphaned evidence
        if not db.one("SELECT 1 FROM evidence_links WHERE id=? AND case_id=?", (eid, case_id)): raise ValueError(f"unknown evidence {eid}")
    rid = "rel_" + hashlib.sha1(f"{case_id}|{a}|{b}|{relation}".encode()).hexdigest()[:14]
    with db.tx() as c:
        cur = c.execute("INSERT OR IGNORE INTO relationships(id,case_id,from_id,to_id,relation,basis,method,params,result,evidence_ids,status,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                        (rid, case_id, a, b, relation, basis, method, jd(params), jd(result), jd(evidence_ids), status, utcnow().isoformat()))
        if cur.rowcount == 0: return None                           # duplicate edge prevented
    return db.one("SELECT * FROM relationships WHERE id=?", (rid,))


def _find_feature(bundle: dict, layer_id: str, fid: str):
    for l in bundle["layers"]:
        if l["id"] == layer_id:
            for f in l["geojson"]["features"]:
                if str(f["properties"].get("_id")) == str(fid): return l, f
    return None, None


def investigate(execution: dict, layer_id: str, feature_id: str) -> dict:
    """Open a case on one feature of an execution, then run deterministic discovery against that execution's own layers."""
    bundle = execution["result"]; layer, feat = _find_feature(bundle, layer_id, feature_id)
    if feat is None: raise LookupError("feature not found in that execution")
    etype = LAYER_TYPE.get(layer_id, layer_id)
    case = create_case(f"Investigation: {label_of(feat['properties'], etype, feature_id)}", f"Opened from “{bundle['title']}” ({bundle['data_state']}). Relationships below are computed from this execution's layers.",
                       [bundle.get("template_key") or "custom", etype], {"bbox": bundle["viewport"].get("bbox"), "layers": [l["id"] for l in bundle["layers"] if l["default_visible"]]}, execution["id"])
    seed = _entity_from_feature(case["id"], layer, feat, bundle, execution)
    discover(case["id"], seed["id"], bundle, execution)
    return get_case(case["id"])


def _entity_from_feature(case_id, layer, feat, bundle, execution) -> dict:
    p = feat["properties"]; etype = LAYER_TYPE.get(layer["id"], layer["id"]); ext = str(p.get("_id"))
    ent = upsert_entity(case_id, etype, p.get("_source") or layer["source_id"], ext, feat["geometry"], {k: v for k, v in p.items() if not k.startswith("_") or k in ("_observed_at",)}, p.get("_observed_at"), p.get("_state") or layer["state"], p.get("_url"))
    src = next((s for s in bundle["sources"] if s["source_id"] == (p.get("_source") or layer["source_id"])), {})
    add_evidence(case_id, ent["id"], ent["source_id"], ent["record_url"], f"{etype} '{ent['label']}' in layer '{layer['title']}' of execution {execution['id']}", p.get("_observed_at"), src.get("retrieved_at"), execution["id"])
    return ent


def discover(case_id: str, seed_id: str, bundle: dict, execution: dict, max_edges: int = MAX_EDGES) -> int:
    seed = db.one("SELECT * FROM entities WHERE id=?", (seed_id,)); sg = make_valid(shape(jl(seed["geometry"]))) if seed["geometry"] else None
    sp = jl(seed["props"], {}); sw = _window(sp | {"_observed_at": seed["observed_at"]}); made = 0
    for l in bundle["layers"]:
        if made >= max_edges: break
        lt = LAYER_TYPE.get(l["id"], l["id"])
        cand = []
        for f in l["geojson"]["features"]:
            if str(f["properties"].get("_id")) == seed["external_id"] and lt == seed["type"]: continue
            if not f.get("geometry"): continue
            cand.append(f)
        if not cand or sg is None: continue
        hits: list[tuple[Any, dict, str]] = []
        for f in cand[:6000]:
            g = make_valid(shape(f["geometry"]))
            if not g.bounds: continue
            if sg.geom_type == "Point" and g.geom_type in ("Polygon", "MultiPolygon"):
                if g.intersects(sg): hits.append((f, {"within": True}, "intersects"))
            elif sg.geom_type in ("Polygon", "MultiPolygon") and g.geom_type == "Point":
                if sg.intersects(g): hits.append((f, {"within": True}, "intersects"))
            elif sg.geom_type == "Point" and g.geom_type == "Point" and l["id"] not in BIG_BACKGROUND and lt in POINT_RADIUS_KM:
                d = E.distance_km(sg, g)
                if d <= POINT_RADIUS_KM.get(seed["type"], 10): hits.append((f, {"distance_km": round(d, 3)}, "within_distance"))
            elif sg.geom_type in ("Polygon", "MultiPolygon") and g.geom_type in ("Polygon", "MultiPolygon") and l["id"] not in BIG_BACKGROUND:
                if sg.intersects(g) and seed["external_id"] != str(f["properties"].get("_id")): hits.append((f, {"overlap": True}, "intersects"))
        if sg.geom_type == "Point": hits.sort(key=lambda h: h[1].get("distance_km", 0))
        for f, res, rel in hits[:12]:
            if made >= max_edges: break
            ent = _entity_from_feature(case_id, l, f, bundle, execution)
            ev_seed = db.one("SELECT id FROM evidence_links WHERE case_id=? AND entity_id=?", (case_id, seed_id)); ev_o = db.one("SELECT id FROM evidence_links WHERE case_id=? AND entity_id=?", (case_id, ent["id"]))
            a, b = (seed_id, ent["id"])
            meth = {"intersects": "Exact geometric intersection (Shapely) of the two geometries as stored in the execution layers", "within_distance": f"Geodesic distance ≤ {POINT_RADIUS_KM.get(seed['type'], 10)} km (WGS84 ellipsoid)"}[rel]
            if add_relationship(case_id, a, b, rel, "derived", meth, {"radius_km": POINT_RADIUS_KM.get(seed["type"], 10)} if rel == "within_distance" else {}, res, [x["id"] for x in (ev_seed, ev_o) if x]): made += 1
            ow = _window(jl(ent["props"], {}) | {"_observed_at": ent["observed_at"]})
            if sw and ow and sw[0] and ow[0] and sw[0] <= (ow[1] or ow[0]) and ow[0] <= (sw[1] or sw[0]) and (sw[1] != sw[0] or ow[1] != ow[0]):
                if add_relationship(case_id, a, b, "time_overlap", "derived", "Closed-interval overlap of observation/validity windows", {}, {"seed_window": [sw[0].isoformat(), sw[1].isoformat()], "other_window": [ow[0].isoformat(), ow[1].isoformat()]}, [x["id"] for x in (ev_seed, ev_o) if x]): made += 1
    return made


def get_case(case_id: str) -> dict | None:
    c = db.one("SELECT * FROM cases WHERE id=?", (case_id,))
    if not c: return None
    ents = db.rows("SELECT * FROM entities WHERE case_id=? ORDER BY rowid", (case_id,)); rels = db.rows("SELECT * FROM relationships WHERE case_id=? ORDER BY rowid", (case_id,))
    evs = db.rows("SELECT * FROM evidence_links WHERE case_id=?", (case_id,)); hyps = db.rows("SELECT * FROM hypotheses WHERE case_id=? ORDER BY rowid", (case_id,))
    for k in ("tags", "bookmarks", "map_state", "timeline_range", "linked_executions"): c[k] = jl(c[k], [] if k in ("tags", "bookmarks", "linked_executions") else {})
    for e in ents: e["geometry"] = jl(e["geometry"]); e["props"] = jl(e["props"], {})
    for r in rels: r["params"] = jl(r["params"], {}); r["result"] = jl(r["result"], {}); r["evidence_ids"] = jl(r["evidence_ids"], [])
    c["entities"] = ents; c["relationships"] = rels; c["evidence"] = evs; c["hypotheses"] = hyps; c["timeline"] = timeline(ents); c["reports"] = db.rows("SELECT id,title,created_at FROM reports WHERE case_id=?", (case_id,))
    return c


def timeline(ents: list[dict]) -> list[dict]:
    out = []
    for e in ents:
        w = _window((e["props"] if isinstance(e["props"], dict) else jl(e["props"], {})) | {"_observed_at": e["observed_at"]})
        if w and w[0]: out.append({"entity_id": e["id"], "label": e["label"], "type": e["type"], "start": w[0].isoformat(), "end": w[1].isoformat() if w[1] else None, "state": e["state"], "source_id": e["source_id"]})
    return sorted(out, key=lambda x: x["start"])


def list_cases(q: str | None = None) -> list[dict]:
    rows = db.rows("SELECT id,title,summary,tags,created_at,updated_at FROM cases ORDER BY updated_at DESC")
    for r in rows:
        r["tags"] = jl(r["tags"], []); r["entity_count"] = db.one("SELECT COUNT(*) n FROM entities WHERE case_id=?", (r["id"],))["n"]; r["edge_count"] = db.one("SELECT COUNT(*) n FROM relationships WHERE case_id=?", (r["id"],))["n"]
    if q: rows = [r for r in rows if q.lower() in (r["title"] + r["summary"] + " ".join(r["tags"])).lower()]
    return rows


def update_case(case_id: str, **kw) -> dict:
    allowed = {"title": str, "summary": str, "notes": str, "tags": list, "bookmarks": list, "map_state": dict, "timeline_range": dict}
    sets, args = [], []
    for k, v in kw.items():
        if k in allowed and isinstance(v, allowed[k]):
            sets.append(f"{k}=?"); args.append(jd(v) if allowed[k] in (list, dict) else v[:20000])
    if sets:
        with db.tx() as c: c.execute(f"UPDATE cases SET {','.join(sets)}, updated_at=? WHERE id=?", (*args, utcnow().isoformat(), case_id))
    return get_case(case_id)


def delete_case(case_id: str) -> bool:
    with db.tx() as c: return c.execute("DELETE FROM cases WHERE id=?", (case_id,)).rowcount > 0


def remove_entity(case_id: str, entity_id: str) -> bool:
    with db.tx() as c: return c.execute("DELETE FROM entities WHERE id=? AND case_id=?", (entity_id, case_id)).rowcount > 0


def remove_relationship(case_id: str, rid: str) -> bool:
    with db.tx() as c: return c.execute("DELETE FROM relationships WHERE id=? AND case_id=?", (rid, case_id)).rowcount > 0


def add_analyst_edge(case_id: str, a: str, b: str, relation: str, note: str) -> dict | None:
    if not (db.one("SELECT 1 FROM entities WHERE id=? AND case_id=?", (a, case_id)) and db.one("SELECT 1 FROM entities WHERE id=? AND case_id=?", (b, case_id))): raise LookupError("entity not in case")
    ev = db.rows("SELECT id FROM evidence_links WHERE case_id=? AND entity_id IN (?,?)", (case_id, a, b))
    return add_relationship(case_id, a, b, (relation or "related-to")[:40], "analyst", "Asserted by the analyst (not computed)", {}, {"note": note[:500]}, [e["id"] for e in ev], status="analyst-asserted")


def add_hypothesis(case_id: str, text: str, model: str | None) -> dict:
    hid = "hyp_" + uuid.uuid4().hex[:10]
    with db.tx() as c: c.execute("INSERT INTO hypotheses(id,case_id,text,model,status,created_at) VALUES(?,?,?,?,?,?)", (hid, case_id, text[:1500], model, "proposed", utcnow().isoformat()))
    return db.one("SELECT * FROM hypotheses WHERE id=?", (hid,))


def set_hypothesis(case_id: str, hid: str, status: str) -> dict:
    if status not in ("proposed", "dismissed", "analyst-noted"): raise ValueError("status")
    with db.tx() as c: c.execute("UPDATE hypotheses SET status=? WHERE id=? AND case_id=?", (status, hid, case_id))
    return db.one("SELECT * FROM hypotheses WHERE id=?", (hid,))


def export_all() -> dict:
    return {"exported_at": utcnow().isoformat(), "app": "geofusion-ai", "queries": [q for q in db.rows("SELECT * FROM query_templates WHERE is_system=0")],
            "cases": [get_case(c["id"]) for c in db.rows("SELECT id FROM cases")]}


def restore(doc: dict) -> dict:
    n_q = n_c = 0
    with db.tx() as c:
        for q in doc.get("queries", []):
            c.execute("INSERT OR REPLACE INTO query_templates(id,title,description,category,prompt,geography,time_window,sources,layer_settings,plan,is_system,featured_key,capabilities,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,0,NULL,?,?,?)",
                      (q["id"], q["title"], q.get("description", ""), q.get("category", "custom"), q["prompt"], q.get("geography", "{}"), q.get("time_window", "{}"), q.get("sources", "[]"), q.get("layer_settings", "{}"), q.get("plan", "{}"), q.get("capabilities", "[]"), q["created_at"], q["updated_at"])); n_q += 1
        for cs in doc.get("cases", []):
            if not cs: continue
            c.execute("INSERT OR REPLACE INTO cases(id,title,summary,tags,notes,bookmarks,map_state,timeline_range,linked_executions,created_at,updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                      (cs["id"], cs["title"], cs["summary"], jd(cs["tags"]), cs["notes"], jd(cs["bookmarks"]), jd(cs["map_state"]), jd(cs["timeline_range"]), jd(cs["linked_executions"]), cs["created_at"], cs["updated_at"]))
            for e in cs["entities"]:
                c.execute("INSERT OR REPLACE INTO entities(id,case_id,type,label,source_id,external_id,geometry,props,observed_at,state,record_url) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                          (e["id"], cs["id"], e["type"], e["label"], e["source_id"], e["external_id"], jd(e["geometry"]) if e["geometry"] else None, jd(e["props"]), e["observed_at"], e["state"], e["record_url"]))
            for v in cs["evidence"]:
                c.execute("INSERT OR REPLACE INTO evidence_links(id,case_id,entity_id,source_id,record_url,excerpt,observed_at,retrieved_at,execution_id) VALUES(?,?,?,?,?,?,?,?,?)", tuple(v[k] for k in ("id", "case_id", "entity_id", "source_id", "record_url", "excerpt", "observed_at", "retrieved_at", "execution_id")))
            for r in cs["relationships"]:
                c.execute("INSERT OR REPLACE INTO relationships(id,case_id,from_id,to_id,relation,basis,method,params,result,evidence_ids,status,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                          (r["id"], cs["id"], r["from_id"], r["to_id"], r["relation"], r["basis"], r["method"], jd(r["params"]), jd(r["result"]), jd(r["evidence_ids"]), r["status"], r["created_at"]))
            for h in cs["hypotheses"]:
                c.execute("INSERT OR REPLACE INTO hypotheses(id,case_id,text,model,status,created_at) VALUES(?,?,?,?,?,?)", (h["id"], cs["id"], h["text"], h["model"], h["status"], h["created_at"]))
            n_c += 1
    return {"queries": n_q, "cases": n_c}
