# KNOWN_LIMITATIONS.md

A register of what GeoFusion does **not** do, does only partly, or does with caveats. Nothing here is hidden in the UI: the same limits appear in each result's *Limitations* list, report, or degraded-state banner.

## A. Blocked on a credential, form or provider decision (need you, or a provider)

| # | Limitation | Why | What you do | Effect today |
|---|---|---|---|---|
| L1 | **No live AIS** | AISStream needs a free personal key | register at aisstream.io; save `{"AISSTREAM_API_KEY": "…"}` to `data/runtime/secrets.json` | Maritime scenario uses a genuine **historical** day (2023-09-10); the connector is built and unit-tested but never ran against the real stream |
| L2 | **Election results unavailable** | MIT Election Lab files sit behind a Harvard Dataverse guestbook (personal-details form). The app will not submit forms for you. | download `countypres_2000-2024.tab` and `1976-2024-house.tab` into `data/inbox/`; `build_packs.py electoral` | Electoral scenario shows boundaries, VTD population and alignment checks, and states **results unavailable**; no temporal comparison of results |
| L3 | airplanes.live disabled | returns HTTP 403 until you email contact@airplanes.live | email them | adsb.lol + OpenSky only |
| L4 | Broadband (FCC) and energy (EIA) overlays | free keys/registration | register; isolate keys in `secrets.json` | Infrastructure scenario marks them **unavailable** (no estimates) |
| L5 | Census Data API (ACS tables beyond SVI) | now requires a key | optional | decennial counts + SVI used instead |

## B. Data limits (true to the sources, not bugs)

* **Cached ≠ live.** Aviation and wildfire ship a *cached snapshot* captured 2026-10-20 ~01:00 UTC. Alerts in it will have expired by the time you view it; the scenario evaluates validity **as of snapshot time** (shown). Use *Refresh live* for current data (works only with network + provider availability).
* **ADS-B**: volunteer receivers; no global completeness; positions are last-reported (age shown), never interpolated; trails exist only for positions this app retained while the Live Map was open (none are synthesized).
* **NWS alerts**: forecast/warning products, not measured footprints. Alerts that have no polygon are resolved through NWS zone geometry (flagged) up to a per-request budget; the rest are excluded and counted.
* **AIS history**: one day (2023-09-10), downsampled to one report per vessel per 5 minutes; MarineCadastre 2024 daily files returned 404, so no newer archive was used. AIS is self-reported and incomplete.
* **FIRMS** detections are thermal anomalies (agricultural/industrial/prescribed burns included), not fire perimeters. The wildfire region was chosen automatically (highest total fire radiative power among western-US cells with ≥150 k residents on the capture day) — documented in the pack manifest.
* **Population**: 2020 decennial tract counts (differential privacy noise); the screening estimate assumes uniform density inside tracts and reports lower/upper bounds that can be very wide for complex hazard shapes (e.g. flood zones: 0 – 225 k for Norfolk). ACS-derived SVI percentages carry margins of error that the UI does not chart.
* **Hospitals**: CMS lists *no coordinates*; they are geocoded by the Census Geocoder with 82 % (Hampton Roads) – 94 % match rates, so some real facilities are missing from maps and counts. Presence ≠ operating status.
* **FEMA NFHL**: regulatory flood zones on effective maps (~30 m simplification for display), unmapped communities have no data, effective vintage varies; no sea-level-rise/pluvial flooding. Virginia Beach coverage is 97 % of tract area (the rest lies outside the downloaded extent).
* **Electoral geography**: 2020 VTDs ≠ current precincts; Virginia redistricted in 2021, so VTD→district assignment is by representative point with 25 straddling VTDs flagged; **no VTD↔precinct crosswalk and no individual-level data exist or are inferred**.
* **Earthquake scenario** is the 2014 South Napa event with 2020 population and *current* hospital/airport lists — a historical what-if screen, not a damage assessment.
* **Computer vision**: COCO-trained YOLOX-s; poor on overhead imagery (see `MODEL_INVENTORY.md`); no satellite claims; comparison/segmentation not implemented.

## C. Feature gaps against the specification (honest status)

