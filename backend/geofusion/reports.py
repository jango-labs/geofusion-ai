"""HTML briefing generation (print-optimised: use the browser's Print → Save as PDF). Maps and charts are rendered server-side as inline SVG
so a report is a single self-contained file that works offline."""
from __future__ import annotations
import hashlib, html, json, math, uuid
from datetime import datetime
from shapely.geometry import shape, box
from . import config, db, packs, __version__
from .models import utcnow

esc = lambda s: html.escape("" if s is None else str(s))
PALETTE = ["#00827c", "#5fd6c7", "#e8b84a", "#f2796f", "#7f9cf5", "#fad1ff"]


def _proj(bbox, W=860):
    w, s, e, n = bbox; k = math.cos(math.radians((s + n) / 2)); dx = (e - w) * k; dy = n - s
    H = max(260, min(620, int(W * dy / dx))) if dx > 0 else 420
    return (lambda lon, lat: ((lon - w) / (e - w) * W, (n - lat) / (n - s) * H)), W, H


def _path(g, P, close):
    def ring(c): return "M" + "L".join(f"{P(x, y)[0]:.1f},{P(x, y)[1]:.1f}" for x, y in c) + ("Z" if close else "")
    t = g["type"]; c = g["coordinates"]
    if t == "Polygon": return "".join(ring(r) for r in c)
    if t == "MultiPolygon": return "".join(ring(r) for p in c for r in p)
    if t == "LineString": return ring(c)
    if t == "MultiLineString": return "".join(ring(r) for r in c)
    return ""


def _color(style, props, default="#cbfffc"):
    cb = style.get("colorBy")
    if cb:
        v = props.get(cb["property"])
        if "map" in cb: return cb["map"].get(v, cb.get("default", default))
        if "stops" in cb and isinstance(v, (int, float)):
            col = cb.get("default", default)
            for st, c in cb["stops"]:
                if v >= st: col = c
            return col
        return cb.get("default", default)
    if style.get("colorFromProperty"): return props.get(style["colorFromProperty"]) or default
    return style.get("color", default)


def map_svg(bundle: dict) -> str:
    bbox = bundle["viewport"].get("bbox")
    if not bbox: return ""
    P, W, H = _proj(bbox); out = [f'<svg viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="Map of results" class="map">', f'<rect width="{W}" height="{H}" fill="#011d1c"/>']
    try:
        land = packs.load_json("basemap", "land.geojson"); b = box(*bbox)
        for f in land["features"]:
            g = shape(f["geometry"])
            if g.intersects(b): out.append(f'<path d="{_path(mapping_clip(g, b), P, True)}" fill="#0a4a46" stroke="#003734" stroke-width=".6"/>')
        co = packs.load_json("basemap", "counties.geojson")
        for f in co["features"]:
            g = shape(f["geometry"])
            if g.intersects(b): out.append(f'<path d="{_path(mapping_clip(g, b), P, True)}" fill="none" stroke="#ffffff" stroke-opacity=".12" stroke-width=".5"/>')
    except Exception:
        pass
    for l in bundle["layers"]:
        if not l.get("default_visible", True) and l["id"] not in ("aircraft_hits",): continue
        st = l["style"]; op = l.get("opacity", .85)
        for f in l["geojson"]["features"][:2500]:
            g = f["geometry"]; p = f["properties"]
            if not g: continue
            col = _color(st, p)
            if g["type"] in ("Polygon", "MultiPolygon"):
                out.append(f'<path d="{_path(g, P, True)}" fill="{col if st.get("type")=="fill" else "none"}" fill-opacity="{st.get("fillOpacity", .25)}" stroke="{col}" stroke-opacity="{min(1, op)}" stroke-width="{st.get("lineWidth", 1)}"/>')
            elif g["type"] in ("LineString", "MultiLineString"):
                out.append(f'<path d="{_path(g, P, False)}" fill="none" stroke="{col}" stroke-width="{st.get("lineWidth", 1.5)}"/>')
            elif g["type"] == "Point":
                x, y = P(*g["coordinates"][:2]); r = st.get("radius", 3.5)
                if st.get("radiusBy"):
                    rb = st["radiusBy"]; v = p.get(rb["property"]) or 0; r = rb["min"] + min(1, v / 100 if rb["property"] == "frp_mw" else v / 8) * (rb["max"] - rb["min"])
                if st.get("highlight") and p.get(st["highlight"]["property"]) == st["highlight"]["value"]: col = st["highlight"]["color"]
                out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{max(1.5, r * .7):.1f}" fill="{col}" fill-opacity=".9" stroke="#011d1c" stroke-width=".5"/>')
    out.append("</svg>")
    return "".join(out)


