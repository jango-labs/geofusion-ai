# GeoFusion AI — Autonomous Master Build Specification

## 

## Mission

Build **GeoFusion AI**, a polished, locally hosted, zero-additional-cost geospatial intelligence, data-fusion, and investigation demonstration application. Deliver working software, not mockups. The app is part of my personal AI portfolio and must not disrupt other applications on my Mac.



You are Claude Code acting as lead architect, full-stack developer, geospatial engineer, AI engineer, computer-vision engineer, security engineer, tester, and technical writer. Work autonomously on non-destructive project-local tasks. 



Pause only for credentials, paid actions, security exposure, global configuration changes, destructive operations, or changes to unrelated projects.

## 

## Non-negotiable constraints

1. **No additional paid services, trials that require a credit card, cloud hosting, metered commercial APIs, or runtime dependence on Claude/OpenAI paid APIs.** Existing Claude Code access is for development only; do not assume unlimited usage.
2. Host locally on my Mac, using isolated environments and a dedicated `\~/JangoAI/geofusion-ai` directory. Audit occupied ports, hardware, installed tools, and other running projects before making changes. Bind services to localhost by default.
3. Never mislabel historical, cached, simulated, forecast, or AI-inferred data as live observation. Show timestamps, coverage, provenance, and uncertainty. Never fabricate observations or analytical outputs.
4. Comply with licenses, attribution, terms, rate limits, redistribution rules, privacy, and security. Do not bypass access restrictions. Do not collect private voter data, perform facial recognition, or infer individual political preference.
5. Favor a reliably working demo over a broad but fragile collection of integrations. Keep a working main branch, tests, and milestone Git commits.

## 

## Phase 0 — Audit three reference platforms before coding

Independently inspect and verify the actual repositories, their current branches, licensing, dependencies, data feeds, functionality, and resource needs:

* OSIRIS: https://github.com/simplifaisoul/osiris ; https://osirisai.live/docs
* AEGIS OSINT Map: https://github.com/FNBIP/aegis-osint-map
* Akashic: https://github.com/CaviraOSS/Akashic



Create `REFERENCE\_AUDIT.md` with a feature-by-feature matrix identifying **verified implemented functionality**, documentation-only claims, dependencies, source code reusable under its license, and features better reimplemented. Verify license per repository and per reused component; absence of a license is not permission to copy. Treat AGPL and other copyleft obligations seriously; if compatibility or distribution implications are uncertain, independently implement ideas rather than copying code. Document attribution and required notices. Never assume a GitHub repository is production-ready or that a published feed is currently free.



Choose one coherent architecture: a unified GeoFusion AI application, **not three iframe dashboards or separately deployed applications**. Borrow OSIRIS-style situational awareness, AEGIS-style operational layers and timelines, Akashic-style entity/relationship investigation where verified, and our original natural-language analytics and demo-first UX. Explain build-vs-reuse decisions in `ARCHITECTURE.md`.

## 

## Preferred local architecture

* Frontend: Next.js, TypeScript, Tailwind CSS, MapLibre GL JS, deck.gl when justified, ECharts/Recharts, Lucide icons.
* Backend: Python FastAPI, Pydantic, HTTPX, GeoPandas, Shapely, PyProj.
* Storage: SQLite for users/settings/queries/case records, DuckDB Spatial and GeoParquet for analytics, local files for imagery and samples. Introduce PostGIS only if proven necessary.
* Local AI: Ollama with models sized for the detected Mac hardware; validated structured tool calls; no external inference requirement.
* Computer vision: OpenCV and appropriately licensed local object detection models (YOLO or equivalent); optionally a local vision-language model.
* Jobs: lightweight local background workers with rate limiting, retries, caching, bounded concurrency, and disk quotas.
* Map tiles: use a legally permitted free basemap within its fair-use policy; do not bulk-download public tiles. Provide an offline demo basemap via properly licensed, geographically bounded local tiles or a local static map alternative.
* Avoid global changes, conflicting ports, unnecessary containers, and oversized model downloads.

