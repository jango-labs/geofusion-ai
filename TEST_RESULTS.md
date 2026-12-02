# TEST_RESULTS.md

Run on: Apple M4 / 16 GB / macOS (Darwin 25.6), 2026-10-20 (UTC), Python 3.12.15, Node 24.19, Next 16.4, MapLibre 6.15. Raw logs: `logs/pytest-final.log`, `logs/e2e-final.log`, `logs/e2e-results.json`.

## 000. Map-first redesign results (2026-10-21)

| Suite | Result |
|---|---|
| Backend | **138 passed** (+7 `test_domain_maps.py`: valid non-empty geometry in WGS-84, unique ids/labels, provenance on every layer, tract/VTD/CD/county/hospital/airport/flood counts, VAP ≤ population for all 510 VTDs, county layer carries no statistics, no election/party data in the electoral payload, unavailable categories stated) |
| TypeScript | 0 errors |
| Playwright (full) | **101 passed** (10.4 min) = 93 earlier + 8 new `domain-maps.spec.ts`: map above the fold and 0.64–0.76 of the workspace on all six domain pages at 1440×900 and 1280×800 (no page scrolling); Population tracts drawn (544), measure switching recolours + legend + hover tooltip + click + search; Electoral VTDs/districts/counties drawn, no results/party wording on the page; Infrastructure hospitals/airports clustered, filters, search, study-area jumps, flood and ShakeMap overlays, energy/broadband shown as unavailable; basemap switching keeps every layer; panel collapse resizes the canvas; live aviation/maritime/weather layers intact; screenshots |
| Existing workflows | all 8 cards via `preflight.sh` ok; Live Aviation specs still pass |
| Audits / data | `npm audit` 0 · `pip-audit` none · every pack file matches its manifest hash (the only data change is the additive `hr_vtd20_vap.json`) |
| Defects found by the browser tests | hidden-by-default layers stayed hidden after being ticked; `filter: undefined` made MapLibre reject the (non-clustered) symbol layer used by the scenario maps — both fixed |

## 00. Live Aviation enhancement results (2026-10-20/21)

| Suite | Result |
|---|---|
| Backend `pytest tests -q` | **131 passed** (109 s): includes `test_live_aviation.py` (32 tests: normalisation of a *real recorded adsb.lol response*, region snapping, shared poll across sessions, interval, LIVE/STALE/OFFLINE, provider chain adsb.lol → adsb.fi → OpenSky, 429 pauses all regions + persists across restarts, search fallback, retention/trail gaps/no reconstruction, replay, enrichment from real OurAirports/tar1090-db/standing-data rows, published-vs-observed routes, `Not available` instead of invention, time-matched Analyze Flight, NWS-degradation, trace persistence) |
| TypeScript | 0 errors |
| Playwright (full) | **93 passed** (10.4 min) = 77 earlier + **16 live-aviation specs using the real providers**: dashboard/nav entry + status labels; automatic updates + heading icons; click-to-details; published routes never "verified" on live aircraft; search by callsign/tail/ICAO24 + filters; follow + drag-ends-follow + trail ⊆ observations received (time-ordered, plausible speeds); signal loss; pause/resume/reset/refresh; STALE/OFFLINE/fallback labels + attribution; weather overlay order; Analyze Flight end-to-end with trace; 3 sessions share one poll; many-aircraft frame cost; tablet layout; a11y names; follow + alert overlay does not flood the API |
| Existing workflows | all 8 cards via `preflight.sh`: ok; all prior specs pass; historical pack manifests byte-identical |
| Audits | `npm audit --omit=dev`: 0 vulnerabilities · `pip-audit`: none |
| Real-service probes | adsb.lol primary (many successful polls), then HTTP 429 (daily allowance 500/day used up by testing) → hub switched to **adsb.fi** (179 aircraft) automatically; **OpenSky** anonymous fallback verified (35 aircraft); OurAirports 72,684 airports, tar1090-db 622,506 aircraft, standing-data CSVs loaded |
| Defects found and fixed during validation | follow mode flooded the NWS-alert overlay endpoint (queued the Analyze request); first-view poll race returned an empty snapshot that wiped aircraft; a sequence number could collide across regions; empty feature-set overrides fell through to pack loading (core tool bug, also affected existing workflows); fallback cadence flickered to STALE; selection test clicked a gliding icon's target instead of its displayed position |
| Not verified | adsb.lol success-response `x-ratelimit-*` header semantics (provider was exhausted when checked); behaviour on Tailscale-remote browsers (clock-skew handling is implemented but untested remotely) |

