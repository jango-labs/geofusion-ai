# FEATURE_TRACEABILITY.md

Maps every requirement of `GeoFusion_AI_Master_Build.md` (main spec + expanded sections A–P + the 14 acceptance tests) to implementation, test and status. **Complete** = built and exercised by a passing automated test or repeatable procedure; **Partial** = built with a stated gap; **Blocked** = needs your credential/decision; **Deferred** = not built, reason given. Test names refer to `backend/tests/` (pytest, 90 tests) and `web/e2e/` (Playwright, 51 tests) — see `TEST_RESULTS.md`.

## Constraints and Phase 0

| Req | Implementation | Test / evidence | Status |
|---|---|---|---|
| C1 no paid services / cloud AI | local Ollama; allow-listed free hosts; `FREE_SERVICE_SUBSTITUTIONS.md` | grep + SSRF allow-list tests | Complete |
| C2 local, isolated, dedicated dir, audit ports/hardware, localhost bind | `scripts/start.sh`, uv venv, ports 8850/8851, `DEVELOPMENT_LOG.md` audit | `lsof` check; `test_non_loopback_host_refused` | Complete |
| C3 never mislabel data; timestamps/coverage/provenance/uncertainty | `models.DataState`, per-observation `observed_at/retrieved_at`, badges, bounds | `test_cached_cards_are_never_labelled_live`, `test_adsb_stale_position_not_live`, `test_empty_but_successful_fetch_is_live…` | Complete |
| C4 licences, privacy, no voter data / face recognition / individual preference | `DATA_SOURCES.md`, `MODEL_INVENTORY.md`, no such code | review; `test_electoral_results_explicitly_unavailable` | Complete |
| C5 working main, tests, milestone commits | git history (checkpoint commits per phase) | `git log` | Complete |
| Phase 0 `REFERENCE_AUDIT.md` (per-repo licence, matrix, verified vs documented) | `REFERENCE_AUDIT.md`, `COMPONENT_PROVENANCE.md` | cloned + source inspection; upstream apps **not run** (stated) | Complete (scope stated) |
| Architecture + build-vs-reuse (`ARCHITECTURE.md`) | one unified app; nothing copied | — | Complete |

## Main specification

