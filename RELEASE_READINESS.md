# RELEASE_READINESS.md — demonstration-quality review (2026-10-20)

Scope: review + low-risk fixes only; no new major features; Hub/PhotoVault apps untouched. Evidence: manual browser walk of all eight cards (in-app browser + headless Chromium at 1440×900 and 1280×720, `docs/screenshots/review/`, probe data `logs/review-probe.json`), API/preflight runs, live-provider probes, code review.

## Verdict
**Presentation-ready for an offline-fixture demo, with the fixes below applied.** No data-integrity or security blockers found. One demo-breaking defect (intermittent blank basemap) was found and fixed. Two things can still embarrass a live demo if not prepared: a ~24 s *Refresh live* on the aviation card, and a cold local model (mitigated).

## 1. Card-by-card verification (all eight run, no console/page errors, no failed API calls at either viewport)

| Card | Real function | Data state shown | Time to metrics / narrative | Notes |
|---|---|---|---|---|
| Aviation + Weather | real point-in-polygon of 637 ADS-B positions vs 57 valid NWS alerts | **Cached** (captured 2026-10-20 00:56 UTC; now ≈19 h old) | 1.9 s / +1.4 s | fixed: "right now" wording, "Test Message" alerts counted, cruise-altitude noise, rings hidden by clustering. *Refresh live* verified (12–24 s). |
| Maritime | real AIS×SMW space-time join, density, 2-port comparison, replay | **Historical** (2023-09-10) | 0.5–1.1 s / +2.9 s | LA port has 0 warnings (real empty result, stated) |
| Wildfire | real buffer/area-weighted exposure with bounds | **Cached** 24 h FIRMS | 0.5 s / +2.4 s | *Refresh live* verified (2.1 s) |
| Earthquake | real ShakeMap/tract/hospital analysis | **Historical** 2014 | 1.6 s / +3.9 s | |
| Population | real aggregation | **Historical** 2020/SVI 2022 | 0.2 s / +3.4–6.4 s | |
| Electoral | real geometry/alignment checks | **Historical**; results **Unavailable** | 0.2 s / +3.4–5.4 s | duplicate warning removed |
| Infrastructure | real flood/tract/hospital screening | **Historical**; broadband/energy **Unavailable** | 2.1 s (was 3.9) / +2.9–5.4 s | speed-up verified numerically identical |
| Computer Vision | real YOLOX on a public-domain image | **Historical** sample | 0.3 s / +7.9 s | works well on the default harbour image |
Also exercised manually/automatically: Modify Query → rerun, Save As, Saved Queries (create/duplicate/protected/run/delete), Investigate → case (graph, map sync, timeline, notes), report export (HTML opens; print-to-PDF = 4 clean pages, `docs/screenshots/review/report-wildfire.pdf`).
Nothing in the demo is synthetic. "Synthetic" data: none. Cached: aviation, wildfire snapshots. Historical: everything else. Unavailable: election results, broadband/energy, live AIS, nowCOAST.

## 2. Priority list

### Critical (fixed in this pass)
1. **Intermittent blank basemap / 500 on `/api/basemap/*`**: Next's proxy reset keep-alive connections that uvicorn closed after 5 s (`ECONNRESET`, 20 occurrences in `logs/ui.log`). Fix: `--timeout-keep-alive 120` in `scripts/start.sh` (restart applied).
2. **Misleading framing of cached data**: question said "right now/today's"; timeline said "Snapshot taken 19 h ago" even for static census data; no staleness warning. Fixed: honest question wording, per-state timeline text, a prominent "Cached snapshot from N h ago — describes that moment, not now" banner.
3. **Aviation insight was weak and partly wrong**: NWS "Test Message" alerts counted as weather; most "hits" were jets at 35,000 ft under marine Gale Warnings. Fixed: Test Messages excluded, new metric "below 10,000 ft" (22), table sorted lowest-first, hit rings visible, clustering off in the scenario. (Numbers changed: 65→63 hits, 58→57 alerts; docs and independent-verification test updated.)