## 0. Release 1.1 results (2026-10-20, supersedes the counts in §1 where they differ)

| Suite | Result |
|---|---|
| Backend `pytest tests -q` | **99 passed** (102 s; +3 nowCOAST, +5 trace, +1 earlier readiness test). One earlier full run had a single failure in `test_stale_cache_served_and_labelled_when_provider_down` that did not reproduce in any rerun (cause not identified) |
| `npx tsc --noEmit` | 0 errors |
| Playwright (full) | **77 passed** (6.1 min): +6 nowCOAST, +4 trace/dashboard (trace collapsed/fixed workflow/model routing; ≥ 6 cards above the fold at 1440×900 and 1280×800). A first full run had 5 failures: 4 were test selectors broken by my own changes (second `<details>` in the layer box; compact card label; trace repeating the electoral banner text) and were fixed in the tests; 1 (`live map: aircraft filters`) is live-data dependent and passed on rerun and in the final run |
| All eight workflows | `scripts/preflight.sh`: 8/8 ok (0.2–2.4 s) after rebuild + restart |
| `npm audit --omit=dev` / `pip-audit` | 0 vulnerabilities / none after bumping `certifi` 2026.10.18 → 2026.10.19 (new advisory GHSA-6q48-6c7w-9gw2) |
| Historical fixtures | `data/packs/*/manifest.json` sha256 identical before and after the release |
| CV comparison | `CV_MODEL_EVALUATION.md` (YOLOX retained) |
| Visual verification | `docs/screenshots/v1.1/` (dashboard at 1440×900 / 1280×800 / 1280×720, nowCOAST on aviation and maritime, AI trace) |

## 1. Summary

| Suite | Command | Result |
|---|---|---|
| Backend (unit · integration · independent verification · resilience · security) | `cd backend && PYTHONPATH=. .venv/bin/python -m pytest tests -q` | **90 passed, 0 failed** (94–99 s, two consecutive full runs) |
| TypeScript | `cd web && npx tsc --noEmit` | **0 errors** |
| Browser (Playwright, installed headless Chromium, software WebGL) | `cd web && npx playwright test` | **51 passed, 0 failed** (4.8 min) |
| Dependency audit | `npm audit --omit=dev` · `uvx pip-audit` on the exported lock | **0 vulnerabilities** · **no known vulnerabilities** (after upgrading Next/MapLibre/ECharts) |
| Secret scan | `git grep` for key patterns | none |

