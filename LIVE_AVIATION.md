# LIVE_AVIATION.md — Live Aircraft Tracking & Flight Intelligence

**Where:** http://127.0.0.1:8851/aviation/live — sidebar **Live Aviation**, or the **Live Aviation** button on the Discovery page. The mode switch at the top of the controls toggles between **Live Tracking** and the **Analytical demo** (the cached Aviation + Weather card); the analytical card has a *Live tracking* button back.

This is an enhancement of GeoFusion AI (same backend, design tokens, security controls, trace panel). Hub / PhotoVault / Ollama configuration are untouched. No paid services, no Docker, no new ports (API 8850, UI 8851, localhost only).

## 1. What it does
| Capability | Implementation |
|---|---|
| Moving aircraft, automatic updates | Browser polls GeoFusion's own API every 4 s; the **backend hub** polls the provider chain (adsb.lol → adsb.fi → OpenSky) every 10 s per shared region. No Refresh needed (Pause / Resume / Refresh / Reset view are provided). |
| Heading-oriented icons | Symbol rotation = the reported ground track (`track`; falls back to aircraft heading and says so). |
| Smooth motion without fake observations | Each aircraft is tweened **between its previous and its newest observed position** (ease over the observation interval, 1.5–12 s). Nothing is extrapolated beyond the last observation; gaps > 2 min snap instead of gliding; the panel always shows the real observation time and age. |
| Many aircraft | One GeoJSON source updated ≈ 8 fps; clustering (supercluster) below zoom 6.5 when > 400 aircraft; measured frame cost in §5. |
| Viewport-adaptive query | The viewport is snapped to a *shared region* (centre on a 0.5° grid, radius from 25/50/100/150/200/250 nm). A view needing more than the provider's 250 nm limit is clipped to the central 250 nm **and the UI says so**. |
| Status | `LIVE` (last provider success within 3 poll intervals — 30 s for adsb.lol, 75 s for the 30-s OpenSky fallback — and no failures) · `STALE` (older, or failing, ≤ 10 min — also derived client-side if the browser stops hearing from the backend, using the server's clock offset) · `OFFLINE` (> 10 min / never) · `PAUSED` · `REPLAY`. Source, last-success time (UTC), data age, poll interval and how many sessions share the poll are shown. |
| Flight details | Click an aircraft (or search): identity, route, aircraft, live telemetry, sources & attribution (§3–4). |
| Follow Aircraft | Keeps the aircraft centred (eased each frame); dragging, zooming or touching the map ends following; selection survives refresh cycles; if the aircraft stops being reported the panel says *Signal lost — last observation N min ago*, the last observed position stays (dimmed) and tracking resumes automatically if it reappears. |
| Trail | 15 / 30 / 60 min, drawn **only** from observations the backend retained (SQLite `ac_obs`; retention configurable 15–1440 min, default 120 min, ≤ 1.5 M rows). The line is **broken wherever observations are > 3 min apart**; nothing is interpolated or reconstructed. |
| Replay | *Replay 15 min*: frames built from retained observations (latest observation ≤ 2 min old per aircraft), status `REPLAY`; live polling pauses. |
| Search | callsign / flight number / tail number / ICAO24 / airline or registered owner across everything the hub currently tracks; if nothing local matches it asks adsb.lol's global lookup endpoints (cached 10 s). |
| Filters | altitude range, ground speed range, category (ADS-B emitter groups), data freshness, on-ground toggle, free-text filter; area = current view plus city presets (Mid-Atlantic, New York, Atlanta, Chicago, Dallas, Los Angeles, London). |
| Weather overlays | **NWS alerts** (existing live layer, forecast/analysis products) and **NOAA nowCOAST** curated layers (radar, GOES IR/visible, warnings, lightning) drawn *beneath* aircraft. Display-only. |
| Analyze Flight | See §6. |

## 2. Provider behaviour (measured)
**Important finding:** adsb.lol's free API is rate-limited by the response header `x-ratelimit-limit: 500, 4;w=1, 60;w=60, 500;w=86400` — i.e. **4 requests/s, 60/min and 500 requests per day**, resetting at 00:00 UTC. At the intended 10-s cadence one region would use the whole daily allowance in ≈ 83 minutes. (This machine hit it during heavy automated testing: HTTP 429 with `x-ratelimit-remaining: 0`, `x-ratelimit-reset: 4896`.) The hub therefore treats providers as an ordered, health-aware chain and never relies on a single one:

| Order | Provider | Endpoint | Terms / limits | Role |
|---|---|---|---|---|
| 1 | **adsb.lol** | `GET https://api.adsb.lol/v2/point/{lat}/{lon}/{nm}` (≤ 250 nm) | ODbL 1.0 data; free tier 500 req/day, 60/min, 4/s | primary (as requested) |
| 2 | **adsb.fi open data** | `GET https://opendata.adsb.fi/api/v3/lat/{lat}/lon/{lon}/dist/{nm}` (≤ 250 nm; same readsb JSON) | **personal, non-commercial use only; must cite adsb.fi + link**; 1 request/s; invalid/429 responses count toward the limit | automatic continuation when adsb.lol is paused/exhausted; verified live (179 aircraft) |
| 3 | **OpenSky Network** (anonymous) | `GET https://opensky-network.org/api/states/all?lamin…` | research/non-commercial; small credit budget, 10-s resolution | last resort, ≤ 1 call / region / 30 s, paused 10 min after a 429; verified live (35 aircraft) |

The order is configurable with `GEOFUSION_AVIATION_PROVIDERS` (default `adsb_lol,adsb_fi,opensky`).

| Item | Behaviour |
|---|---|
| Poll cadence | One request per active region every **10 s** (`GEOFUSION_AVIATION_POLL_S`, minimum 8 s; 30 s while on OpenSky); the host allow-list enforces ≥ 2 s between adsb.lol requests and ≥ 1.1 s between adsb.fi requests. |
| Sharing | Regions are keyed by snapped centre+radius. **Any number of browser sessions viewing the same region cost one provider request per interval** (browser e2e: 3 sessions for 32 s → ≈ 4 provider calls; unshared 4-s polling would need ≈ 24). A region is polled only while some browser asked for it in the last 45 s; at most 6 regions are active; idle regions are kept 10 min (labelled by age) then dropped. |
| Rate limits | The HTTP layer exposes `x-ratelimit-*` / `retry-after` headers; they are shown on the status endpoint. **HTTP 429 pauses that provider for every region** — until the reported reset when it is a daily allowance (persisted across restarts so a restarted server does not spend a request rediscovering it), otherwise 60 s doubling to 300 s; other failures pause a provider 10 s doubling to 120 s. Provider calls are never retried inside a request (a retry would count against the quota). Success-response header counters are recorded but not acted on (their per-policy semantics are undocumented); only an actual 429 pauses a provider. |
| Failover | Next provider in the chain is used immediately; the status chip shows e.g. "adsb.fi (fallback)" with the attribution and a warning naming why ("adsb.lol unavailable (… 429 — paused 4728 s)"). When the primary recovers it is used again. |
| Lookups (search) | adsb.lol `/v2/hex|callsign|reg/…`, then adsb.fi `/v2/hex|callsign|registration/…` when adsb.lol is paused; cached 10 s. |
| Observation time | `now − seen_pos` from the provider's own clock (the aircraft's position age) — not the time we fetched. |
| Not used | airplanes.live and adsb.one (HTTP 403 without registration), any paid or key-gated provider. |