| Section | Implementation | Test | Status |
|---|---|---|---|
| Preferred architecture: Next.js/TS/Tailwind/MapLibre/ECharts/Lucide; FastAPI/Pydantic/HTTPX/GeoPandas/Shapely/PyProj; SQLite+DuckDB+GeoParquet; Ollama; OpenCV/ONNX; bounded jobs; legal basemap | `web/`, `backend/geofusion/`, `data/packs/*.parquet` | whole suite | Complete (deck.gl not used — not justified; no background worker beyond per-request async + quotas) |
| Free-first substitutions | `FREE_SERVICE_SUBSTITUTIONS.md` | — | Complete |
| Unified connector + provenance framework (schema validation, URL, licence, auth, coverage, times, refresh, CRS, geometry, confidence, raw meta, retries, health, logs, cache retention, fixtures, missing coverage shown) | `models.py`, `adapters/*`, `http.py`, `db.source_status` | `tests/test_adapters.py` (23) | Complete (provider *confidence* only where the provider supplies it: FIRMS, YOLO) |
| Aviation | `adapters/aviation.py`, Live Map, Card 1 | adapter tests; e2e live map; `test_aviation_weather_matches_geopandas_sjoin` | Complete (airplanes.live Blocked: registration) |
| Maritime | `adapters/maritime.py` (AISStream with reconnect/backoff + static joins), pack from MarineCadastre (two ports + density), Card 2 | `test_ais_*` (local fake server), replay e2e, independent join check | **Partial/Blocked**: live AIS needs user key (never run against the real service); historical fallback complete |
| Weather/oceans/hazards (NWS, nowCOAST, NDBC, NHC, USGS, FEMA, water, FIRMS) | `adapters/hazards.py`, Live Map | adapter tests, e2e | **Partial (Release 1.1)**: NOAA nowCOAST integrated for 6 *curated* layers (radar, GOES IR/visible, warnings, lightning, SST) as display-only WMS overlays with timestamps, attribution, caching, outage handling (`adapters/nowcoast.py`, `NowcoastPanel.tsx`, `e2e/nowcoast.spec.ts`; not all nowCOAST layers are supported); NOAA water.noaa.gov flood observations not integrated. NHC cone/track + analysed position ✓ (forecast-labelled) |
| Demographics + electoral geography | `adapters/geo_static.py`, packs, Cards 5–6 | verification tests | **Partial/Blocked**: tract/county/CD/VTD geography ✓; blocks/block groups not loaded; election **results** need manual import |
| Infrastructure + optional overlays (CMS, EIA, FCC, DOT, FEMA flood, airports…) | CMS hospitals, OurAirports, NFHL, OpenFEMA | `test_*resilience*`, Card 7 | **Partial**: EIA/FCC/DOT/cables/pipelines/ports/schools not loaded (credentials/validation); marked Unavailable |
| Public imagery + CV (upload, metadata, boxes, confidence, counts, annotated export, captioning, georeferencing only with real metadata, tested on relevant imagery, no face recognition) | `cv/detector.py`, `/api/cv/*`, `/vision`, Card 8 | `test_cv_upload_validation`, e2e vision, `MODEL_INVENTORY.md` results | Complete (comparison/georeferencing beyond EXIF **Deferred**, labelled not built) |
| AI Discovery Dashboard (default home, Ask box, 8 cards, health, recent/saved, Surprise Me, Reset Demo) | `web/src/app/page.tsx` | `discovery.spec.ts`, Surprise/Reset e2e | Complete |
| Cards execute real workflows (extent/time/layers, load labelled data, deterministic analysis, map/table/chart, sourced AI summary, Modify/Investigate/Save/Export) | `workflows/templates.py`, `ResultWorkspace.tsx` | 8 card e2e + 8 API tests + modify/save e2e | Complete |
| Offline fixture per card; degraded-mode messages | `data/packs`, `degraded` blocks | `test_all_eight_cards_work_with_the_network_completely_down`, electoral/infra degraded tests | Complete |
| Custom + saved query library (SQLite; create/edit/duplicate/delete/search/rerun; protect featured; separate executions; validated NL→tool; no free SQL/shell) | `queries.py`, `planner.py`, `/queries` | `test_query_library_crud_and_protection`, `test_executions_persist_separately…`, e2e | Complete |
| Investigation Workspace (any marker/polygon/result → Investigate; entity, map, timeline, graph, deterministic relationships with criteria, documents/CV where appropriate, AI separated, notes/bookmarks/saved/export) | `cases.py`, `/investigations/[id]`, `Graph.tsx` | `test_investigation_*`, e2e graph↔map | Complete (documents/CV outputs not auto-linked into cases: **Partial**) |
| Map and interface (navigation list, MapLibre, toggles, clustering, polygons, choropleths, opacity, legends, search, bbox/radius, time filter, freshness, attribution, viewport loading; right panel; bottom timeline; desktop/tablet; accessible) | `MapView.tsx`, `MapTools.tsx`, `LiveMap.tsx`, `Shell.tsx` | `map tools` e2e, a11y, responsive | Complete (region search = bundled US states/counties only → **Partial**; time filtering only on USGS days + AIS replay → **Partial**) |
| Deterministic geospatial AI (local Ollama; constrained tool schemas; distance/buffer/intersection/PIP/temporal join/aggregation/population in code; methodology + limits; no fabricated numbers; graceful model failure) | `workflows/core.py`, `spatial/engine.py`, `narrative.py` | `test_spatial.py`, `test_verification.py`, narrative tests | Complete |
| Reports + historical replay (HTML/PDF, sections, timeline, retained AIS/ADS-B, simulation labels) | `reports.py`, `Replay.tsx` | report tests/e2e, replay e2e | **Partial**: HTML + browser print-to-PDF (no server PDF); replay only for the historical AIS day; retained ADS-B exposed as trails, no replay UI |
| Security and operations | `SECURITY.md`, scripts, quotas | security tests (see SECURITY.md) | Complete |
| Required documents | repo root | — | Complete (`TEST_RESULTS.md` records measured values) |

## Expanded sections