## 

## Free-first service substitution policy

Audit every inherited integration and replace paid or metered dependencies:

|Capability|Paid dependency to avoid|Preferred free-first approach|
|-|-|-|
|Mapping|Mapbox paid services, Google Maps paid APIs|MapLibre + permitted free/open tiles; locally packaged demo region tiles with license compliance|
|AI chat/reasoning|Claude/OpenAI/other paid inference APIs|Local Ollama models|
|Embeddings|Paid embedding APIs|Local sentence-transformers or Ollama embeddings|
|Search/news|Valyu or paid search/news aggregators|Official agency RSS/Atom/API feeds, public GDELT data where terms permit, and indexed locally fetched documents|
|Aviation|Paid flight tracking APIs|ADSB.lol, airplanes.live, OpenSky subject to current limits|
|Maritime|Paid commercial AIS feeds|AISStream if its current free terms and geographic coverage permit; NOAA Marine Cadastre historical AIS otherwise|
|Weather|Paid weather/map layers|NWS API, NOAA nowCOAST, NDBC, NHC, NOAA public datasets|
|Geocoding|Paid commercial geocoders|Local gazetteer and rate-limited permitted public geocoding; do not use public Nominatim for bulk or autocomplete|
|Satellite imagery|Paid satellite services|Public NASA/USGS/NOAA imagery and legally accessible STAC datasets, with availability and resolution limits disclosed|
|Cloud/database|Hosted commercial backends|Local SQLite, DuckDB, filesystem|
|Notifications|Paid push/communications APIs|Local in-app alerts; optional local email only with separately authorized account configuration|



Do not promise globally comprehensive real-time feeds, live satellite tasking, unrestricted weather radar tiles, or global free AIS. If no compliant free live source exists, implement honest historical/cached mode and clearly explain the limitation.

## 

## Unified data connector and provenance framework

Implement source adapters with schema validation, source URL, license/terms, authentication, geographic coverage, source observation time, retrieval time, refresh interval, data freshness status, coordinate reference system, geometry, confidence when provided, raw metadata, retries, and rate-limit compliance. Support points, lines, polygons, raster references, and time series. Provide health monitoring, logs, and bounded cache retention. Make each adapter independently testable with fixtures. Display missing coverage explicitly.

## 

## Data domains and integrations

### 

### Aviation

Use verified free ADS-B feeds such as https://api.adsb.lol/docs and https://airplanes.live/api-docs/; evaluate https://opensky-network.org/ . Display aircraft location, callsign, altitude, speed, heading, type, observation age, selection panel, regional filters, and locally recorded trails. Correlate with weather warnings. Never infer mission or fabricate history.

### 

### Maritime

Evaluate https://aisstream.io/ for free WebSocket AIS access (API key only after user supplies it); historical AIS via https://marinecadastre.gov/ais/ . Display vessel MMSI/name/type when available, speed/course/heading, last position time, selected vessel details, cached trails, historical shipping-density maps. Correlate with marine warnings, NOAA buoys, and coastal conditions. Show feed availability and coverage limits.

### 

### Weather, oceans, and hazards

Use https://www.weather.gov/documentation/services-web-api , https://nowcoast.noaa.gov/ , https://www.ndbc.noaa.gov/ , https://www.nhc.noaa.gov/ , https://earthquake.usgs.gov/fdsnws/event/1/ , https://www.fema.gov/about/openfema , https://water.noaa.gov/ , and NASA FIRMS https://firms.modaps.eosdis.nasa.gov/ where free registration is available. Integrate alert polygons, radar or other permitted map layers, buoy wind/waves, hurricanes, earthquakes, disaster declarations, flooding, and thermal anomalies. Distinguish observations from forecasts, and thermal anomalies from fire perimeters.

### 

### Demographics and electoral geography

