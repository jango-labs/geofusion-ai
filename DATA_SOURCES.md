# DATA_SOURCES.md

Status column = what was **verified on 2026-10-19/20 from this Mac** (HTTP probe and, where noted, an end-to-end run in the app). "Pack" = a bundled, dated fixture in `data/packs/` built from that source. Provider terms can change; nothing here is assumed to stay free.

## 1. Live-capable providers (adapters in `backend/geofusion/adapters/`)

| Source (adapter id) | Exact URL | Licence / terms | Credentials | Cadence | Coverage | Status |
|---|---|---|---|---|---|---|
| NWS alerts (`nws_alerts`) | `https://api.weather.gov/alerts/active` (+ `/zones/*` geometry) | US Gov, public domain; NWS asks for a descriptive User-Agent and modest polling | none | event-driven; app caches 120 s, zones 30 d | US + marine zones; alerts without polygon geometry are resolved via NWS zone geometry (flagged) or excluded and counted | ✅ live, tested e2e |
| USGS earthquakes (`usgs_earthquakes`) | `https://earthquake.usgs.gov/fdsnws/event/1/query` | US Gov, public domain | none | near-real-time; cache 300 s (past windows 30 d) | global; completeness varies by magnitude | ✅ live, tested e2e |
| adsb.lol (`adsb_lol`) | `https://api.adsb.lol/v2/point/{lat}/{lon}/{nm}` | ODbL 1.0 (data); community feed, no SLA | none | ≥10 s between calls; app caches 10 s, auto-refresh 20 s | receiver coverage only; radius ≤250 nm | ✅ live, tested e2e |
| OpenSky anonymous (`opensky`) | `https://opensky-network.org/api/states/all` | research / non-commercial terms; anonymous = small credit budget, 10 s resolution | none (optional OAuth not enabled) | ≥5 s | receiver-limited | ⚠️ responds (HTTP 200); used only as fallback; not load-tested |
| airplanes.live | `https://api.airplanes.live/v2/point/…` | requires emailed registration | **registration** | — | — | ⛔ HTTP 403 "contact@airplanes.live"; **not enabled** |
| AISStream (`aisstream`) | `wss://stream.aisstream.io/v0/stream` (backend-only) | free key; beta, no SLA, terrestrial receivers | **free API key** | push stream, bounded 20 s windows | sparse offshore | ⛔ no key configured; connector built + unit-tested (disconnect/partial/sentinel handling); falls back to the historical pack |
| NDBC latest obs (`ndbc_latest`) | `https://www.ndbc.noaa.gov/data/latest_obs/latest_obs.txt` | US Gov, public domain | none | hourly or faster | buoy/C-MAN stations | ✅ live, tested e2e |
| NHC forecast cone/track (`nhc_forecast`) | zip URL advertised in `CurrentStorms.json` (`trackCone.zipFile`, e.g. `…/gis/forecast/archive/ep212026_5day_027.zip`) | US Gov, public domain | none | each advisory (3–6 h) | active storms only; **forecast** products (cone = centre-track uncertainty, not impacts) | ✅ live-verified 2026-10-20 (storm Trudy: cone, track, 3 forecast + 1 analysis point) |
| NHC (`nhc_storms`) | `https://www.nhc.noaa.gov/CurrentStorms.json` | US Gov, public domain | none | advisories every 3–6 h | Atlantic/E-Central Pacific; current analysed position only (cone/track not drawn) | ✅ responds (1 active storm 2026-10-19) |
| NASA FIRMS VIIRS (`firms_viirs`) | `https://firms.modaps.eosdis.nasa.gov/data/active_fire/suomi-npp-viirs-c2/csv/SUOMI_VIIRS_C2_USA_contiguous_and_Hawaii_24h.csv` | NASA open data, cite FIRMS | none for this file (the full API needs a free MAP_KEY — not used) | ~hourly; cache 30 min | contiguous US + Hawaii, last 24 h | ✅ live |
| OpenFEMA declarations (`openfema_declarations`) | `https://www.fema.gov/api/open/v2/DisasterDeclarationsSummaries` | US Gov, public domain | none | daily | US | ✅ (pack: Virginia since 2015) |
| NCEP radar WMS (map overlay only) | `https://opengeo.ncep.noaa.gov/geoserver/conus/conus_bref_qcd/ows` | US Gov, public domain | none | ~2 min frames; frame time read from GetCapabilities and shown in the UI | CONUS | ✅ GetMap verified; **not used in any calculation** |
| nowCOAST WMS (Release 1.1) | `https://nowcoast.noaa.gov/geoserver/ows` (WMS 1.1.1; capabilities fetched server-side, tiles by the browser) | NOAA/NOS, public domain (AccessConstraints NONE) | none | radar ~4 min, GOES 5 min; frame times from GetCapabilities, capabilities cached 5 min (stale ≤ 1 h) | CONUS/coastal | ✅ 6 curated layers (radar, GOES IR/visible, warnings, lightning, SST) with timestamps, attribution, outage + tile-failure handling; **display-only**, not all nowCOAST layers supported |