| Backend file | Tests | Covers |
|---|---|---|
| `test_spatial.py` | 10 | UTM zones, geodesic distance vs hand-computed haversine, metric (not degree) buffers vs analytic circle area, equal-area cell area, point-in-polygon boundary rule, within-distance, nearest ordering, area-weighted vs whole-unit population with lower/upper bounds, density on land area, time joins/overlap |
| `test_adapters.py` | 24 | provider fixtures (ADS-B, USGS, NDBC, FIRMS, NWS, NHC forecast, SVI, TIGERweb, AIS) incl. unit conversion, sentinels, invalid coordinates, timestamp precedence, stale/expired logic; outage → *unavailable not empty*; 429; backoff+jitter; SSRF guard (metadata IP, `file://`, look-alike host, **redirect to unlisted host**); oversize response; cache quota; bbox validation; empty-but-successful = live |
| `test_api.py` | 27 | health, loopback/Origin guards, security headers, 8 cards × real workflow, cached never labelled live, parameter rejection, electoral *unavailable*, query CRUD + protection + rerun reproducibility, executions persisted apart from definitions, NL routing + refusal + injection string, **no-Ollama** path, Surprise/Reset keep saved data, CV upload validation (type/size/bomb/traversal), export/pack traversal, quotas/pruning, two-port maritime |
| `test_cases_ai.py` | 14 | investigation graph with derivations/evidence ids/no duplicate edges, case CRUD/notes/bookmarks/report/backup/restore, analyst edges labelled + orphan prevention + cascade, AI hypotheses never become edges, narrative validator (fabricated numbers, bad citations, URL/HTML), **prompt-injection** in feed text, planner ignoring injected tool/URL/SQL, unknown template rejected, tool allow-list + budget, custom plan runner, entity_lookup/graph_neighbors/report_generation |
| `test_resilience.py` | 8 | **all 8 cards with the network fully down**; live refresh falls back with a warning; live endpoints report *unavailable*; stale-cache fallback labelled; AIS **disconnect**, **partial then drop**, **reconnect with backoff + static join + bounded subscription** (local fake AIS server), bounded give-up, non-local URL override ignored; missing detection model degrades |
| `test_verification.py` | 7 | **independent recomputation** of published numbers (below) |

## 2. Independent verification of multi-source analyses (acceptance #6)

Each analysis was recomputed with a *different code path* (GeoPandas `sjoin`/`overlay`, per-point UTM buffers, `pyproj.Geod` brute force, pandas group-bys) and compared with what the app publishes.

| Analysis | Sources fused | Independent method | Agreement |
|---|---|---|---|
| Aircraft inside valid NWS alerts | adsb.lol × NWS alerts (zone-geometry resolved, validity at snapshot time) | GeoPandas `sjoin(intersects)` + pandas validity filter | exact (65 aircraft, 58 valid alerts) |
| Wildfire exposure | FIRMS × Census tracts × CDC SVI × CMS hospitals | per-point UTM buffers (5 km) unioned, `overlay` in EPSG:6933, area-weighted sum | estimate within **0.5 %** (124,418), upper bound exact (262,925), buffer area ±2 km² |
| Earthquake nearest facilities | USGS × CMS hospitals (geocoded) | `Geod.inv` brute force over all hospitals | top-5 order identical; distances ±0.01 km |
| Earthquake shaking exposure | USGS ShakeMap MMI ≥ 7 contour × tracts | polygonize + overlay in EPSG:6933 | within **0.5 %** (80,933) |
| Maritime × weather | MarineCadastre AIS (111,582 pts) × archived SMW polygons × time windows | pandas `sjoin(within)` + time filter | exact (77 vessels; 13 underway; 13 warnings) |
| Locality aggregates | Census tracts × SVI | pandas `groupby` | exact (population, land area; density ±0.2) |
| Custom plan: hospitals ≤15 km of epicentre | quake × CMS | `pyproj.Geod` | exact count |

## 3. Browser smoke and UX (Playwright)

| Spec | Tests | Covers |
|---|---|---|
| `discovery.spec.ts` | 12 | dashboard: 8 cards with AI-capability chips/status/Run Demo, Ask box, mode/feed/LLM badges, Surprise Me, Reset Demo; first-run tour once + Esc; **each of the 8 scenarios end-to-end** (workspace, metrics, evidence tab with E1, sources tab with licence, Investigate/Back buttons, no console/page errors); slash-focus; no unnamed controls; no horizontal scroll at 820 px |
| `workflows.spec.ts` | 10 | NL ask routing + refusal; **Modify Query → rerun → Save As → library duplicate/protected/run/delete**; **Investigate → graph ↔ map sync (both directions) → edge derivation → timeline → notes → report in new tab → case persists**; AI hypotheses leave edges unchanged; report export + Reset Demo keeps reports; Surprise Me; **historical replay plays**; narrative failure leaves results; electoral results *unavailable*; region search + box selection counts + layer presets |
| `live-ops.spec.ts` | 9 | Live Map (live NWS/ADS-B/USGS with state labels), **provider outage shown as unavailable**, **Investigate from a live feature** (server-held evidence), aircraft filters, AIS-without-key honesty + NHC forecast labelling, Sources page (≥15 adapters, licence, auth, working check), CV upload + invalid files, Settings/backup, domain hubs |
| `a11y.spec.ts` | 7 | **axe-core WCAG 2.0/2.1 A+AA: 0 serious/critical** on 7 pages |
| `design.spec.ts` | 3 | token parity with Hub `oracle.css` + PhotoVault `tokens.css`; no shadows/glass, radii, weights, Inter, AA contrast; side-by-side screenshots |
| `screens.spec.ts` | 10 | demo rehearsal: all scenarios + investigation + live map + sources + queries + vision screenshots (`docs/screenshots/demo-*.png`) |