## 3. Enrichment sources (all free; cached locally in `data/cache/aviation/ref.sqlite`, rebuilt after 14 days)
| Data | Source | Licence | Notes |
|---|---|---|---|
| Airports (names, ICAO/IATA, coordinates) | **OurAirports** `airports.csv` (72,684 rows) | Public domain | closed airports excluded |
| ICAO24 → registration, type, description, year, registered owner | **wiedehopf/tar1090-db** `aircraft.csv.gz` (622,506 rows) | **No licence stated in the repository** (community data, Mictronics lineage). Cached locally, never committed or redistributed by this project. | Please review before any public deployment. |
| Airlines (callsign prefix → name, IATA), ICAO24 address-block → country, ICAO type → manufacturer/model, **published airline routes** | **vradarserver/standing-data** | **CC0 1.0** | Routes are schedule-style community data. |
| Live telemetry & receiver-reported registration/type | adsb.lol | ODbL 1.0 | |

Considered and **not** integrated: adsb.lol `/api/0/route` (10 requests/min limit — measured HTTP 429; it is derived from the same standing-data); hexdb.io (free but terms not verified); OpenSky aircraft database (terms not verified); airline **logos** (trademarks; no free licensed source) → the panel says so; FlightAware / FlightRadar24 / AviationStack / AeroDataBox (paid; excluded by requirement).

## 4. What is reliably available vs. not (live sample, 227 aircraft over Virginia/North Carolina; 120 airline/GA flights enriched)
| Detail | Availability | Basis shown in the panel |
|---|---|---|
| Position, altitude, ground speed, heading/track, observation time | ~100 % / 100 % / 99 % / ≥ 95 % | ADS-B as received |
| Vertical rate | 76 % | ADS-B |
| Squawk | 95 % | transponder code as broadcast; **no intent or emergency is inferred** (emergency flag shown only if broadcast) |
| Callsign | 98 % | broadcast |
| Registration · ICAO type | 98–99 % | receiver feed, else tar1090-db |
| Registered owner | 90 % | tar1090-db — can be a lessor or stale |
| Year built | 91 % | tar1090-db |
| Registration country | 100 % | ICAO24 address block (issuing state) |
| Airline name / flight number (IATA) | 68 % / 59 % | callsign prefix → standing-data (GA callsigns have none; the flight number is *derived* from the callsign and may differ from the commercial number) |
| Manufacturer / unique model | 68 % / 14 % | ICAO type → standing-data list; an ICAO type covers variants, so a model is shown only if unique, otherwise the candidate variants (the tar1090 description, e.g. "BOEING 737 MAX 8", is shown separately) |
| **Published route** | 52 % of sampled flights | standing-data, labelled **"Published route (not confirmed for this flight)"**; position + heading are compared with each leg (geometric check only; 23 % of flights matched a published leg) |
| **Observed departure/arrival** | only when this app itself saw the aircraft on the ground (≤ 300 ft and ≤ 80 kt) within 5 km of an airport at the start/end of the retained trail (38 % in the sample) | stated verbatim in the panel |
| Verified origin/destination, scheduled/estimated times, delays, gate/terminal | **Not available** — no reliable free source is integrated; the UI says so | — |
| Airline logo | **Not available** | licensing |