| § | Requirement | Implementation | Test | Status |
|---|---|---|---|---|
| A | Per-repo audit: manifests, tree, build, runtime, tests, LICENSE, vendored assets, commits; scored matrix; provenance manifest; don't merge AGPL | `REFERENCE_AUDIT.md`, `COMPONENT_PROVENANCE.md` | — | Partial: references **not run** (stated; unsafe/unnecessary) |
| B | Typed adapter contract (id, capabilities, coverage, license, auth_status, health, fetch_bbox, fetch_time_window, normalize, cache_policy); validation; dedupe; outage ≠ absence; backoff+jitter; per-source limits; fixtures; drift detection; registry UI; SSRF-safe | `adapters/base.py`, `http.py`, Sources page | adapter tests, `sources page` e2e | Complete (schema-drift detection = fixtures + loud failure, no separate drift monitor → Partial) |
| C | Aviation contract (provider fallback, bbox, cadence, per-obs timestamps, fields, heading symbols, trails only from retained obs, clustering, stale markers, panels, filters, region counts, verified demo region, weather intersection tests) | adapters, `MapView`, `LiveMap` filters, `MapTools` counts, `/api/trail` | `test_adsb_*`, aviation verification, aircraft-filter e2e | Complete |
| D | Maritime contract (AISStream WS backend-only, key handling, bbox, MMSI normalisation, reconnect/backoff, vessel fields, map/panel/stale/trails/density, Norfolk + a second port, bounded historical download, no completeness claims) | `adapters/maritime.py`, `build_packs.py ports`, Card 2 (Norfolk + Los Angeles/Long Beach, density grid, comparison table) | `test_ais_*`, `test_maritime_two_ports…` | **Partial/Blocked**: live connector = bounded collection windows with exponential-backoff reconnect (not a long-lived daemon) and never run on the real service (no key); destination shown only as *self-reported* (when present); vessel trails come only from the historical day |
| E | Weather/hazard layers (alerts with times, nowCOAST [curated, 1.1], NDBC, NHC, USGS, FIRMS, FEMA, water; toggles, legend, opacity, freshness, stale warnings; forecast ≠ observation; cross-layer queries) | Live Map, Cards 1–4 | e2e | **Partial** (see above); cross-layer queries for aircraft/weather ✓, vessels/marine warnings ✓, earthquakes/hospitals ✓, fire/population ✓ |
| F | Census/electoral fidelity (vintage, unit, MOE, tract/county/CD/VTD, density with land area, buffers in projected CRS, PIP, area-weighting disclosed, ACS≠decennial, election alignment honesty) | `spatial/engine.py`, Cards 5–6 | `test_spatial.py`, verification | Complete (MOE stored in source, not charted; block/block-group unloaded → Partial) |
| G | Infrastructure/exposure workflow (bounded facilities, as-of dates, polygon/event → buffer → intersect → aggregate → map/table/metrics, assumptions, export; high-vulnerability overlay; compare two areas) | Cards 3, 4, 7 | verification, e2e | Complete |
| H | CV workflow (safe upload, metadata, EXIF only if present, inference, threshold, annotated preview, counts, export image+JSON, VLM separate, model by memory/licence, tested on aircraft/ship/vehicle, failure cases documented) | `cv/*`, `/vision` | CV tests + `MODEL_INVENTORY.md` | Complete |
| I | Planner/executor separation; allow-listed tools (source lookup, bbox/time query, layer activation, buffer, intersection, nearest, population aggregate, time-series summary, entity lookup, graph neighbors, report generation); caps; execution records; works without Ollama; injection tests | `planner.py`, `workflows/core.py` (14 tools), `/api/plan/run` | `test_tool_allowlist_enforced`, `test_custom_plan_runner…`, injection tests, `test_ask_works_without_ollama` | **Complete** (the LLM selects an approved scenario + bounded parameters; it does not compose free-form tool plans — those can be authored via `/api/plan/run`) |
| J | Exact dashboard UX; card contents; Modify/Investigate/Save As/Export/Back; failure states; Surprise Me (only working demos); Reset Demo; 30 s tour; keyboard; capability labels; 8 e2e workflows | `page.tsx`, `Tour.tsx` | `discovery.spec.ts`, `workflows.spec.ts` | Complete |
| K | Data models (QueryTemplate, QueryExecution, SourceObservation, InvestigationCase, CaseItem, EvidenceLink, Entity, Relationship); no duplicate edges/orphans; sync map/detail/timeline; backup/export | `db.py` (SCHEMA), `cases.py` | `test_investigation_builds…`, `test_analyst_edges…`, backup/restore test | Complete (`SourceObservation` is stored for retained ADS-B and as pack/evidence records, not as a general table) |
| L | Investigation interactions (Investigate from marker/polygon/card/row; graph↔map; add/remove items; save/reopen/export; edge derivation; AI proposes only; offline case demo with quake+hospital+tract) | `/investigations/[id]` | e2e investigate flow, hypotheses test | Complete (the offline demo case uses an earthquake, hospital, tract and aftershocks; a FEMA-hazard/maritime-weather offline case is available by investigating from Cards 2/7) |
| M | Existing Hub design system, `DESIGN_SYSTEM_ALIGNMENT.md`, navigation list, map features, right panel, timeline only when legitimate, distinct states, attribution | `globals.css`, `Shell.tsx` | `design.spec.ts`, a11y | Complete |
| N | Reports (HTML + printable PDF, all sections, reproducibility), bounded replay, offline fixtures per card, startup without network, outage shown honestly | `reports.py`, packs | report + offline tests | Complete (PDF = browser print) |
| O | Quality gates: unit tests (CRS, distance units, containment, time joins, population, timestamp precedence, AIS/ADS-B normalisation, plan validation); fixtures; browser smoke; failure-mode tests (expired warnings, disconnected AIS, rate-limited ADS-B, missing Ollama, unavailable model, stale cache, invalid uploads); measured performance | `tests/*`, `e2e/*`, `TEST_RESULTS.md` | all | Complete (CRS conversion covered via UTM-zone/area/buffer tests; no separate pyproj round-trip test → covered indirectly) |
| P | One-command start/stop, zero-secret config template, diagnostics page, backups, cleanup, model inventory, provider checklist, licence notices, 10-minute script, traceability, current docs; **explicit permission before Tailscale/other services/paid access** | `scripts/`, `.env.example`, Sources/Settings pages | start/stop exercised | Complete (no Tailscale or system change was made) |