Use Census API https://api.census.gov/data.html , TIGER/Line https://www.census.gov/geographies/mapping-files/time-series/geo/tiger-line-file.html , CDC SVI https://www.atsdr.cdc.gov/place-health/php/svi/index.html , public congressional district and voting tabulation district boundaries, and official state/local historical election datasets when available. Implement population density, age, income, vulnerability, population exposure estimates, and public aggregate election geography. Correctly distinguish blocks, block groups, tracts, VTDs, precincts, and districts; never misstate ACS geographic resolution or infer individual voting behavior.

### 

### Infrastructure and optional overlays

Use public CMS healthcare facility data https://data.cms.gov/ , EIA https://www.eia.gov/opendata/ , FCC public broadband datasets https://broadbandmap.fcc.gov/ , DOT https://data.transportation.gov/ , FEMA flood hazard data https://msc.fema.gov/portal/home , plus optional public cables/pipelines/ports/airports, air quality, schools, historical AIS, and selected public news/events. Verify data licensing, update frequency, geographic coverage, and accuracy before integration. Static facility data does not prove current operational status.

### 

### Public imagery and computer vision

Support JPEG/PNG upload, validated metadata, bounding boxes, confidence, counts, annotated exports, local captioning, optional image comparison and georeferencing when real metadata exists. Test chosen model on relevant aircraft/ship/vehicle/aerial imagery; never imply unsupported satellite recognition accuracy. No facial recognition or private surveillance. Use appropriately licensed sample images.

## 

## AI Discovery Dashboard — default homepage

Design a polished dark-mode command center. Above the fold show a prominent **Ask GeoFusion** natural-language input and a grid of **eight clickable, fully functional featured demo cards**. Each card must show title, plain-English question, sources, **AI capabilities demonstrated**, expected outputs, and current Live/Cached/Historical Demo status. Provide data feed health, recently run queries, saved queries, **Surprise Me**, and **Reset Demo**. A visitor should understand and launch a working scenario within 30 seconds.



Featured cards:

1. **Aviation + Weather:** aircraft positions intersecting NWS weather warnings. Capabilities: live ingestion, geospatial intersection, temporal filtering, AI synthesis.
2. **Maritime + Marine Weather:** vessels, NDBC buoys, marine warnings near Chesapeake Bay/Norfolk. Capabilities: streaming data, multi-source fusion, spatial correlation.
3. **Wildfire + Population Exposure:** NASA FIRMS, Census density, CDC SVI, hospitals. Capabilities: spatial joins, exposure estimation, uncertainty-aware briefing.
4. **Earthquake + Infrastructure:** USGS events, hospitals, population, transport. Capabilities: proximity, buffer analysis, evidence-backed reporting.
5. **Population Insights:** demographic choropleths and county/tract comparisons. Capabilities: natural-language queries, statistics, geographic aggregation.
6. **Electoral Geography:** VTD/district boundaries, population, historical aggregate results where available. Capabilities: boundary alignment, temporal comparison, visualization.
7. **Infrastructure Resilience:** flood hazards, public facilities, broadband/energy and population. Capabilities: multi-layer geographic risk screening.
8. **Computer Vision:** sample image object detection, bounding boxes, descriptions. Capabilities: local CV, image understanding, reporting.



Clicking a card must execute a real predefined workflow: set map extent/time/layers, retrieve or load properly labeled datasets, run deterministic analysis, show map/table/chart, create sourced AI summary, and allow **Modify Query**, **Investigate**, **Save**, **Export**. No prewritten answer disguised as an actual result. Build an offline-ready, geographically bounded historical/sample fixture for each card. If a feature is unavailable, show an explicit degraded-mode message rather than a broken card.

## 

## Custom and saved query library

Visitors can type their own question and run it through a validated natural-language-to-tool pipeline. Implement SQLite-backed query records with title, description, category, prompt, geography, time window, sources, layer settings, execution plan, timestamps, and ownership scope appropriate to a single-user local app. Support create/edit/duplicate/delete/search/save/rerun. Protect featured system queries from deletion. Persist query execution provenance and outputs separately from reusable query definitions. Do not allow unrestricted LLM-generated SQL or shell execution.

## 

## Investigation Workspace — signature differentiator