Integrity rules implemented in code and covered by tests: origin/destination are never inferred from heading; a published route is never presented as confirmation; unknown fields are `null` → "Not available"; every enrichment block carries its source, licence and the local reference-data build time; the lookup time is recorded.

## 5. Performance (Mac mini M4 class, this machine, headless Chromium with software WebGL)
| Metric | Measured |
|---|---|
| Browser frame update cost (≈ 640–710 aircraft in the store, wide view) | median 0.3 ms, p95 0.5–0.8 ms |
| Same with +1,500 extra markers (clearly-labelled synthetic stress, rendering only) | median 0.7–1.2 ms, p95 1.1–2.1 ms |
| Browser → GeoFusion requests | ≈ 1 per 4 s per session (payload ≈ 60–120 KB for 300–700 aircraft, or a few hundred bytes when unchanged) |
| Provider requests | ≈ 1 per 10 s per active region, shared by all sessions |
| API process | ≈ 140 MB RSS, ≈ 2 % CPU while serving the hub |
| Disk | reference DB 64 MB; retained observations ≈ 90 k rows after ~1 h of testing (≈ 15 MB) |

## 6. Analyze Flight
`POST /api/aviation/analyze {hex, window_min: 15|30|60, overlays}` runs the **same closed-schema tool executor** as the featured workflows: `load_dataset(flight_track)` → `load_dataset(nws_alerts_live)` → `filter` (drops test products) → **`intersect_valid`** (new tool: point-in-polygon where each observation is tested only against alerts in force **at that observation's own time**). Then the optional local-model narrative (Ollama `gemma4:e4b`) may cite only the computed results. The execution is stored and opens in the normal results workspace (map, metrics, evidence, methods, sources) with the **AI Execution Trace**, which for this origin shows: you started the analysis (fixed plan); aircraft, retained observation count, window and sources; weather layer evaluated (NWS) with state/time; display-only overlays selected; tools executed with durations; narrative status/model; attribution.

Kept separate on screen and in the data: *observed positions* (aircraft layer), *weather products* (alert polygons, current NWS), *spatial intersections* (red observations, table) and *interpretation* (narrative, limitations). Limitations printed with every analysis: an observation inside a polygon is **not** evidence the aircraft experienced hazardous weather (alerts are forecast/analysis products, many surface-only, no vertical extent); positions between observations are unknown; radar/satellite overlays were not used in any calculation.

## 7. API (all on 127.0.0.1:8850; inputs validated; no credentials)
`GET /api/aviation/live?bbox&client&since&force` · `/status` · `/search?q` · `/aircraft/{hex}` · `/position/{hex}` · `/trail/{hex}?minutes` · `/replay?bbox&minutes` · `POST /config {retention_min}` · `POST /reference/warm` · `POST /analyze`.

## 8. Limitations
* **adsb.lol's free tier allows 500 requests/day**, so continuous 10-s tracking cannot stay on adsb.lol for more than ≈ 83 minutes per day; the hub then continues on adsb.fi (personal, non-commercial terms — fine for this single-user demo, to be reviewed before any public deployment) or OpenSky. Success-header semantics were not verifiable while adsb.lol was exhausted.
* ADS-B data are volunteer coverage: no global completeness, gaps over oceans/low altitude, MLAT/TIS-B positions are flagged; **absence of an aircraft is not evidence it is not flying**.
* Display lags the newest observation by about one observation interval (that is the price of animating only between real observations).
* The first minutes after opening the app have short trails: history exists only from when this app (any session) first saw the aircraft in a polled region.
* Published routes can be outdated or multi-leg; "position consistent with leg" is a geometric coincidence check.
* tar1090-db licence is unstated; OpenSky anonymous terms are research/non-commercial; both are used locally for a single-user demo.
* A 250 nm provider radius means very wide views show only the central circle (flagged in the UI).
* No airline logos, no scheduled/estimated times, no verified routes.
* Browser tests hit the real provider; counts vary run to run. Deterministic tests use recorded real responses (`backend/tests/fixtures/adsblol_point_real.json`, `.../aviation_ref/`).