## Acceptance tests (definition of done)

| # | Criterion | Evidence | Status |
|---|---|---|---|
| 1 | Starts/stops reliably on localhost without breaking other apps | `start.sh/stop.sh/status.sh` cycles, `lsof`; other services (Ollama, Postgres, Hub) untouched | **Met** |
| 2 | Dashboard: 8 working cards, capability labels, status, NL box | `discovery.spec.ts` | **Met** |
| 3 | Map: multiple sourced layers, correct temporal/geographic filtering | layer toggles, viewport loading, valid-at filtering, area tool | **Met** (time filtering limited as noted) |
| 4 | Weather + earthquake sources work; ADS-B where permitted; AIS live or honest historical | live e2e (NWS, USGS, adsb.lol verified live); historical AIS | **Met** (live AIS needs key → historical fallback) |
| 5 | Census/electoral analyses with correct resolution and provenance | Cards 5–6, verification | **Met** (results unavailable by design) |
| 6 | ≥3 multi-source deterministic analyses, independently verified | `test_verification.py`: aviation×weather, wildfire×population×SVI×hospitals, quake×shakemap×tracts×hospitals, maritime×warnings×time, locality aggregation | **Met** (5 verified) |
| 7 | Local CV on a sample with visible annotations | Card 8, vision page | **Met** |
| 8 | Ollama invokes approved tools and explains real results; unavailable inference doesn't break output | planner + narrative with real gemma4:e4b; tests with Ollama down | **Met** |
| 9 | Investigation connects source-backed entities/events/map/timeline/graph; saved cases | e2e investigate flow | **Met** |
| 10 | Custom queries + saved-query CRUD/rerun | API + e2e | **Met** |
| 11 | HTML/PDF reports + historical/offline mode | report e2e; offline test | **Met** (PDF via print) |
| 12 | Every card has a smoke test and offline fallback | 8 API + 8 e2e + offline test | **Met** |
| 13 | No paid runtime dependency, no exposed secrets, no licence violation, no system-wide changes | audits; `git grep`; `npm audit` 0, `pip-audit` clean | **Met** |
| 14 | Docs and demo script complete; incomplete items reported truthfully | this repo | **Met** — see Partial/Blocked entries above and `KNOWN_LIMITATIONS.md` |

## Release 1.1 — Demonstration Experience Enhancement
| Requirement | Implementation | Tests | Status |
|---|---|---|---|
| 1 nowCOAST overlays (Aviation + Maritime + Live Map) | `adapters/nowcoast.py` (capabilities parse, 5-min cache, stale ≤1 h, never raises), `/api/nowcoast/layers`, `NowcoastPanel.tsx`, raster overlays in `MapView.tsx` | `test_adapters.py` (3), `e2e/nowcoast.spec.ts` (6: tiles+timestamps, maritime historical-date caveat, outage, tile failure, ordering under analysis layers) | Done for 6 curated layers; no claim of full nowCOAST coverage |
| 2 AI Execution Trace | `trace.py` (built only from recorded events), `AiTrace.tsx`, `planner.py` records model proposal vs final decision | `test_api.py` (5 trace tests), `e2e/trace-dashboard.spec.ts` (2) | Done; no chain-of-thought stored; fixed vs model decisions distinguished |
| 3 Compact dashboard | `page.tsx`, `globals.css` (`.demo-card.compact`) | `e2e/trace-dashboard.spec.ts` (≥6 cards above the fold at 1440×900 and 1280×800) | Done (6 cards both sizes) |
| 4 CV comparative evaluation | `eval/cv_bench.py`, `docs/eval/`, `CV_MODEL_EVALUATION.md` | benchmark run recorded in `docs/eval/cv_benchmark_results.json` | Done; **YOLOX retained** (no candidate both better and legally clean) |
| 5 Regression / validation | see `TEST_RESULTS.md` §0 | full suites | Done |