### Recommended (fixed unless marked)
4. Map first-paint can lag in embedded/occluded browsers → repaint nudges added. *Fixed.*
5. Layer panel covered the map and collided with search/basemap toggles at ≤1280 px → search moved top-left, panel below it and **collapsed by default under 1500 px**, fit padding adapts. *Fixed.*
6. Warning banners pushed real results below the fold (electoral had a duplicate) → banners now follow the metrics; duplicate removed. *Fixed.*
7. Cold local model made the first narrative ≈16 s → model warmed at API start, `keep_alive` 20 min, `scripts/preflight.sh` (checks health, runs all 8 cards, warms the model; `--live` warms provider caches). *Fixed.*
8. Live aviation refresh covered only a 250 nm circle (truncation warning) → now uses the same four tiles as the snapshot; takes ≈12–24 s because adsb.lol must be called ≥1.1 s apart (**run preflight `--live` once before presenting; tell the audience it is a live pull**). *Fixed; latency remains.*
9. Top-bar text "13 live providers seen today" was confusing (counted test traffic) → "N live feeds reached in the last 24 h". *Fixed.*
10. **Not fixed — AI role is hard to see.** Cards list "AI capabilities" but the local model only plans (Ask) and narrates; on card runs the visitor can't see *what the AI decided*. Recommend an "AI trace" strip (routing → validated plan → tool results → narrative checks) in the results panel; fits naturally into the planned homepage/UI work.
11. **Not fixed — first-viewport density**: Discovery cards are ~480 px tall so only ~1.5 rows show at 900 px, and the hero copy competes with the Ask box. Recommend a shorter card (hide Outputs/Sources behind "details") — a design change, left for the UI transformation.
12. Narrative cites evidence ids that exist but may not be the semantically right one; keep the "verify against evidence" label (already shown).
13. NL "Ask" tail latency 18–40 s when the model is busy or cold (planner + run + narrative). Warm-up helps; avoid asking during other heavy Ollama use.

### Optional enhancements
- nowCOAST overlays (feasible — §4), CV model upgrade (§3), a timeline/replay for radar (nowCOAST WMS is time-enabled ≈8 h back).
- Pre-rendered offline basemap labels (none today: no glyph server) so place names appear on the map.
- Pin map "Reset view" in the workspace; keyboard-accessible table of map features.
- Report header: human-readable region instead of raw bbox numbers; "data captured" line.
- Persisted API key entry UI for AISStream (today: secrets file by design).

## 3. Computer-vision failures and model recommendations (no model replaced)
Observed (`MODEL_INVENTORY.md`): overhead airport apron → nothing; overhead viaduct → "train"; vintage ground traffic → "train"; good on harbour boats and side-on aircraft. Root cause: COCO ground-level training distribution.

