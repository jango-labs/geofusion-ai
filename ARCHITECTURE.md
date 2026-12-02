# ARCHITECTURE.md

## Decision
One application, two local processes, no containers, no cloud:

```
 Browser (Next.js UI, :8851)  ──/api proxy──▶  FastAPI (:8850, 127.0.0.1 only)
                                                 ├─ adapters/   source adapters (typed, fixture-testable)
                                                 ├─ spatial/    deterministic geometry/time/population engine (Shapely, PyProj, DuckDB)
                                                 ├─ planner/    NL → constrained intent → validated tool calls (Ollama optional)
                                                 ├─ cv/         YOLOX ONNX detector + OpenCV annotate
                                                 ├─ cases/      SQLite: queries, executions, cases, entities, relationships
                                                 ├─ reports/    HTML (+ browser-printable PDF) briefings
                                                 └─ data/       packs (GeoParquet/GeoJSON fixtures) + runtime cache (quota-bounded)
 Ollama (existing, :11434, shared, never reconfigured)
```

* **Ports**: API 8850, UI 8851 — verified free 2026-10-19. Fail fast if taken; never fall back. Bound to `127.0.0.1`.
* **Why Python for the core**: the spec's deterministic analysis (CRS-correct buffers, intersections, area-weighting) belongs in Shapely/PyProj/GeoPandas; Next.js is a thin presentation layer.
* **Why not PostGIS**: DuckDB + GeoParquet + in-memory Shapely handle every bounded demo region; PostGIS not proven necessary. (A PostGIS cluster on :5433/:5440 exists on this Mac for other apps and is untouched.)
* **Storage**: SQLite (`data/runtime/geofusion.db`) for queries/cases/settings; GeoParquet/GeoJSON packs in `data/packs/` (committed only if small and redistributable); `data/cache/` quota-bounded and git-ignored.

## Build vs reuse
See `REFERENCE_AUDIT.md`. Nothing is copied from OSIRIS (MIT), AEGIS (unlicensed) or Akashic (AGPL). Borrowed *ideas*: OSIRIS provider-fallback chains and live-test gating; AEGIS/Akashic layer + case-workspace concepts. Original: provenance schema, spatial/temporal fusion engine, planner/executor split, relationship derivation records, fixture packs.

## Trust model (summary; details in SECURITY.md)
External text is data. The planner emits JSON that must validate against closed Pydantic schemas (tool allowlist, extent, row, time and compute caps). No generated SQL/Python/shell, no user-supplied URLs (adapters have fixed hosts), uploads are type/size-checked and re-encoded.

## Design system
UI uses the **Oracle** theme shared by Personal AI Hub (`PersonalAIHub/ui/oracle.css`) and AI PhotoVault (`JangoAI/app/web/src/styles/tokens.css`, `docs/DESIGN_SYSTEM.md`) — see `DESIGN_SYSTEM_ALIGNMENT.md`. Those apps are read-only references.

## Data-state vocabulary (used everywhere in UI and API)
`live` (fetched within refresh window) · `cached` (real observation, retrieved earlier, age shown) · `historical` (real past event/dataset, as-of date shown) · `simulated` (explicitly synthetic) · `forecast` · `ai-inferred` · `unavailable` (with reason). Nothing is ever shown as live unless fetched within its freshness window.

## As built (2026-10-20)

```
backend/geofusion/
  http.py            allow-listed, retried, cached, redirect-checked HTTP (SSRF guard)         tests: test_adapters.py
  models.py db.py    provenance model; SQLite schema (templates, executions, cases, entities, relationships, evidence, hypotheses, reports, retained obs)
  adapters/          base contract + hazards (NWS, USGS, NDBC, NHC, NHC forecast, FIRMS, OpenFEMA), aviation (adsb.lol, OpenSky), maritime (AISStream, MarineCadastre pack), geo_static (TIGERweb, SVI, CMS+Census geocoder, OurAirports, NFHL)
  packs.py           dated, hashed, licence-stamped fixture packs (data/packs/*)
  spatial/engine.py  distance / buffer (UTM) / equal-area / PIP / intersect / within-distance / nearest / population (area-weighted + bounds) / time joins
  workflows/         datasets.py (closed registry) · core.py (14 allow-listed tools, budgets, result schema) · templates.py (8 scenarios, params, live refresh, custom plans) · presenters.py · cv_card.py
  planner.py         NL → approved scenario + bounded params (Ollama JSON-schema or keyword fallback; always re-validated)
  narrative.py       evidence pack → optional local narrative; numbers/citations validated or withheld
  cases.py           investigations: entities, derived relationships with method/params/result, evidence, timeline, hypotheses (separate), backup/restore
  reports.py         self-contained HTML briefings (server-rendered SVG maps/charts, print CSS)
  cv/detector.py     YOLOX-s ONNX + OpenCV annotation, EXIF handling, upload validation
  app.py             FastAPI routes (loopback/Origin guards), live viewport layers, investigate (scenario + live), plans, reports, backups
web/src/             Next.js App Router · components: MapView (MapLibre), MapTools, LiveMap, ResultWorkspace, Replay, Graph, Chart (ECharts) · Oracle CSS tokens
scripts/             start.sh stop.sh status.sh gen_notices.py · backend/scripts/build_packs.py
```

**Request path** (card click): UI → `/api/run/card/{key}` → `derive_params` (validate) → executor runs the stored allow-listed plan over the dataset registry (pack, or live adapter when *Refresh live*) → presenter composes metrics/tables/charts/layers + evidence + calculations + limitations → stored (compressed) as a `query_execution` → UI renders; the narrative is requested separately and may be absent without affecting results.

**API surface** (all under `/api`): `health system sources packs cards run/card/{k} ask executions[/id][/narrative|/report] surprise reset queries[/id][/duplicate|/run] plan/{run,tools} live/{layer} investigate[/live] cases[/id][/items|/relationships|/hypotheses|/report] reports backup restore cv/{detect,caption,samples} exports basemap pack radar/info trail/{src}/{id}`.

**Decisions that deviated from the first sketch**: no deck.gl (MapLibre layers sufficed at ≤6 k features/layer); no background job worker (bounded per-request async + quotas); display geometry is simplified server-side, analysis uses full resolution; report PDF = browser print; MapLibre 6 worker served as static ES modules (`web/public/maplibre`, copied by `scripts/copy-map-worker.mjs`).
