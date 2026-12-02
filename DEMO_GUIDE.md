# DEMO_GUIDE.md

Start: `./scripts/start.sh` → open **http://127.0.0.1:8851**. Numbers below are what the **shipped fixtures** produce (deterministic; verified in `backend/tests/test_verification.py` against independent GeoPandas/pyproj/pandas calculations). *Live refresh* will naturally differ. Screenshots: `docs/screenshots/demo-*.png`.

**What a visitor sees in 30 seconds:** dark teal command centre → big **Ask GeoFusion** box → eight cards, each with plain-English question, geography, sources, outputs, **AI capabilities demonstrated** chips and a Live/Cached/Historical badge → press **Run Demo** → map + right-hand panel with metrics, a sourced AI explanation, tables, charts, and Modify / Investigate / Save As / Export Report / Back.

Vocabulary used in every card: **Cached** = a real observation captured earlier (age shown) · **Historical** = a real past event/dataset with an as-of date · **Live** = fetched within its freshness window · **Unavailable** = a source or model is missing (never shown as "none").

---

## 10-minute guided demonstration (recommended order)

| min | Do | Say / point out |
|---|---|---|
| 0:00 | Discovery. Dismiss/skim the tour. Point at the mode badge ("offline fixtures"), feed health, "Local AI: gemma4:e4b". | "Everything here runs on this Mac. No cloud AI, no paid feeds." |
| 0:45 | **Card 1 Aviation + Weather → Run Demo** | see below |
| 2:15 | **Card 4 Earthquake + Infrastructure**; click a hospital row → **Investigate** | see Investigation Workspace |
| 5:30 | **Card 3 Wildfire** → *Modify Query*: buffer 5 → 12 km → *Run with these values* → *Save As* | reproducible, parameterised, saved |
| 6:45 | Type in Ask: "Compare flood exposure in Norfolk and Virginia Beach" | planner picks an approved analysis; shows routing + parameters |
| 7:30 | **Card 6 Electoral** | explicit *Unavailable* instead of invented results |
| 8:15 | **Card 2 Maritime** → press Play | genuine historical replay |
| 9:00 | **Computer Vision** → sample "aircraft on ground" vs "airport apron" | honest success and honest failure |
| 9:40 | **Export Report** → open → Print / Save as PDF | one self-contained briefing |

---

## Card walkthroughs

### 1 · Aviation + Weather  — *live ingestion · geospatial intersection · temporal filtering · AI synthesis*
1. Run Demo. Badge **Cached snapshot** (captured 2026-10-20 ~00:56 UTC; every aircraft has its own position age).
2. Metrics: **645** aircraft positions → **637** after altitude/age filters; **57** NWS alerts valid at the snapshot time (NWS "Test Message" products and 22 expired/not-yet-effective alerts excluded); **63 aircraft (9.9 %)** inside a valid alert polygon, **22 of them below 10,000 ft** (the ones surface weather can plausibly matter to). Pink rings mark them on the map; the table lists lowest altitude first.
3. Open the layers box: alert polygons coloured by severity (forecast products, noted), aircraft arrows rotated to reported track, clusters at low zoom (click to zoom). Table lists callsign, type, altitude, alert, alert end.
4. Click **E3** under "Aircraft inside a warning polygon" → Evidence tab shows the claim, source, retrieval time; **C1** shows the point-in-polygon method and parameters.
5. *Modify Query*: min altitude 20,000 ft → rerun: counts drop. *Refresh live* (needs network): re-fetches adsb.lol + NWS; if a feed is down you get a banner and the cached snapshot, never an empty sky.
6. Caveats to say aloud: an aircraft in a surface-hazard polygon is not necessarily affected; ADS-B coverage is volunteer-based; alerts without geometry are excluded and counted.

### 2 · Maritime + Marine Weather — *streaming data (historical replay) · multi-source fusion · spatial correlation*
1. Badge **Historical** — fixed day **2023-09-10** (13 Special Marine Warnings by NWS Wakefield over Chesapeake Bay, 653 vessels in AIS, NDBC buoys).
2. Metrics: **13** warnings · **653** vessels · **77** vessels reported inside a warning during its validity (13 of them moving >0.5 kt).
3. Table: warnings with vessel counts; second table: NDBC stations ≤50 km — peak gust/wind **measured** during each window (e.g. LWTV2 10.9 kt gust, 09:56Z warning). Chart: wind/gust with warning windows shaded.
4. Press **Play** (bottom): vessels move at their *last reported* positions (no interpolation; >15 min stale disappear). Explain why replay is available here and **disabled** in cached scenarios.
5. *Modify Query* → **Port study area = losangeles**: no Special Marine Warnings were archived there that day (a real empty result, stated), but the **traffic-density layer** and the **port comparison table** appear (Norfolk 653 vessels vs LA/Long Beach 931; busiest ~2 km cell 3,887 vs 12,783 reports) and replay shows the 300 busiest vessels. Density = AIS-visible presence, not throughput.
6. Point out: live AIS needs the user's free AISStream key (not set) → honest historical fallback; the **Maritime** page's Live Map has an AIS layer that says so.