def mapping_clip(g, b):
    from shapely.geometry import mapping
    return mapping(g.intersection(b)) if not g.within(b) else mapping(g)


def chart_svg(c: dict) -> str:
    W, H, m = 560, 220, 36; ser = c["series"]
    if not ser: return ""
    if c["type"] in ("bar", "hbar"):
        cats = c["categories"]; vals = [v or 0 for v in ser[0]["data"]]; mx = max(vals + [1]); n = len(cats)
        if c["type"] == "bar":
            bw = (W - 2 * m) / max(n, 1); body = "".join(f'<rect x="{m + i * bw + 4:.1f}" y="{H - m - (v / mx) * (H - 2 * m):.1f}" width="{bw - 8:.1f}" height="{(v / mx) * (H - 2 * m):.1f}" fill="#00827c"/><text x="{m + i * bw + bw / 2:.1f}" y="{H - 14}" font-size="9" text-anchor="middle" fill="#444">{esc(str(cats[i])[:14])}</text><text x="{m + i * bw + bw / 2:.1f}" y="{H - m - (v / mx) * (H - 2 * m) - 3:.1f}" font-size="9" text-anchor="middle" fill="#222">{v:,.0f}</text>' for i, v in enumerate(vals))
        else:
            H = max(120, 22 * n + 30); bh = (H - 20) / max(n, 1); body = "".join(f'<text x="4" y="{10 + i * bh + bh / 2 + 3:.1f}" font-size="10" fill="#333">{esc(str(cats[i])[:26])}</text><rect x="170" y="{10 + i * bh + 2:.1f}" width="{(v / mx) * (W - 240):.1f}" height="{bh - 6:.1f}" fill="#00827c"/><text x="{174 + (v / mx) * (W - 240):.1f}" y="{10 + i * bh + bh / 2 + 3:.1f}" font-size="10" fill="#222">{v:,.1f}</text>' for i, v in enumerate(vals))
        return f'<svg viewBox="0 0 {W} {H}" class="chart" role="img" aria-label="{esc(c["title"])}">{body}</svg>'
    if c["type"] == "line":
        cats = c["categories"]; n = len(cats); allv = [v for s in ser for v in s["data"] if v is not None]; mx = max(allv + [1])
        paths = ""
        for si, s in enumerate(ser):
            pts = [(m + i / max(n - 1, 1) * (W - 2 * m), H - m - ((v or 0) / mx) * (H - 2 * m)) for i, v in enumerate(s["data"]) if v is not None]
            paths += f'<polyline fill="none" stroke="{PALETTE[si % 6]}" stroke-width="1.6" points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in pts)}"/>'
        for b in c.get("bands", []):
            try:
                i0, i1 = cats.index(b["from"]), cats.index(b["to"]) if b["to"] in cats else n - 1
                paths = f'<rect x="{m + i0 / max(n - 1, 1) * (W - 2 * m):.1f}" y="{m / 2}" width="{max(2, (i1 - i0) / max(n - 1, 1) * (W - 2 * m)):.1f}" height="{H - 1.5 * m}" fill="#e8b84a" fill-opacity=".18"/>' + paths
            except ValueError: pass
        leg = "".join(f'<text x="{m + 70 * si}" y="12" font-size="10" fill="{PALETTE[si % 6]}">● {esc(s["name"])}</text>' for si, s in enumerate(ser))
        return f'<svg viewBox="0 0 {W} {H}" class="chart" role="img" aria-label="{esc(c["title"])}">{leg}{paths}<text x="{m}" y="{H - 8}" font-size="9" fill="#444">{esc(cats[0] if cats else "")}</text><text x="{W - m}" y="{H - 8}" font-size="9" text-anchor="end" fill="#444">{esc(cats[-1] if cats else "")}</text></svg>'
    if c["type"] == "scatter":
        pts = ser[0]["data"]; 
        if not pts: return ""
        xs = [p[0] for p in pts]; ys = [p[1] for p in pts]; X = max(xs + [1]); Y = max(ys + [1])
        dots = "".join(f'<circle cx="{m + x / X * (W - 2 * m):.1f}" cy="{H - m - y / Y * (H - 2 * m):.1f}" r="2.2" fill="#00827c" fill-opacity=".7"/>' for x, y in pts[:1500])
        return f'<svg viewBox="0 0 {W} {H}" class="chart" role="img" aria-label="{esc(c["title"])}">{dots}<text x="{m}" y="{H - 8}" font-size="9" fill="#444">0 → {X:.0f} h</text></svg>'
    return ""