## 2. Static / archival sources (used to build the packs)

| Source | Exact URL | Licence | Credentials | Vintage | Status |
|---|---|---|---|---|---|
| Census 2020 tracts incl. `POP100`, `HU100`, `AREALAND` (`census_tigerweb_2020`) | `https://tigerweb.geo.census.gov/arcgis/rest/services/Census2020/Tracts_Blocks/MapServer/0/query` | US Gov, public domain | none | 2020 decennial (differential privacy applied) | ✅ |
| CDC/ATSDR SVI 2022 (`cdc_svi_2022`) | `https://svi.cdc.gov/Documents/Data/2022/csv/states/{State}.csv` | US Gov, public domain | none | ACS 2018–2022 5-yr, with MOE columns | ✅ (the `atsdr.cdc.gov/.../SVI_2022_US.csv` guess returned 404; svi.cdc.gov works) |
| Census Data API | `https://api.census.gov/data/…` | public | **now returns `missing_key`** (free key at api.census.gov/data/key_signup.html) | — | ⛔ not used; decennial+SVI cover the demos |
| Census Geocoder (batch) | `https://geocoding.geo.census.gov/geocoder/locations/addressbatch` | US Gov | none | current | ✅ used to place CMS hospitals (82–94 % match rates recorded per pack) |
| CMS Hospital General Information (`cms_hospitals`) | `https://data.cms.gov/provider-data/api/1/datastore/query/xubh-q36u/0` | CMS open data | none | current at retrieval; **no coordinates in source** | ✅ |
| OurAirports (`ourairports`) | `https://davidmegginson.github.io/ourairports-data/airports.csv` | Public Domain | none | current | ✅ |
| FEMA NFHL flood zones (`fema_nfhl`) | `https://hazards.fema.gov/arcgis/rest/services/public/NFHL/MapServer/28/query` | FEMA open data | none | effective maps at retrieval; unmapped communities absent | ✅ (intermittent connect errors on large paged pulls; the builder retries 5×) |
| Census cartographic boundaries 2022 (states, counties 1:20m/1:5m, 118th CD 1:5m) | `https://www2.census.gov/geo/tiger/GENZ2022/shp/` | US Gov, public domain | none | 2022 | ✅ |
| Census 2020 VTDs + P.L. 94-171 | `https://www2.census.gov/geo/tiger/TIGER2020PL/LAYER/VTD/2020/tl_2020_51_vtd20.zip`, `…/programs-surveys/decennial/2020/data/01-Redistricting_File--PL_94-171/Virginia/va2020.pl.zip` | US Gov, public domain | none | 2020 | ✅ |
| Natural Earth land 1:50m | `https://naciscdn.org/naturalearth/50m/physical/ne_50m_land.zip` | Public Domain | none | v5 | ✅ |
| NOAA/BOEM MarineCadastre AIS (`marinecadastre_ais`) | `https://coast.noaa.gov/htdata/CMSP/AISDataHandler/2023/AIS_2023_09_10.zip` (319 MB; streamed, filtered to two port boxes, **raw file deleted**) | US Gov, public domain | none | 2023 only (2024 daily files returned 404) | ✅ |
| NWS Special Marine Warnings archive (`iem_vtec_archive`) | `https://mesonet.agron.iastate.edu/cgi-bin/request/gis/watchwarn.py` | Iowa Environmental Mesonet; underlying NWS products public domain | none | 2023-09-10 AKQ | ✅ |
| NDBC historical standard met | `https://www.ndbc.noaa.gov/data/historical/stdmet/{station}h2023.txt.gz` | US Gov, public domain | none | 2023 | ✅ (stations 44099, 44014, CHYV2, SWPV2, LWTV2, 44009) |
| USGS ShakeMap contours | event `nc72282711` product `cont_mmi.json` | US Gov, public domain | none | 2014-08-24 | ✅ |
| Wikimedia Commons (CV samples) | `https://commons.wikimedia.org/` (per-file pages in `data/packs/cv/images.json`) | Public domain / CC0 only (licence checked via API at build) | none | — | ✅ 6 images |

