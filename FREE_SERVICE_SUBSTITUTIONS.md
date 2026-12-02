# FREE_SERVICE_SUBSTITUTIONS.md

Audit of every integration the three reference apps use (or the spec lists) and what GeoFusion does instead. No paid dependency, trial, hosted backend or runtime cloud-AI call exists in this repository.

| Capability | Paid / metered dependency found in references | GeoFusion approach | Status |
|---|---|---|---|
| Map tiles / rendering | AEGIS: **Mapbox GL + Mapbox geocoder** (paid); OSIRIS/Akashic: MapLibre | **MapLibre GL** with a **bundled public-domain vector basemap** (Natural Earth + Census boundaries); optional USGS National Map / OSM raster layers the user can toggle (credited, no bulk download) | ✅ |
| Geocoding | Mapbox geocoder (AEGIS), Nominatim (OSIRIS) | **Census Geocoder (batch, free)** used offline-at-build for CMS hospitals; no public Nominatim, no autocomplete | ✅ (region search = local gazetteer of Virginia localities only — Partial, see limitations) |
| AI chat / reasoning | AEGIS: OpenAI SDK + **Valyu answers (paid)**; OSIRIS: Gemini SDK | **Local Ollama** (`gemma4:e4b`; `qwen3.5:9b` also installed) behind a planner/executor split; JSON-schema-constrained outputs; nothing it writes is executed | ✅ |
| Embeddings | — | `nomic-embed-text` is installed in Ollama; **not required** — no feature depends on embeddings | ✅ (unused) |
| Search / news | Valyu (AEGIS), GDELT/RSS | Not integrated (outside the eight scenarios); if added: official agency RSS/Atom + GDELT with terms checked | Deferred |
| Aviation | OpenSky OAuth (OSIRIS), adsb.lol (Akashic/OSIRIS), airplanes.live | **adsb.lol** primary → **OpenSky anonymous** fallback; airplanes.live disabled (needs emailed registration) | ✅ |
| Maritime | AISStream (OSIRIS/AEGIS) | Backend-only **AISStream** connector (needs the user's free key) + **NOAA/BOEM MarineCadastre** historical AIS fallback (default) | ✅ fallback / ⛔ live key |
| Weather | RainViewer (AEGIS/Akashic), Open-Meteo | **NWS API**, NDBC, NHC, USGS, FIRMS; **NCEP radar WMS** overlay (not used in analyses) | ✅ |
| Satellite imagery | Sentinel / paid imagery | **Not offered.** No satellite-tasking or imagery claims; FIRMS thermal detections only | ✅ (honest scope) |
| Demographics | Census API (key), paid demographic vendors | **TIGERweb 2020 counts + CDC SVI 2022** (keyless) | ✅ |
| Electoral | — | Census VTD/CD boundaries + P.L. 94-171 population; results via CC0 MEDSL files the user downloads | ✅ geography / ⛔ results |
| Cloud / DB | Prisma/hosted DB (Akashic), Vercel analytics (OSIRIS) | **SQLite + DuckDB + local files**; no analytics, no telemetry | ✅ |
| Notifications | — | In-app only (no push/email/SMS) | ✅ |
| Scraping / anti-bot | Akashic: `puppeteer-extra-plugin-stealth` | **Excluded** (bypassing access controls) | ✅ excluded |
| CCTV / recon / Shodan sweeps | OSIRIS | **Excluded** (surveillance/offensive; not in spec) | ✅ excluded |

Cost check (enforced by design): `grep -rE "OPENAI|ANTHROPIC|MAPBOX|VALYU|api_key" backend web/src` finds only the documented `AISSTREAM_API_KEY` lookup; all outbound hosts are in the allow-list in `backend/geofusion/http.py` (SSRF guard, tested).