### 3 · Wildfire + Population Exposure — *spatial joins · exposure estimation · uncertainty-aware briefing*
1. Badge **Cached snapshot** (FIRMS 24 h, region auto-chosen: northern California).
2. **74** thermal detections (1,414 MW total FRP). 5 km buffers cover **2,062 km²**; **≈124,418 people** in overlapped tracts (area-weighted) with an honest range **57,543 – 262,925**; high-vulnerability (SVI ≥ 0.75) ≈ **37,008** (13,604–78,476); **2** CMS hospitals inside the buffer.
3. Stress the uncertainty: bounds shown on the metric card; "whole tracts touching" upper bound labelled as overstated; detections ≠ fire perimeters.
4. Tables: top contributing tracts with fraction-in-buffer; nearest hospital to the highest-FRP detections.
5. *Modify Query* → buffer 12 km → rerun → *Save As* "Fire 12 km" → open **Saved Queries** → Run / Duplicate / Edit; note the featured queries are lock-protected.

### 4 · Earthquake + Infrastructure — *proximity analysis · buffer analysis · evidence-backed reporting*
1. Badge **Historical** — USGS **M6.02 South Napa, 2014-08-24**, depth 11.12 km; 154 catalogued events in 7 days.
2. USGS **ShakeMap MMI contours** (modelled): people in tracts inside MMI ≥ 6 **215,097**; ≥ 6.5 **132,130**; ≥ 7 **80,933** (ranges shown); hospitals per zone; distance rings 10/25/50 km.
3. Nearest hospitals to the epicentre (DEPT OF STATE HOSPITALS – NAPA 7.06 km, Kaiser Vallejo 11.17 km, Sutter Solano 11.32 km).
4. Limitations to say: 2020 population vs a 2014 event; hospitals are CMS listings geocoded from addresses (some missing); no damage assessment.

### 5 · Population Insights — *natural-language queries · statistics · geographic aggregation*
1. Default 7 localities: **1,462,531** people (2020 census). Densest: **Norfolk 1,725/km²**; Norfolk vs Virginia Beach density ratio **2.38×**; highest mean SVI percentile: Newport News.
2. Choropleth switch (density / SVI / % 65+) via *Modify Query*. Click a table row → the locality's most populous tract is selected.
3. Resolution talk-track: *census tracts*, 2020 decennial counts (not ACS), ACS percentages carry margins of error; density uses land area.
4. Ask: "Compare Norfolk and Virginia Beach population density" — see the routing line.