## Live Aviation & Flight Intelligence (enhancement)
| Requirement | Implementation | Tests | Status |
|---|---|---|---|
| 1 Live tracking, auto-updates, heading icons, smooth animation without fake observations, viewport-adaptive area, LIVE/STALE/OFFLINE/REPLAY | `live_aviation.py` (shared hub), `LiveAviation.tsx` | `test_live_aviation.py` (normalisation of a real adsb.lol response, region snapping, shared poll, interval, status transitions, fallback, back-off); `e2e/live-aviation.spec.ts` (auto-update, heading, status labels, pause/resume/reset) | Done |
| 1 Shared poller / multiple sessions | region-keyed hub, 45 s interest leases | unit (one provider call for 3 sessions) + browser (3 sessions → ≈ 4 calls) | Done |
| 1 Fallback providers / dynamic rate limits | provider chain adsb.lol → adsb.fi → OpenSky; rate-limit headers read; 429 pauses a provider for all regions (persisted); source/attribution labelled | unit (daily-allowance switch, restart persistence, cadence, search fallback) + real-service probes (adsb.fi 179 aircraft, OpenSky 35) + browser (labels) | Done |
| 2 Flight details panel | `FlightPanel.tsx`, `flight_intel.py` | unit (`Not available` instead of invention) + browser | Done; logos/ETA unavailable by design |
| 3 Free enrichment + local caching | `aviation_ref.py` (OurAirports, tar1090-db, standing-data) | fixture-based tests of real rows | Done; licences documented |
| 3 Integrity rules (no heading inference, published ≠ confirmed, observed vs published) | `route_block`, `observed_endpoints` | unit + browser API contract on live aircraft | Done |
| 4 Follow, trail 15/30/60, retention, no reconstruction, signal loss | `ac_obs` store, `trail()`, follow logic | unit (gaps, retention, bounds) + browser (trail ⊆ observations received, plausible spacing, follow centring, drag ends follow, signal-lost banner) | Done |
| 5 Search + filters | `search_local/provider`, filter UI | unit + browser | Done |
| 6 Weather overlays + Analyze Flight | NWS alerts layer, nowCOAST panel, `workflows/flight_analysis.py`, new tool `intersect_valid` | unit (time-matched alerts, degraded NWS, persisted trace) + browser (overlay order, end-to-end analysis) | Done |
| 7 Visible AI capabilities | trace origin `flight_analysis` + "Aircraft observations & layers used" | unit + browser | Done; no model reasoning shown |
| 8 Design-system consistency | existing tokens/components only | existing design/a11y specs + new a11y check | Done |
| 9 Performance / security | measured in `LIVE_AVIATION.md` §5; hex/bbox/client validation; no secrets in browser | unit + browser perf test | Done |

## Map-first redesign and geographic layers
| Requirement | Implementation | Tests | Status |
|---|---|---|---|
| A. Map-first domain pages (65–75 % map, compact toolbar/status bar, collapsible panel, About panel, above the fold at 1440×900 and 1280×800) | `DomainWorkspace.tsx`, `DomainPage.tsx`, `LiveMap.tsx`, CSS `.dw*` | `e2e/domain-maps.spec.ts` (layout on all six pages × 2 sizes; collapse/resize; live layers preserved) | Done (map share 0.64–0.76 asserted; measured ≈ 0.69) |
| B. Population geography | `domain_maps.population`, `StaticDomainMap` | backend `test_domain_maps.py`; browser: 544 tracts drawn, measure switch recolours, legend, tooltip, click, search, no county statistics | Done (tract resolution; block groups unavailable and stated) |
| C. Electoral geography | `domain_maps.electoral`, `add_vtd_vap.py` | 510 VTDs, 11 districts, 133 counties; VAP ≤ population for every VTD; no election/party text on the page | Done; results unavailable by design |
| D. Infrastructure | `domain_maps.infrastructure` (+ MapView clustering) | 82 hospitals / 18 airports / flood / ShakeMap; filters, search, region jumps; energy & broadband listed as unavailable | Done |
| E. Root-cause diagnosis | `MAP_FIRST_UI.md` | geometry-validity checks in `test_domain_maps.py` | Done |
| F. Consistent interaction | MapView tooltips/highlight/clusters; shared panel | browser | Done on the three static domains; live domains keep their existing panels |
| G. Basemap switching keeps layers | MapView | browser (USGS → OSM → Offline, layer ids unchanged, features still rendered) | Done |