From any aircraft, vessel, hazard, infrastructure asset, region, or analytical result, offer **Investigate**. Open a unified case workspace with:

* selected entity/event and source record;
* interactive map and relevant layers;
* evidence timeline and observed/cached timestamps;
* relationship graph linking entities, events, locations, observations, and sources;
* deterministic spatial/temporal relationships with explicit calculation criteria;
* related documents, images, and computer-vision outputs where appropriate;
* AI-generated hypothesis/summary clearly separated from verified evidence;
* notes, bookmarks, saved case, and exportable report.



Build a small but functional relationship graph; use lightweight local graph representation or SQLite tables unless a dedicated graph database is justified. Do not invent entity identities, causal relationships, or confidence scores. Allow the viewer to trace every assertion to its source and calculation. This should be integrated into the main app, not an iframe to another project.

## 

## Map and interface

Navigation: Discovery, Live Map, Aviation, Maritime, Weather \& Hazards, Population, Electoral Geography, Infrastructure, Computer Vision, Investigations, Saved Queries, Reports, Data Sources, Settings.

Map: MapLibre interactive map with layer toggles, clustered markers, polygons, choropleths, opacity, legends, search, bbox/radius selection, time filtering, observation freshness, attribution, and performant viewport-based loading. Right panel: selected observation/entity details and source evidence. Bottom: timeline and replay controls. Support desktop and tablet layouts, accessible controls, loading states, and consistent visual hierarchy.

## 

## Deterministic geospatial AI

Use local Ollama for natural-language interpretation and sourced explanation. Tool schemas must constrain dataset selection, geography, filters, time, and allowed operations. Perform distance, buffer, polygon intersection, point-in-polygon, temporal joins, aggregation, and population estimation in deterministic geospatial code. Show methodology and approximation limitations. The LLM must not fabricate numbers, unsupported source claims, or relationships. Handle model failure gracefully by showing computed results without AI narrative.

## 

## Reports and historical replay

Generate HTML and browser-printable PDF reports with title, region, date/time, sources, observations, calculations, maps/charts, AI narrative, and limitations. Provide a timeline with supported historical earthquake/disaster observations and locally retained AIS/ADS-B observations. Never synthesize historical tracks without an explicit simulation label. All eight demo cards must work in a clearly labeled offline/historical mode after setup.

## 

## Security and operations

Validate upload types/sizes, sanitize external text, prevent path traversal and SSRF, restrict model tools to an allowlist, apply API timeouts, enforce cache/disk quotas, keep secrets out of logs/Git, use localhost-only binding, and provide safe startup/shutdown scripts. No public exposure, reverse proxies, or remote access configuration without authorization. Protect existing Mac services and data. Provide logs, health endpoints, and troubleshooting guidance.

## 

## Autonomous implementation order

**Phase 0:** hardware/environment and three-repository comparative audit, licenses, cost dependencies, architecture decision.
**Phase 1:** isolated project, Git, frontend/backend skeleton, MapLibre, local database, basic working app.
**Phase 2:** source registry, feed adapters, NOAA/NWS and USGS, live/cached/demo mode, feed health.
**Phase 3:** ADS-B and AIS/historical marine, weather overlays, aviation/maritime panels.
**Phase 4:** Census/TIGER, SVI, FEMA, public infrastructure and electoral geography; optimize large geometries.
**Phase 5:** deterministic spatial/temporal fusion, query result schema, provenance.
**Phase 6:** local Ollama and safe structured query tools; local computer vision.
**Phase 7:** Discovery Dashboard, eight featured cards, custom/saved queries, AI capability labels.
**Phase 8:** Investigation Workspace, relationship graph, evidence timeline, saved cases.
**Phase 9:** report generation, replay, offline sample datasets, guided first-run tour.
**Phase 10:** integration tests, regression tests, performance/security review, polished UX, documentation and final demo rehearsal.