### 6 · Electoral Geography — *boundary alignment · temporal comparison (when results exist) · visualization*
1. **510** 2020 voting districts (VTDs) with P.L. 94-171 population (**1,923,109**), 11 congressional districts (118th), counties.
2. Alignment checks: **468/510** VTDs nest in the expected county (0 conflicts; 42 representative points fall over water outside the shoreline-clipped county polygons); **25** VTDs are split by the 2022 district lines (VTDs predate Virginia's 2021 redistricting).
3. **Results: Unavailable** — banner explains the Harvard Dataverse guestbook and where to drop files. No results are invented; no individual-level data.

### 7 · Infrastructure Resilience — *multi-layer geographic risk screening · two-area comparison*
1. **Historical** FEMA NFHL effective flood zones (SFHA, 9,173 polygons incl. 0.2 %), tracts + SVI, hospitals, airports.
2. Norfolk: **57,462** people inside the SFHA (**24.1 %** of 238,005; high-SVI tracts 15,888); Virginia Beach: **87,231** (**19.0 %** of 459,470; 97 % data coverage). Ranges are deliberately wide (tract-level bounds).
3. 15 Virginia federal declarations since 2015 (chart). Broadband/energy: **Unavailable** (needs free keys).

### 8 · Computer Vision — *local computer vision · image understanding · reporting*
1. Run the scenario (harbour image): **4 boats** at conf 0.35, annotated image + JSON, inference ≈ 40–180 ms. 
2. `Computer Vision` page → upload a JPEG/PNG (≤12 MB) or use samples: **"aircraft on ground (ground-level)"** → airplane ×2, person ×2; **"airport apron"** (overhead) → *nothing* with an explicit "absence ≠ evidence" note; viaduct → "train" mislabel (call it out).
3. *Describe with local VLM* — separate, labelled text. EXIF GPS shown only if present; otherwise "not geolocated".

---

## Investigation Workspace  — *graph investigation · data fusion · reporting*
1. From Card 4 click a hospital row (e.g. DEPT OF STATE HOSPITALS – NAPA) → **Investigate**.
2. Case opens: map of entities (hospital, tract, aftershocks…), relationship **graph** (19 edges), tabs for relationships, evidence timeline, evidence, notes & bookmarks, AI hypotheses.
3. Click a graph node → the map flies to it and its detail card appears (source, observed time, record link). Click a map point → the node highlights. Click an edge → **method, parameters and result** (e.g. `within_distance`, `distance_km: 4.9`, radius 25 km, evidence ids).
4. *Propose hypotheses* → AI suggestions appear in a separate list; they cannot become edges. Add an analyst edge → it is drawn dashed pink and labelled "analyst".
5. Write notes → **Export report** (relationships + derivations + notes) → reopen later from **Investigations**.
6. From the **Live Map**: select any aircraft/quake/alert/buoy → **Investigate** (evidence is rebuilt from the server-held provider fetch).

## Offline and outage demonstrations
* **Offline**: stop Wi-Fi (or run with no network) → all eight cards still run (tested with the HTTP layer forced down: `test_all_eight_cards_work_with_the_network_completely_down`). Ollama is local, so narratives still work.
* **Source outage**: on **Live Map**, a failing layer shows *Unavailable … missing markers do not mean nothing is there*; *Refresh live* on Card 1 falls back to the cached snapshot with a warning. (Browser test: `live map: source outage is shown as unavailable`.)
* **Local AI missing**: stop Ollama → top bar says "Local AI: offline"; results, tables, charts and reports still work; the AI block says it is unavailable.

## Release 1.1 additions to the demonstration
* **Dashboard**: six cards are visible without scrolling at 1440×900 / 1280×800; each keeps title, short description, data status, AI-capability chips and **Run Demo**.
* **nowCOAST overlays** (Aviation, Maritime, Live Map): open the layer box → *NOAA nowCOAST* → tick Radar / Satellite IR / Visible / Warnings / Lightning (Maritime also SST). Drag **frame** to step back through available timestamps; **opacity** adjusts transparency. Say aloud: it is *current* NOAA imagery, so on the cached Aviation snapshot and the historical 2023-09-10 Maritime scenario the panel shows a mismatch note; it is context only, never used in numbers. Offline → "unavailable".
* **AI Execution Trace** (collapsed panel above the narrative): open it on a featured card to show "Fixed configuration vs Local AI decisions: none for workflow selection"; then Ask "Compare population density in Norfolk and Virginia Beach" and open the trace to show the model's chosen workflow, rationale and the *validated* parameters, followed by the deterministic tools, durations and result counts. Point out that it records real events only and no model reasoning.
* **CV**: still YOLOX-s; if asked about better aerial models, `CV_MODEL_EVALUATION.md` has the licence-checked comparison.

## Live Aviation demonstration (2–3 minutes)
1. Discovery → **Live Aviation** (or sidebar). Point at the status chip (LIVE · adsb.lol · "Updated N s ago · data age · polls every 10 s"). Say: *one server poll feeds every browser tab; nothing here is simulated.*
2. Wait ~10 s: aircraft glide to their newly **reported** positions (no extrapolation). Zoom in; pan; try the city presets.
3. Click an airline flight: identity (callsign, airline, registration, ICAO24), route (**published, unverified** vs **observed**), aircraft (manufacturer/type/category/country), live telemetry. Point at "Not available" rows — *logos and scheduled times are deliberately absent.*
4. **Follow aircraft**; set the trail to 15/30/60 min (the trail builds from what the app has actually observed; dashed gaps mean lost signal).
5. Search a callsign / tail number / ICAO24; open **Filters** (altitude, speed, category, freshness).
6. **Layers & weather**: NWS alerts and nowCOAST radar/satellite under the aircraft.
7. **Analyze Flight** (15/30/60 min) → results workspace: observed track × current NWS alerts (time-matched), limitations ("inside a polygon ≠ experienced hazardous weather"), narrative, and the **AI Execution Trace** (user-started fixed plan, observations used, tools run, model used).
8. Resilience: *Pause/Resume*, *Replay 15 min* (retained observations only). If adsb.lol is down the chip turns STALE/OFFLINE or shows "OpenSky (fallback)".