| Spec item | Status | Note |
|---|---|---|
| nowCOAST overlays | **Partial** | NCEP radar WMS overlay only; nowCOAST not integrated |
| NHC forecast tracks/cones | **Complete (live only)** | Live Map layer `NHC forecast cone & track` labelled **Forecast** (cone = centre-track uncertainty, not impacts); no bundled offline fixture, so it appears only when a storm is active and the network is up |
| NWS/FEMA/NDBC *time-slider* on the live map | **Partial** | USGS has a days/magnitude filter; other layers show "latest"; replay exists only for the historical AIS scenario |
| Historical earthquake/disaster **timeline across scenarios** | **Partial** | Napa aftershock chart + FEMA declaration chart; no unified timeline page |
| Locally retained ADS-B/AIS **replay** | **Partial** | ADS-B observations are retained in SQLite (200 k cap) and exposed as per-aircraft trails; no replay UI for them. AIS replay uses the historical day only (two ports) |
| Geocoding / region search | **Partial** | local gazetteer of US states and counties (bundled Census boundaries); no address or place-name search |
| Interpolated/animated aircraft | **Not done on purpose** | spec forbids implying interpolation |
| Shared **graph database** | **Not needed** | SQLite tables; deterministic edges with derivation; one-hop discovery from the opening execution only |
| PDF export | **Partial** | print-optimised HTML; use the browser's Print → Save as PDF (no server-side PDF renderer, to avoid a headless-browser dependency) |
| Multi-user / auth | **Out of scope** | single-user local app, loopback only |
| Windows/Linux support | **Untested** | developed and tested on macOS arm64 |

## D. Engineering caveats

* The LLM narrative validator proves numbers/citation ids exist, not that every sentence is semantically supported (see `MODEL_INVENTORY.md`). Planner choices are validated but can still pick a sensible-but-wrong scenario for an ambiguous question; the chosen scenario, parameters and routing (`ollama:` or `rules`) are always shown.
* Live provider behaviour was observed only on 2026-10-19/20. Free-tier terms, endpoints and schemas can change; adapters have fixture tests but a schema change would show as *Unavailable*, not as wrong data.
* Large payloads: scenario responses are 0.5–4 MB JSON (display geometry is simplified to ~40 m; analyses use full-resolution geometry). The UI renders 6 k features per layer at most.
* The Playwright suite uses an installed headless Chromium with software WebGL (SwiftShader), so map-performance numbers from it are not representative of a GPU browser.
* The e2e tests exercise the *real* running app and its SQLite DB (they clean up their own saved queries; cases/reports they create remain until you delete them or press Reset Demo, which keeps cases and reports).
* `reference-audit/` holds shallow clones of the three reference repositories for inspection only; they are git-ignored, never executed, and may be deleted.

## E. Release 1.1 additions
* **nowCOAST**: only six curated layers are supported (radar, GOES IR, GOES visible, warnings, lightning, SST; the maritime view omits none of them but orders them differently). Overlays are *current* NOAA imagery; for cached/historical scenarios the panel says so and shows a mismatch warning. Tiles come straight from NOAA to your browser, so they need network access; offline, the panel reports "unavailable". Display-only: never used in any calculation. Frame availability, age and latency are NOAA's.
* **AI Execution Trace** records what the system actually did; it intentionally does not show model reasoning. A model's one-sentence rationale is shown only when the planner returned one. Executions pruned beyond the 60 newest lose their trace.
* **Dashboard** compaction targets 1280×800 and 1440×900; smaller windows reflow to fewer cards above the fold. The top-bar tagline is hidden below 1400 px.
* **Computer vision unchanged**: YOLOX-s remains COCO-trained and weak on overhead views (recall ≈ 0.41 on the 8-image evaluation). The comparative evaluation was small (8 images, hand-counted, count-level scoring) and its legal findings are not legal advice; see `CV_MODEL_EVALUATION.md`.
* One backend test (`stale cache served and labelled when provider down`) failed once in one full run and passed on every rerun; cause not identified.

## F. Live Aviation
See `LIVE_AVIATION.md` §8. In short: **adsb.lol's free tier is 500 requests/day (≈ 83 min of 10-s polling), after which the hub continues on adsb.fi / OpenSky and says so**; volunteer ADS-B coverage is incomplete; the display lags the newest observation by about one interval because only real observations are animated; trails exist only from first sighting by this app; routes are *published/unverified* (no verified routes, no scheduled/estimated times, no airline logos); tar1090-db has no stated licence and OpenSky anonymous terms are research/non-commercial; very wide views are clipped to the provider's 250 nm radius (flagged in the UI); browser tests use the live provider so counts vary.

## G. Map-first workspaces
See `MAP_FIRST_UI.md` (Limitations): study-area-only coverage for population/electoral/infrastructure; tract is the finest population geography; VTDs ≠ precincts; hospital positions are geocoded static listings; energy, broadband, election results and precinct lines unavailable. The Live Map page (`/map`) keeps its previous full-page layout.