After each phase: run tests, verify the actual UI and API, update `DEVELOPMENT\_LOG.md`, record unresolved issues, commit a working checkpoint, and continue. Prioritize end-to-end working vertical slices over many incomplete integrations. If a free service requires user registration, isolate it behind a provider adapter, implement a valid fallback, and request the credential at a checkpoint; do not halt unrelated work.

## 

## Required documents

`README.md`, `ARCHITECTURE.md`, `REFERENCE\_AUDIT.md`, `DATA\_SOURCES.md`, `FREE\_SERVICE\_SUBSTITUTIONS.md`, `MODEL\_INVENTORY.md`, `DEVELOPMENT\_LOG.md`, `TEST\_RESULTS.md`, `KNOWN\_LIMITATIONS.md`, `DEMO\_GUIDE.md`, `SECURITY.md`. Record exact data URLs, licensing, credentials needed, update cadence, coverage, and status. `DEMO\_GUIDE.md` must give a short scripted walkthrough for each card and Investigation Workspace, including the AI capabilities demonstrated.

## 

## Acceptance tests / definition of done

1. App starts and stops reliably on localhost without breaking existing Mac applications.
2. Dashboard renders eight working cards with AI capability labels, status, and a natural-language query box.
3. Map supports multiple sourced layers and correct temporal/geographic filtering.
4. Weather and earthquake public sources work; ADS-B works where provider permits; AIS live or honest historical fallback works.
5. Census/demographic and electoral-geography analyses demonstrate correct geographic resolution and provenance.
6. At least three genuinely working multi-source deterministic spatial analyses have independently verified results.
7. Local computer vision processes a sample image with visible annotations.
8. Local Ollama can invoke approved tools and explain actual results; unavailable inference does not break the analytical output.
9. Investigation Workspace connects source-backed entities, events, map, timeline, and relationship graph; saved cases work.
10. Custom queries and saved query CRUD/rerun work.
11. HTML/PDF reports and historical/offline demo mode work.
12. Every featured card has an automated or repeatable smoke test and a usable offline fallback.
13. No paid runtime dependency, no exposed secrets, no undocumented license violation, no unapproved system-wide changes.
14. Documentation and final demo script are complete; incomplete items are reported truthfully.

## 

## Final report

Provide project path, localhost URL, exact startup/shutdown commands, reference-platform audit outcome, actual reused components and licenses, free-service substitutions, functioning feeds, installed local models, demo-card status, investigation workflow, test results, performance and disk footprint, required manual credentials, known limitations, and recommended next enhancements. Do not claim success without test evidence.

## 

## Execute now

Inspect the environment and three repositories, write the audit and architecture, then build the unified application through working milestones. Autonomously resolve routine defects. Never stop at a plan or mockup. Preserve zero-additional-cost operation, data integrity, security, and existing projects. Pause only for actions that require explicit authorization.



\---

# EXPANDED ENGINEERING REQUIREMENTS — AUTHORITATIVE DETAIL

The requirements below expand the preceding specification. Implement them as acceptance criteria, not optional inspiration. Where an external provider does not offer compliant free access, preserve the UI and adapter with an explicit historical/cached fallback, and report the limitation.



## A. Detailed reference-repository audit and reuse decision

For each of OSIRIS, AEGIS, and Akashic, inspect package manifests, source tree, build scripts, runtime configuration, tests, LICENSE, vendored assets, and the latest relevant commits. Record the feature, source file(s), runtime services, estimated RAM/storage, credential requirements, license, maturity (working/tested/documented-only), and whether reuse is permissible. Run each reference application in isolation only if doing so is safe, feasible, and free. Do not modify their upstream copies. Produce a scored decision matrix for (1) unified architecture fit, (2) offline readiness, (3) Mac resource demands, (4) licensing compatibility, (5) testability, (6) provider dependency, and (7) maintenance cost. Distinguish copying licensed code from implementing an independently designed capability. Do not assume AGPL source can be merged into a differently licensed application without consequences. Maintain a component provenance manifest.

## 

## B. Source adapter technical contract