Candidates for a **comparative test** (not adopted; licences must be verified before use, several searches were inconclusive):
| Option | Why | Licence caution |
|---|---|---|
| **Oriented-box detectors trained on DOTA** (e.g. Ultralytics YOLO11-OBB, MMRotate models) | purpose-built for aerial planes/ships/vehicles | Ultralytics is **AGPL-3.0** (the reason YOLOX was chosen) — acceptable only if you accept copyleft; DOTA imagery is generally described as non-commercial/academic (**unverified** — check dataset terms). MMRotate code is Apache-2.0 but weights inherit dataset terms. |
| **SAHI sliced inference** around the *existing* YOLOX | helps small objects without a new model | MIT (from memory — verify); still COCO-trained, so classes stay wrong for overhead views |
| **Allen AI Satlas** aerial/Sentinel models | open, remote-sensing-specific | repository/weights reported Apache-2.0 on a TorchGeo mirror ([HF](https://www.huggingface.co/torchgeo/satlas/tree/main)); confirm model-card/data terms; vessel/aircraft detection heads need checking |
| xView-trained models | broad aerial classes | xView is CC BY-NC-SA-type licensing per [discussion](https://forums.fast.ai/t/interesting-challenge-project-xview2/58725) — non-commercial; verify at the source |
Test plan: the six bundled public-domain images + 20 more PD aerial tiles (USGS NAIP/NASA), score precision/recall by class at fixed thresholds, latency/RAM on this Mac, then compare against YOLOX; adopt only if licence-clean and measurably better. Until then keep the current honest caveats.

## 4. NOAA nowCOAST feasibility — **feasible, low effort (≈½ day), recommend**
Probed 2026-10-20: `https://nowcoast.noaa.gov/geoserver/ows` WMS 1.1.1 answers GetCapabilities (233 KB, 64 layers) and GetMap in 0.17–0.41 s; capabilities declare `AccessConstraints: NONE`, `Fees: NONE`; layers are **time-enabled** (radar ≈8 h of ~4-min frames, GOES imagery 5-min). Verified GetMap for: CONUS base-reflectivity mosaic, GOES visible, lightning strike density, tropical-cyclone cone of uncertainty, GFS sea-surface temperature. Also: tropical-cyclone watches/warnings, storm surge inundation, Chesapeake/Delaware bay currents, BlueTopo bathymetry.
Integration = add a WMS raster source (same pattern as the NCEP overlay already in `MapView`), a layer picker, frame time from GetCapabilities (pattern in `/api/radar/info`), host already-style allow-listing (`nowcoast.noaa.gov` is not yet in `ALLOWED_HOSTS`; only needed for server-side capabilities calls). Caveats: imagery is display-only (never used in calculations), tiles can lag, REST catalogue endpoint returned non-JSON in my probe (use WMS). Terms: no constraints declared; the search found no separate terms page — confirm at nowcoast.noaa.gov/help ([overview](https://gisresources.com/nowcoast-a-web-mapping-portal-to-real-time-coastal-observations-forecasts-and-warnings)).

## 5. Live AIS readiness — **ready for a key with no architecture change**
Verified by test (`test_ais_key_readiness_end_to_end_via_api_with_secrets_file`): put `{"AISSTREAM_API_KEY": "…"}` in `data/runtime/secrets.json` (read on every call — **no restart**) → Sources page flips to key *ok* (key never echoed) → Live Map/Maritime page AIS layer streams a bounded window, reconnects with backoff, joins static data, labels destination as self-reported, flags incompleteness → Investigate works from it. Also verified: no-key path says so honestly; oversize viewport refused.
Residual risks (cannot be removed without a real key): (a) message field names were implemented from AISStream's documented schema and tested against a fake server only; (b) the viewport must be ≤60 000 km² (zoom in); (c) free tier has no SLA. First real-key run: open Maritime → Live Map → enable AIS at zoom ≥ 8 over Hampton Roads.

## 6. Design-system consistency — **confirmed**
`design.spec.ts` (token parity against the Hub's `oracle.css` and PhotoVault `tokens.css`, no shadows/glass, radii 6/12/16, Inter, weights 400/500, AA contrast) and `a11y.spec.ts` (axe A/AA, 0 serious) pass; screenshots reviewed side-by-side. No drift introduced by this pass. Known extension points documented in `DESIGN_SYSTEM_ALIGNMENT.md`.

## 7. Performance / security / usability / reliability risks for a live demo
| Risk | Level | Status |
|---|---|---|
| Proxy keep-alive resets → blank basemap | high | **fixed** |
| *Refresh live* aviation 12–24 s; fresh machine would also resolve NWS zone geometry (up to ~2 min first time) | medium | mitigated by `preflight.sh --live`; tell audience |
| Cold/busy Ollama → slow narrative/Ask | medium | warm-up + keep-alive; avoid concurrent heavy Ollama use |
| Software-GL/embedded browsers show a blank map for a few seconds | low | repaint nudges; use a normal Chrome/Safari for the demo |
| Infrastructure card 2 s, narrative +3–5 s | low | faster by ~47 % |
| API RSS ≈500 MB, disk 37 GB free (91 % full volume) | low | monitor; `rm -rf data/cache/http` frees ≈300 MB |
| No auth (loopback only); e2e suite writes to the real DB | low | documented in `SECURITY.md` |
| Wi-Fi/provider outages during *live* features | low | honest *Unavailable* states, cached fallback |
Security re-check this pass: listeners 127.0.0.1 only; Origin/Host guards and SSRF allow-list tests pass; no new egress hosts added.

## 8. Requires your action
1. **Before presenting**: `./scripts/start.sh && ./scripts/preflight.sh --live` (network on); use a real browser, 1440 px+ wide.
2. Decide whether to keep showing cached data as-is or capture a **fresh snapshot** right before a demo (`build_packs.py hamptonroads wildfire` would refresh the cached fixtures — it overwrites the dated snapshot; say if you want that).
3. Provide the items already listed as yours: AISStream key, airplanes.live registration, MEDSL files (election results), optional FCC/EIA/Census keys.
4. Approve (or not) the CV comparative test (needs downloading candidate weights/datasets and licence review).
5. Approve nowCOAST integration if wanted before the homepage work.

## 9. Verification after fixes
Backend 91 tests pass (added AIS key-readiness test). Browser suite: all cards, workflows, live-ops, a11y, design pass after adapting two tests to the collapsed layer panel (the NL-ask test is latency-sensitive and flaked once, passing on rerun). Review probe: 16/16 card×viewport runs clean.

## 10. Release 1.1 status (2026-10-20)
Items from this review that Release 1.1 closed: §4 nowCOAST — **integrated** (6 curated layers, Aviation/Maritime/Live Map); §3 CV candidates — **evaluated, YOLOX retained** (`CV_MODEL_EVALUATION.md`; the "unverified" licence notes above are now checked: DOTA-derived weights carry academic-only dataset risk, VisDrone weights are CC BY-NC-SA, Ultralytics is AGPL-3.0, SAHI-style tiling is licence-clean but trades 39 false positives for recall). New: AI Execution Trace panel, compact dashboard (6 cards above the fold at 1440×900 and 1280×800). Still requires your action: AISStream key, airplanes.live registration, MEDSL files (unchanged).