Failure modes explicitly exercised (spec O): expired weather warnings (unit + valid-at exclusion count), disconnected AIS stream, rate-limited ADS-B (429), missing Ollama (API + UI), unavailable imagery model, stale cache, invalid uploads, provider outage in the live UI, network fully down.

Notes: (a) The live tests hit real providers; they assert *state labelling*, not specific counts. `investigate a live feature` depends on a live point being rendered: it re-picks on a miss and **skips** (never fails) if none is visible — in four consecutive runs it passed 3 times and skipped once; one earlier full run failed on a live-refresh race before the retry was added, and the final full run was 51/51. (b) The Playwright run uses SwiftShader software GL, so rendering speed there says nothing about a GPU browser.

## 4. Measured performance (this Mac; values, not targets)

| Metric | Measured |
|---|---|
| `start.sh` → API + UI answering (UI prebuilt) | **1.7 s** |
| Clean UI build (`rm -rf .next && npm run build`, Turbopack, warm `node_modules`) | **5.0 s** |
| API process RSS | 41–111 MB idle → **≈ 500 MB** after running all eight scenarios repeatedly (stable over 3 rounds; the pack cache keeps only files ≤ 3 MB parsed) |
| UI (Next) process RSS | ≈ 50 MB |
| Scenario latency, median of 5 (server compute + JSON) | Aviation 1.96 s · Maritime 0.48 s · Wildfire 0.49 s · Earthquake 1.72 s · Population 0.13 s · Electoral 0.18 s · Infrastructure **3.9–4.6 s** (heaviest: 9 k flood polygons × tract overlay) · CV 0.07 s |
| Result payload (display geometry simplified ≈ 40 m) | 0.5–3.8 MB per scenario (was up to 11.6 MB before simplification) |
| Object detection (YOLOX-s, CPU) | 40–50 ms typical, up to ≈ 250 ms on a busy first call |
| Ollama `gemma4:e4b`: NL planning | 2.8–6.0 s · sourced narrative 6–16 s · image description 9.0 s (first call includes ≈ 6 s model load) |
| Map time-to-ready (software-GL Chromium) | ≈ 1–2 s after data arrives; scenario page fully interactive in 2–5 s including the compute |
| Disk | packs 49 MB · detector 34 MB · runtime DB+exports 60 MB (executions stored compressed, pruned to 60) · HTTP cache ≤ 1 GiB quota (286 MB now: Census VTD/PL 94-171/TIGER downloads and provider responses) · `backend/.venv` 585 MB · `web/node_modules` 557 MB · `.next` 295 MB · `.git` 30 MB |
| Free space on the volume | 39 GB of 460 GB (91 % used — pre-existing; GeoFusion adds ≈ 1.8 GB total including build artefacts) |

## 5. Not covered / caveats
* Live AIS against the real AISStream service was **never run** (no key). The connector is verified against a local fake server only.
* Live `airplanes.live` could not be tested (HTTP 403 until registration).
* No load/soak test; single-user assumptions throughout.
* The upstream reference apps were not executed (see `REFERENCE_AUDIT.md`).
* Visual regression is by screenshots for human review (`docs/screenshots/`), not pixel diffs.