Define a typed adapter interface with `id`, `capabilities`, `coverage`, `license`, `auth\_status`, `health`, `fetch\_bbox`, `fetch\_time\_window`, `normalize`, and `cache\_policy` where supported. Each returned observation must preserve `source\_id`, stable external identifier where available, `observed\_at`, `retrieved\_at`, CRS, geometry, original units, normalized units, quality flags, and a link to documentation or record. Validate latitudes/longitudes, timestamps, geometries, unit conversion, and duplicate identifiers. Do not infer absence of events from a provider outage. Bound retries with exponential backoff and jitter; use per-source concurrency and storage limits. Include provider-specific fixtures, schema drift detection, and offline integration tests. Build a source registry UI showing coverage, latest successful fetch, error state, age, and license/attribution. Ensure external input cannot trigger SSRF or uncontrolled requests.

## 

## C. Aviation engineering contract

Support provider selection and graceful fallback, geographically bounded queries, provider-compliant refresh cadence, and per-observation timestamps. Aircraft fields when available: hex/ICAO identifier, callsign, registration, model/type, altitude with unit, ground speed, track/heading, vertical rate, squawk only if permissible, and on-ground state. Render heading-oriented symbols, optional trails only from genuinely retained observations, clustering at low zoom, stale markers, detail panels, filtering by type/altitude/time, and region counts. Distinguish last reported position from animation/interpolation. Include a verified demo region with reproducible cached observations and weather polygon intersection tests.

## 

## D. Maritime engineering contract

Build a backend-only AISStream WebSocket connector if current free terms permit; validate API-key handling, bounded bounding-box subscriptions, message-type parsing, MMSI normalization, static/voyage data joins when available, reconnect/backoff, and provider-specific retention limits. Vessel fields when available: MMSI, vessel name, ship type, speed over ground, course over ground, true heading, navigation status, position, observed time, and destination explicitly labeled as self-reported when present. Implement map markers, vessel detail panel, stale indicators, filters, local trails, and geographic traffic density for permitted historical AIS. Prefer a Norfolk/Chesapeake Bay bounded demo and one other major port for comparison. Historical AIS downloads must be geographically and temporally bounded with explicit disk budget. Never imply AIS completeness or real-time vessel safety from sparse coverage.

## 

## E. Weather and hazard map layers

Implement NOAA NWS alerts with geometry, severity, issued/effective/expires timestamps, and clear alert type; nowCOAST weather overlays using a compliant supported service interface; NDBC station positions with actual station-observed wind/wave/pressure/temperature and measurement time; NHC forecast tracks and cones with forecast/observation distinction; USGS earthquake magnitudes, depths, and event times; NASA FIRMS thermal detections with confidence and sensor; FEMA declarations; and water/flood observations when available. The user must be able to toggle each layer, inspect legend, adjust opacity, view freshness, and see warnings when layers are stale or unavailable. Avoid showing forecast polygons as measured event footprints. Build cross-layer queries for aircraft/weather, vessels/marine warnings, earthquakes/hospitals, and fire/population.

## 

## F. Census, population, vulnerability, and electoral data fidelity

Choose a reproducible primary geography and dataset vintage for each demo. Store dataset year, survey/decennial source, geographic unit, and MOE where applicable. Support tract, block group, block, county, state, congressional district, and VTD boundaries only where data exist. Calculate population density with documented land-area denominator and units; implement point-in-polygon, buffers in suitable projected CRS, and intersected population approximations with disclosed method (whole-unit inclusion versus area-weighting). Do not imply uniform population distribution without caveat. Keep ACS estimates distinct from 2020 decennial counts. For election data, document state/county coverage and year, handle precinct/VTD mismatch, do not fabricate crosswalks, and show an explicit unavailable state when boundaries and results cannot be aligned. Provide demographic and historic aggregate election comparisons only, without individual voter targeting.

## 

## G. Infrastructure and exposure workflow