## 3. Manual downloads (not automated)

| File | Why manual | Status |
|---|---|---|
| MIT Election Lab *County Presidential Returns 2000-2024* (`doi:10.7910/DVN/VOQCHQ`) and *U.S. House 1976–2024* (`doi:10.7910/DVN/IG0UN2`), CC0 | Harvard Dataverse answers HTTP 400 "required Guestbook response" until a personal-details form is submitted. The app will not submit forms on your behalf. | ⛔ not loaded → the Electoral scenario states **results unavailable** (verified in tests). Place `countypres_2000-2024.tab` and `1976-2024-house.tab` in `data/inbox/`, then `build_packs.py electoral`. |
| Virginia precinct/VTD results | no free, uniformly licensed bulk source found (the state's historical-results site is a JS app) | ⛔ not provided; no VTD↔precinct crosswalk is fabricated |
| FCC National Broadband Map, EIA | free registration / API key | ⛔ not enabled; infrastructure scenario marks broadband/energy **unavailable** |

## 4. Bundled packs (as built 2026-10-20 UTC)

| File | Source id | State | As of | Records | Size |
|---|---|---|---|---|---|
| basemap/land, states, counties | naturalearth / census_cb | historical | v5 / 2022 | 1,420 / 52 / 3,222 | 2.4 MB |
| hamptonroads/snapshot_nws_alerts | nws_alerts | **cached** | 2026-10-20T00:56Z | 80 | 8.4 MB |
| hamptonroads/snapshot_aircraft | adsb_lol | **cached** | 2026-10-20T00:56Z | 645 | 0.4 MB |
| hamptonroads/snapshot_ndbc | ndbc_latest | **cached** | 2026-10-20T00:56Z | 41 | <0.1 MB |
| hamptonroads/hist_marine_warnings | iem_vtec_archive | historical | 2023-09-10 | 13 | <0.1 MB |
| hamptonroads/hist_ndbc | ndbc_historical_stdmet | historical | 2023-09-10 | 1,052 obs | 0.2 MB |
| hamptonroads/hist_ais_* (+ `_la`) | marinecadastre_ais | historical | 2023-09-10 | Norfolk 653 vessels · 111,582 pts (of 262,430 raw rows); **Los Angeles/Long Beach** 931 vessels · 160,066 pts; ~2 km density grids for both | 6 MB |
| hamptonroads/hist_marine_warnings(+`_la`) | iem_vtec_archive | historical | 2023-09-10 | Norfolk (AKQ) 13 · Los Angeles (LOX+SGX) **0 — a real empty result** | <0.1 MB |
| wildfire/firms_snapshot | firms_viirs | **cached** | 2026-10-20T01:00Z | 75 | <0.1 MB |
| wildfire/wf_tracts (+hospitals, airports) | census+svi / cms / ourairports | historical | 2020 / 2022 | 190 tracts · 10 hospitals · 5 airports | 5.9 MB |
| quake/* | usgs / shakemap / census / cms | historical | 2014-08-24 | mainshock, 154 events, 11 MMI contours, 1,484 tracts, 56 hospitals, 7 airports | 11.5 MB |
| population/* | census+svi / cms | historical | 2020 / 2022 | 544 tracts · 16 hospitals · 6 airports | 5.2 MB |
| resilience/nfhl_core, declarations_va | fema_nfhl / openfema | historical | effective maps / 2015+ | 9,173 flood polygons (SFHA + 0.2 %) · 814 declaration rows | 7.7 MB |
| electoral/* | census | historical | 2020 / 118th Congress | 510 VTDs · 11 districts · 133 counties; results `unavailable` | 1 MB |
| cv/ | wikimedia_commons | historical | n/a | 6 public-domain images | ≈15 MB |

Every file's exact source URL, licence, attribution, retrieval time and SHA-256 are in `data/packs/*/manifest.json` and are shown in the app under **Sources / Health**.

## 5. Attribution notices shown/required

* Basemap: "Natural Earth & U.S. Census Bureau (public domain)" (in-map attribution).
* adsb.lol contributors — ODbL 1.0 (shown on layers and in reports).
* NASA FIRMS / LANCE; NOAA/NWS; USGS; FEMA; CDC/ATSDR SVI 2022; CMS; BOEM & NOAA MarineCadastre.gov; OurAirports; Iowa Environmental Mesonet.
* Optional online tiles (user-selected): USGS National Map (credited), OpenStreetMap © contributors (ODbL) — light interactive use only; **no tiles are downloaded in bulk or redistributed**.

## Live Aviation additions
| Source | Endpoint | Licence | Key | Cadence / limits | Status |
|---|---|---|---|---|---|
| adsb.lol (live hub) — **free tier 500 requests/day, 60/min, 4/s (`x-ratelimit-limit` header); HTTP 429 observed** | `https://api.adsb.lol/v2/point/{lat}/{lon}/{nm}` (≤ 250 nm), `/v2/hex|reg|callsign/{x}` for search | ODbL 1.0 | none | one shared poll per region every 10 s; host min gap 2 s; a 429 pauses every region 60–300 s | ✅ live-verified |
| adsb.fi open data (second provider) | `https://opendata.adsb.fi/api/v3/lat/{lat}/lon/{lon}/dist/{nm}`; `/v2/hex|callsign|registration/{x}` | **personal, non-commercial use; cite adsb.fi + link** | none | 1 req/s public limit (429/invalid requests count toward it); used when adsb.lol is paused or exhausted | ✅ live-verified (179 aircraft) |
| OpenSky anonymous (fallback) | `https://opensky-network.org/api/states/all` | research / non-commercial | none | ≤ 1 call / region / 30 s, only when adsb.lol fails; paused 10 min after a 429 | ✅ verified (35 aircraft) |
| OurAirports | `https://davidmegginson.github.io/ourairports-data/airports.csv` | public domain | none | downloaded once, refreshed after 14 days | ✅ 72,684 airports |
| tar1090-db | `https://raw.githubusercontent.com/wiedehopf/tar1090-db/csv/aircraft.csv.gz` | **not stated in repo** | none | 8 MB, refreshed after 14 days, cached locally only | ✅ 622,506 aircraft |
| Virtual Radar Server standing-data | `raw.githubusercontent.com/vradarserver/standing-data/main/{airlines,code-blocks,countries,model-type,routes}/…` | CC0 1.0 | none | small per-letter / per-airline CSVs cached 24 h | ✅ |
New allow-listed host: `raw.githubusercontent.com`. Details and what is/isn't reliable: `LIVE_AVIATION.md`.

