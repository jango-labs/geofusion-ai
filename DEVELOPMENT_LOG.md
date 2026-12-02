# DEVELOPMENT_LOG.md

Chronological log of what was built, verified and decided. Times are UTC, 2026-10-19/20. Each phase ended with tests, a UI/API check and a Git checkpoint on the nested repository in `geofusion-ai/` (the parent `JangoAI` repo was not touched).

## Phase 0 — environment + reference audit
* **Hardware**: Apple M4, 16 GB, 46 GB free (91 % used volume). Node 24.19, uv 0.12, SQLite 3.51; no Docker, no DuckDB CLI (library only). System Python 3.9 → isolated uv Python 3.12 venv.
* **Ports**: other local services were already using several ports. Chose **8850 (API) / 8851 (UI)**, verified free.
* **Ollama** (shared, running): `gemma4:e4b`, `qwen3.5:9b`, `nomic-embed-text` — nothing pulled.
* Cloned OSIRIS, AEGIS, Akashic (shallow, read-only) → `REFERENCE_AUDIT.md`. Licences: **OSIRIS MIT; AEGIS no licence file (package.json says ISC); Akashic AGPL-3.0+ (adapts World Monitor AGPL)** → decision: nothing copied; independent implementation. Excluded Akashic's `puppeteer-extra-plugin-stealth` bot-evasion and OSIRIS recon/scanner features.
* **Feed probe** (curl) of ~20 providers: working — NWS, USGS, adsb.lol, OpenSky (anon), NDBC, FIRMS keyless CSV, OpenFEMA, CMS, TIGERweb, CDC SVI (via `svi.cdc.gov`, not the guessed atsdr URL), NHC, nowCOAST/NCEP WMS, Census Geocoder, FEMA NFHL (intermittent). Blocked — Census Data API (`missing_key`), airplanes.live (403/registration), AISStream (key), Harvard Dataverse MEDSL (guestbook), FCC/EIA (keys).
* **Design source located**: Hub `PersonalAIHub/ui/oracle.css` + PhotoVault `app/web/src/styles/tokens.css`.
* Commit: *Phase 0*.

## Phase 1 — foundation
Provenance model (`DataState`, `Observation`, `FetchResult`), SQLite schema (templates / executions / cases / entities / relationships / evidence / hypotheses / retained observations), safe HTTP client (host allow-list, retries+jitter, per-host spacing, size cap, quota-bounded cache), typed adapter contract, deterministic spatial engine (10 unit tests; one *expected value was wrong* — Norfolk→Richmond is 127.6 km great-circle, verified by hand haversine, test corrected not the code).

## Phases 2–4 — adapters and data packs
Adapters for NWS (with zone-geometry resolution), USGS, NDBC, NHC, FIRMS, OpenFEMA, ADS-B (adsb.lol/OpenSky), AIS (AISStream + MarineCadastre pack), TIGERweb, SVI, CMS + Census geocoder, OurAirports, NFHL. `scripts/build_packs.py` built 8 packs (≈49 MB) with per-file provenance. Decisions/issues:
* Wildfire region chosen automatically (highest FRP in western US with ≥150 k residents) after noticing the first pick (Chicago/Memphis) was agricultural burning.
* Hospitals have no coordinates in CMS → Census batch geocoding (82–94 % match, recorded).
* NFHL: first pull silently hit a 8,000-feature cap → adapter now fails loudly on truncation; pulled only SFHA + 0.2 % zones with retries (9,173 polygons).
* Election results: Dataverse guestbook ⇒ **not automated**; import path + explicit *unavailable* state instead. County-results alternatives (news-scraped GitHub compilation) rejected on provenance grounds.
* Ultralytics YOLO rejected (AGPL) → YOLOX (Apache-2.0). Detector failure cases documented rather than hidden.

## Phases 5–6 — analysis engine, planner, narrative, CV
Closed-schema tool executor (14 tools incl. entity_lookup/graph_neighbors/report_generation), 8 presenters with evidence + calculation records, planner (Ollama JSON-schema + keyword fallback), narrative validator (numbers/citations/URL/HTML), prompt-injection tests. Independent verification tests recompute five analyses with different code paths.

## Phases 7–9 — product
Next.js UI in the Oracle theme (Discovery, workspace, Live Map, investigations with a dependency-free force graph, query library, reports, sources, settings, CV). Investigation engine with derived edges stored with method/params/result/evidence ids; AI hypotheses separate; reports as self-contained HTML; replay for the historical AIS day; tours, presets, region search, box/radius selection, aircraft filters.

## Phase 10 — hardening and verification
Defects found and fixed during testing (all recorded because they were real):
1. DB lock deadlock (`threading.Lock` re-entered in `add item`) → `RLock`; a test hung for 5 min before this was found.
2. Stored every execution (incl. GeoJSON) uncompressed → DB reached 160 MB; now zlib-compressed + pruned to 60 unpinned runs (15 MB).
3. Scenario payloads up to 11.6 MB → display geometry simplified (~40 m) → ≤ 3.8 MB.
4. e2e: tour overlay blocked clicks because a Playwright fixture wasn't `auto`; strict-mode locator clash; edge `click()` hitting a node; selection box drawn under the layer panel — all test-side.
5. `start.sh` recorded wrapper PIDs and `stop.sh` verified by command line → rewrote both (cwd-verified PID kill); never pkill by pattern (memory feedback honoured).
6. Dependency audit found 4 advisories (Next/PostCSS, MapLibre, ECharts) → upgraded to Next 16.4, MapLibre 6.15, ECharts 6.1 (needed a static ES-module worker for MapLibre 6) → 0 vulnerabilities; pip-audit clean.
7. Redirects were followed automatically → now manual with per-hop host allow-list (SSRF).
8. Live NWS query pulled all national alerts → now narrowed to the viewport's states + marine regions.
9. "Cached" shown for a fresh but empty result and for fresh catalogue events → state semantics clarified (fresh fetch = live; empty success = live with zero rows).
10. Ollama status flipped to "offline" during model loads → status cached 8 s and sticky for 60 s.
11. Memory: parsed pack JSON cached without bound (API RSS 810 MB) → size-bounded cache (≈ 500 MB).
12. Late additions: second AIS port + density grids, AIS reconnect/backoff + static joins (tested with a local fake server), NHC forecast cone/track, `/api/plan/run`.

## Final state (see `TEST_RESULTS.md`)
90 backend tests + 51 browser tests passing; `npm audit` 0; `pip-audit` clean; typecheck clean. Start 1.7 s, API ≈ 500 MB RSS under load.

## Unresolved / for the user (also in `KNOWN_LIMITATIONS.md`)
1. AISStream key (live AIS), airplanes.live registration, MEDSL guestbook download (election results), optional FCC/EIA/Census keys.
2. Live AIS never exercised against the real provider.
3. nowCOAST not integrated; no server-side PDF; region search limited to US states/counties.
4. The e2e suite writes to the real app DB (cleans saved queries; cases/reports persist until Reset Demo/delete).