Load appropriately licensed, bounded public facility data: hospitals/healthcare, airports, ports, roads/bridges, FEMA flood zones, public broadband and energy summaries, and selected cables/pipelines if validated. Track each dataset's as-of date and do not treat static assets as live operating status. Implement a reproducible hazard-exposure workflow: select polygon or event, buffer where justified, intersect facilities, aggregate approximate population, show map/table/metrics, explain assumptions, and export evidence. At least one workflow must include a high-vulnerability overlay; at least one must compare two geographic areas.

## 

## H. Computer vision workflow

Implement safe upload, image metadata inspection, EXIF coordinate handling only when present, object-detection inference, confidence threshold control, annotated preview, count-by-class, export of annotated image plus JSON results, and local vision-language narrative clearly separated from detector output. Select model weights based on actual Mac memory and licensing. Test aircraft, ship, and vehicle imagery using legally usable examples; document known failure cases, confidence calibration limits, and poor aerial/satellite transfer performance of generic models. Optional image comparison or segmentation must be disabled or explicitly labeled experimental until tested. Never geolocate an unreferenced image by guessing.

## 

## I. AI tool orchestration and answer provenance

Implement a planner/executor separation: natural-language input -> constrained query intent -> validated typed tool calls -> deterministic calculations -> evidence bundle -> optional Ollama narrative. Maintain an allowlist of supported tools: source lookup, bbox/time query, layer activation, buffer, intersection, nearest facilities, population aggregate, time-series summary, entity lookup, graph neighbors, report generation. Validate every argument, maximum geographic extent, row limit, time window, and compute budget. No unrestricted generated SQL, Python, shell, arbitrary URL fetch, or file access. Record query execution ID, source versions, observation windows, tool calls, warnings, numerical outputs, and narrative separately. The system must still return map/table evidence when Ollama is unavailable or produces invalid output. Add adversarial prompt-injection tests using malicious feed text.

## 

## J. AI Discovery Dashboard: exact user experience

Above the fold: brand, short purpose statement, a large 'Ask GeoFusion' field, operating-mode badge, feed health indicator, and eight featured cards. Each card shows an icon, plain-language question, geography, source names, AI capability chips, expected output, and Run Demo. Clicking opens the map and right-side result panel, automatically sets viewport/time/layers, runs a real saved query definition, shows loading/progress, then displays result metrics, interactive map highlights, chart/table, source evidence, and AI explanation. Provide 'Modify Query', 'Investigate', 'Save As', 'Export Report', and 'Back to Discovery'. Provide clear failure/degraded states. 'Surprise Me' selects only demos with a verified functioning live or offline fixture; 'Reset Demo' clears temporary selections and restores default view without deleting saved user data. Add a first-run 30-second guided tour and keyboard-accessible controls. Every featured card must identify which capabilities it demonstrates: streaming ingestion, spatial reasoning, time correlation, computer vision, local LLM tool use, data fusion, statistics, reporting, or graph investigation. Verify eight end-to-end workflows, not merely card rendering.

## 

## K. Saved queries and case workspace data models

Use separate entities for QueryTemplate, QueryExecution, SourceObservation, InvestigationCase, CaseItem, EvidenceLink, Entity, and Relationship. Query templates contain editable prompt, geographic scope, time window, layer settings, source requirements, and approved tool plan. Query executions capture actual parameters, output, timestamps, provenance, and errors. Cases contain title, summary, tags, created/updated timestamps, user notes, bookmarks, linked query executions, map state, timeline range, and report exports. Relationships store from/to IDs, relation type (e.g., observed-in, intersects, within-distance, same-source, time-overlap), derivation method, calculation parameters, evidence IDs, and whether inferred or directly observed. Prevent duplicate edges and orphaned evidence. Graph interactions should synchronize map selection, detail panel, and timeline. Include local backup/export of saved queries and cases.

## 

## L. Investigation Workspace: required interactions

Any map marker, polygon, card result, or tabular row must support 'Investigate'. Opening a case shows a selected object with source metadata; connected observations/entities; a small interactive relationship graph; timeline; map; evidence table; notes; and AI-assisted analysis. Clicking graph nodes focuses the map and details; clicking map features highlights graph neighbors. User can add/remove case items, save investigation, reopen it, export report, and inspect the derivation of each edge. The AI may propose hypotheses but cannot silently convert them into verified graph relationships. Support an offline case demo using an earthquake, a hospital, a county/tract, and a FEMA hazard or a maritime weather event.