def render(bundle: dict, narrative: dict | None, *, title: str | None = None, case: dict | None = None, execution_id: str | None = None) -> str:
    now = utcnow().isoformat(timespec="seconds")
    def row_html(t):
        cols = t["columns"]; head = "".join(f"<th>{esc(c['label'])}</th>" for c in cols)
        body = "".join("<tr>" + "".join(f"<td>{esc(r.get(c['key']))}</td>" for c in cols) + "</tr>" for r in t["rows"][:40])
        return f'<h3>{esc(t["title"])}</h3><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>' + (f'<p class="note">{esc(t["note"])}</p>' if t.get("note") else "")
    m_html = "".join(f'<div class="metric"><div class="v">{esc(f"{m["value"]:,}" if isinstance(m["value"], (int, float)) else m["value"])}<small> {esc(m["unit"])}</small></div><div class="l">{esc(m["label"])}</div>' + (f'<div class="r">range {m["bounds"][0]:,.0f}–{m["bounds"][1]:,.0f}</div>' if m.get("bounds") else "") + (f'<div class="n">{esc(m["note"])}</div>' if m.get("note") else "") + (f'<div class="c">{" ".join(esc(e) for e in m.get("evidence", []))} {esc(m.get("calc") or "")}</div>' if m.get("evidence") or m.get("calc") else "") + "</div>" for m in bundle["metrics"])
    src = "".join(f'<tr><td>{esc(s["name"] if s["name"] != s["source_id"] else s["source_id"])}</td><td><span class="chip {esc(s["state"])}">{esc(s["state"])}</span></td><td>{esc(s.get("retrieved_at") or "—")}</td><td>{esc(s.get("as_of") or "—")}</td><td>{s["records"]:,}</td><td>{esc(s.get("license"))}</td><td>{esc(s.get("attribution"))}</td></tr>' for s in bundle["sources"])
    ev = "".join(f'<tr><td>{esc(e["id"])}</td><td>{esc(e["claim"])}</td><td>{esc(e["kind"])}</td><td>{esc(e["source_id"])}</td><td>{esc(e.get("observed_at") or "")}</td><td>{esc(e.get("calc") or "")}</td></tr>' for e in bundle["evidence"])
    calc = "".join(f'<tr><td>{esc(c["id"])}</td><td><b>{esc(c["name"])}</b><br>{esc(c["method"])}</td><td><code>{esc(json.dumps(c["parameters"]))}</code></td><td><code>{esc(json.dumps(c["outputs"])[:300])}</code></td></tr>' for c in bundle["calculations"])
    nar = (f'<div class="ai"><div class="tag">AI-generated · {esc(narrative.get("model"))} · numbers & citations validated against the evidence</div><p>{esc(narrative["text"])}</p></div>' if narrative and narrative.get("text")
           else f'<div class="ai off"><div class="tag">AI narrative</div><p>{esc((narrative or {}).get("reason") or "No AI narrative was generated for this execution. The deterministic results above stand on their own.")}</p></div>')
    deg = f'<div class="banner warn"><b>Unavailable component:</b> {esc(bundle["degraded"]["message"])}</div>' if bundle.get("degraded") else ""
    case_html = ""
    if case:
        case_html = f'<h2>Investigation: {esc(case["title"])}</h2><p>{esc(case["summary"])}</p>' + "<h3>Entities</h3><ul>" + "".join(f'<li><b>{esc(e["label"])}</b> <small>({esc(e["type"])}, {esc(e["state"])}, {esc(e["source_id"])})</small></li>' for e in case["entities"]) + "</ul><h3>Relationships (with derivation)</h3><table><tr><th>From</th><th>Relation</th><th>To</th><th>Basis</th><th>Method / result</th></tr>" + "".join(
            f'<tr><td>{esc(next((e["label"] for e in case["entities"] if e["id"] == r["from_id"]), r["from_id"]))}</td><td>{esc(r["relation"])}</td><td>{esc(next((e["label"] for e in case["entities"] if e["id"] == r["to_id"]), r["to_id"]))}</td><td>{esc(r["basis"])}</td><td>{esc(r["method"])}<br><code>{esc(json.dumps(r["result"]))}</code></td></tr>' for r in case["relationships"]) + "</table>" + (f"<h3>Analyst notes</h3><p>{esc(case['notes'])}</p>" if case.get("notes") else "") + ("<h3>AI hypotheses (unverified)</h3><ul>" + "".join(f'<li>{esc(h["text"])} <small>[{esc(h["status"])}]</small></li>' for h in case["hypotheses"]) + "</ul>" if case["hypotheses"] else "")
    digest = hashlib.sha256(json.dumps({k: bundle[k] for k in ("execution_id", "params", "tool_calls", "metrics")}, sort_keys=True, default=str).encode()).hexdigest()[:16]
    t = esc(title or bundle["title"])
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{t} — GeoFusion AI briefing</title><meta name="viewport" content="width=device-width,initial-scale=1">
<style>@page{{size:Letter;margin:14mm}}:root{{--ink:#12201f;--mut:#51615f;--line:#d5dedd;--acc:#00827c}}*{{box-sizing:border-box}}body{{font:13px/1.45 Inter,system-ui,-apple-system,Segoe UI,sans-serif;color:var(--ink);max-width:900px;margin:24px auto;padding:0 18px;background:#fff}}
h1{{font-size:26px;letter-spacing:-.03em;margin:.2em 0}}h2{{font-size:17px;margin:1.6em 0 .4em;border-bottom:1px solid var(--line);padding-bottom:4px}}h3{{font-size:13px;margin:1em 0 .3em}}.sub{{color:var(--mut)}}
.chip{{display:inline-block;border:1px solid var(--line);border-radius:6px;padding:0 6px;font-size:11px;text-transform:uppercase;letter-spacing:.06em}}.chip.live{{border-color:#00827c;color:#00595a}}.chip.cached{{border-color:#b98b10;color:#7a5a05}}.chip.historical{{border-color:#4d6a68}}
.metrics{{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:8px}}.metric{{border:1px solid var(--line);border-radius:10px;padding:8px 10px;break-inside:avoid}}.metric .v{{font-size:22px;letter-spacing:-.03em;font-weight:500}}.metric small{{font-size:11px;color:var(--mut)}}.metric .l{{font-size:11px;text-transform:uppercase;letter-spacing:.08em;color:var(--mut)}}.metric .n,.metric .r,.metric .c{{font-size:11px;color:var(--mut)}}
table{{border-collapse:collapse;width:100%;font-size:11.5px;margin:.4em 0}}th,td{{border-bottom:1px solid var(--line);padding:3px 6px;text-align:left;vertical-align:top}}th{{font-size:10px;text-transform:uppercase;letter-spacing:.08em;color:var(--mut)}}code{{font-size:10.5px;word-break:break-all}}
.map,.chart{{width:100%;height:auto;border:1px solid var(--line);border-radius:10px;margin:.4em 0}}.note,.foot{{color:var(--mut);font-size:11px}}.banner{{border-radius:10px;padding:8px 12px;margin:10px 0;border:1px solid #e0b84a;background:#fff8e6}}
.ai{{border-left:3px solid var(--acc);padding:4px 12px;background:#f2fbfa}}.ai.off{{border-color:#aaa;background:#f6f6f6}}.ai .tag{{font-size:10px;text-transform:uppercase;letter-spacing:.1em;color:var(--mut)}}ul.lim li{{margin:.2em 0}}
@media print{{body{{margin:0}}.noprint{{display:none}}h2{{break-after:avoid}}}}</style></head><body>
<div class="noprint" style="text-align:right"><button onclick="window.print()">Print / Save as PDF</button></div>
<div class="sub">GeoFusion AI · briefing · generated {now}</div><h1>{t}</h1>
<p class="sub">Region: {esc(json.dumps(bundle["viewport"].get("bbox")))} · Mode: <span class="chip {esc(bundle["data_state"])}">{esc(bundle["data_state"])}</span> · Execution <code>{esc(execution_id or bundle["execution_id"])}</code></p>
<p><b>Question.</b> {esc(bundle["question"])}</p>{deg}
<h2>Result summary</h2><div class="metrics">{m_html}</div>
<h2>Map</h2>{map_svg(bundle)}<p class="note">Layers: {esc(", ".join(l["title"] + " [" + l["state"] + "]" for l in bundle["layers"] if l.get("default_visible", True)))}. Basemap: Natural Earth + US Census boundaries (public domain).</p>
{"".join('<h2>Charts</h2>' if i == 0 else '' for i in range(1 if bundle["charts"] else 0))}{"".join(f'<h3>{esc(c["title"])}</h3>{chart_svg(c)}' + (f'<p class="note">{esc(c.get("note"))}</p>' if c.get("note") else "") for c in bundle["charts"])}
<h2>Tables</h2>{"".join(row_html(t) for t in bundle["tables"])}
<h2>AI interpretation</h2>{nar}
<h2>Methods</h2><ol>{"".join(f"<li>{esc(x)}</li>" for x in bundle["methodology"])}</ol><table><thead><tr><th>ID</th><th>Calculation</th><th>Parameters</th><th>Outputs</th></tr></thead><tbody>{calc}</tbody></table>
<h2>Evidence</h2><table><thead><tr><th>ID</th><th>Claim</th><th>Kind</th><th>Source</th><th>Observed</th><th>Calc</th></tr></thead><tbody>{ev}</tbody></table>
<h2>Source inventory</h2><table><thead><tr><th>Source</th><th>State</th><th>Retrieved</th><th>As of</th><th>Records</th><th>Licence</th><th>Attribution</th></tr></thead><tbody>{src}</tbody></table>
<h2>Caveats and limitations</h2><ul class="lim">{"".join(f"<li>{esc(x)}</li>" for x in bundle["limitations"] + bundle["warnings"])}</ul>
{case_html}
<h2>Reproducibility</h2><p class="foot">GeoFusion AI {__version__} · execution {esc(bundle["execution_id"])} · template {esc(bundle.get("template_key"))} · params <code>{esc(json.dumps(bundle["params"]))}</code> · started {esc(bundle["started_at"])} · {bundle["duration_ms"]} ms · result digest {digest}. Tool plan: {esc(" → ".join(c["tool"] for c in bundle["tool_calls"]))}. Re-running the same template with these parameters on the same data pack reproduces these numbers.</p>
</body></html>"""


def save_report(execution_id: str | None, bundle: dict, narrative: dict | None, case: dict | None = None, title: str | None = None) -> dict:
    rid = "rep_" + uuid.uuid4().hex[:10]; config.EXPORTS.mkdir(parents=True, exist_ok=True); path = config.EXPORTS / f"{rid}.html"
    path.write_text(render(bundle, narrative, title=title, case=case, execution_id=execution_id)); config.prune_dir(config.EXPORTS, config.EXPORTS_QUOTA_BYTES)
    with db.tx() as c: c.execute("INSERT INTO reports(id,title,execution_id,case_id,path,created_at) VALUES(?,?,?,?,?,?)", (rid, title or bundle["title"], execution_id, case["id"] if case else None, path.name, utcnow().isoformat()))
    return {"id": rid, "title": title or bundle["title"], "url": f"/api/reports/{rid}.html", "bytes": path.stat().st_size}