## 

## M. Visual and interaction specification

Use the EXACT established design system of the existing Personal AI Hub applications. Before writing new UI, inspect their source code and any DESIGN.md, design tokens, shared components, fonts, colors, navigation, cards, spacing, icons, breakpoints, and interaction patterns. Treat OSIRIS, AEGIS, and Akashic strictly as functional/architectural references, NOT visual-theme references. Reuse existing tokens and components where safe without changing the existing apps. Do not invent a separate dark command-center theme; support dark mode only if consistent with the Hub. Preserve recognizable Hub shell, typography, spacing, card treatments, and UI states across Discovery, Map, and Investigation views. Create a DESIGN\_SYSTEM\_ALIGNMENT.md with audited source paths, exact token/component mappings, screenshots or visual comparisons, justified GeoFusion-specific extensions, and responsive/accessibility verification. If existing app paths are not apparent, search read-only in likely project directories; ask the user only if the design source cannot be located. Never edit the existing Hub applications. Navigation: Discovery, Live Map, Aviation, Maritime, Weather \& Hazards, Population, Electoral Geography, Infrastructure, Computer Vision, Investigations, Saved Queries, Reports, Sources/Health, Settings. Main map supports marker clustering, heading markers, polygons, choropleths, legend, opacity, layer presets, region search, bbox/radius selection, and timeline. Right panel supports source metadata, related observations, result metrics, chart/table, and investigation action. Bottom timeline supports playback and speed control only when legitimate historical observations exist. Loading, empty, stale, error, no-coverage, and cached states must be visually distinct. Preserve attribution and ensure public map tile use stays within provider terms.

## 

## N. Report, replay, and offline demo specification

Generate HTML and printable PDF briefings with report title, date, region, query, methods, source inventory, observation timestamps, maps/charts, result table, calculations, AI interpretation, caveats, and reproducibility metadata. Build a bounded historical replay engine with ordered timestamped observations and synchronized layers; never create fictional trails in live mode. For every featured card, ship a geographically bounded offline fixture or legally redistributable sample data; mark synthetic examples clearly. Demonstrate startup without network after initial model/data setup, and show a source outage without misleading users.

## 

## O. Quality gates and measurable tests

At each phase, verify application startup, API health, UI route, error logs, and regression suite before Git checkpoint. Include unit tests for CRS conversions, distance units, polygon containment/intersection, time-window joins, population estimate calculations, source timestamp precedence, AIS/ADS-B normalization, and query-plan validation. Integration tests use recorded permitted fixtures and never depend solely on unpredictable live providers. Browser smoke tests cover each of eight cards, query modification, save/rerun, investigate, graph-map synchronization, report export, and reset. Test expired weather warnings, disconnected AIS stream, rate-limited ADS-B, missing Ollama, unavailable imagery model, stale cache, and invalid uploads. Measure startup time, map responsiveness, inference latency, RAM, and disk footprint on actual Mac; record values instead of inventing targets. A feature is complete only when exercised with evidence and no critical failure. Keep a known-limitations register and do not claim 100% coverage when providers lack data.

## 

## P. Operational handoff

Provide one-command start and stop scripts, configuration template with zero secrets, source status/diagnostics page, local backups for saved queries/cases, disk cleanup procedure, model download inventory, provider registration checklist, license notices, and a 10-minute guided demonstration script. Add `FEATURE\_TRACEABILITY.md` mapping every requirement in this expanded specification to implementation path, test, and completion status (Complete / Partial / Blocked / Deferred with reason). Keep `REFERENCE\_AUDIT.md`, `FREE\_SERVICE\_SUBSTITUTIONS.md`, and `TEST\_RESULTS.md` current. Require explicit user permission before enabling Tailscale exposure, changing existing Mac services, or requesting paid access.

