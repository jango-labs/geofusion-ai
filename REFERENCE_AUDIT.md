# REFERENCE_AUDIT.md — OSIRIS, AEGIS OSINT Map, Akashic

Audit date: 2026-10-19. Method: shallow clones (`--depth 50`) into `reference-audit/` (git-ignored, never executed, never modified); manifests, licences, source trees, upstream URLs, env vars and test files inspected directly. The three upstream apps were **not run**: each needs a Node build, several need paid or key-gated services, and running third-party code adds nothing the source inspection does not show. This is stated plainly: "implemented" below means *the source contains code that does it*, not that it was observed running.

## 1. Repository facts

| | OSIRIS | AEGIS OSINT Map | Akashic |
|---|---|---|---|
| URL | github.com/simplifaisoul/osiris | github.com/FNBIP/aegis-osint-map | github.com/CaviraOSS/Akashic |
| Branch / head | `master` @ b04f8bb (2026-10-18) | `main` @ 892baaf (2026-03-01) | `main` @ da42b3e (2026-08-19) |
| **Licence file** | **MIT** (`LICENSE`, © 2026 simplifaisoul) | **None.** `package.json` says "ISC" but no licence text ships. | **AGPL-3.0-or-later**, plus a notice that it *adapts World Monitor* (© Elie Habib, also AGPL) |
| Stack | Next.js 16, React 19, MapLibre 6.7, Tailwind 4, onnxruntime-web, Node sidecar (`intel/`) | Next.js 16, Mapbox GL, Zustand, OpenAI SDK, Valyu SDK, Nostr | Next.js 15, MapLibre 5 + deck.gl 9, Prisma, Puppeteer + stealth plugin |
| Size (source) | 463 TS/TSX files, **123 test files** | ~45 files, **0 tests** | ~110 files, **0 tests**, 97 MB `.git`, 12 MB bundled data |
| Paid / key-gated runtime | OpenSky OAuth (optional), AISStream key, Cloudflare Radar, Helius, Etherscan, Shodan-style scanner, Gemini SDK | **Mapbox (paid tiles+geocoder), Valyu (paid search/answer), OpenAI** | Prisma DB; optional keys; headless-browser scraping |
| Resource need | Next server + optional intel sidecar, ONNX in browser; heavy front end | Light | Heavy (Puppeteer/Chromium, Prisma, deck.gl) |

## 2. Feature matrix (verified = code present in source; docs-only = README claim without matching code found)

| Capability | OSIRIS | AEGIS | Akashic | GeoFusion decision |
|---|---|---|---|---|
| Aircraft layer | **Verified**: `api/aircraft`, `api/flights` (adsb.lol traces, adsb.fi, OpenSky OAuth, adsbdb lookup), has route tests | Docs-only/limited | **Verified**: adsb.lol point/mil/ladd/pia, airplanes.live hex, planespotters | **Reimplement** (own adapter, Python, provider fallback, retained trails only). Endpoint *URLs* are public facts, not code. |
| Maritime/AIS | **Verified**: `api/maritime` AISStream WebSocket server-side + static ports list, test present | AISStream referenced in docs | Weak | **Reimplement** as backend-only AISStream connector (key at checkpoint) + MarineCadastre historical fallback |
| Earthquakes | **Verified** `api/earthquakes` (USGS summary feed) | EONET-style events | **Verified** `api/usgs` | **Reimplement** with FDSN event API (time windows, not just summary feeds) |
| NWS alerts | **Verified** (`api/weather`, alerts/active + EONET + GDACS) | EONET only | **Verified** weather/radar (RainViewer) | **Reimplement**; add geometry resolution for zone-only alerts |
| Fires (FIRMS) | **Verified** keyless FIRMS CSV + EONET | — | — | **Reimplement** (keyless CSV works today, probed 2026-10-19) |
| Radar tiles | `api/radar` is IODA outage data, not weather radar; weather radar is a separate layer | RainViewer | RainViewer | Use NOAA/NCEP WMS (probed OK), plus NWS alert polygons |
| Entity/relationship investigation | `api/entity/expand`, `react-force-graph-2d`, chain tracing | Intel dossiers via paid Valyu | **Claimed** investigation workspace; code is `InvestigationCanvas` (258 lines) and a `causal_inference.ts`/`do_calculus.ts` that assigns *conditional probabilities* to categories of recent events | **Reimplement** with SQLite tables and explicit derivation. Akashic's probability-style edges are exactly the "invented confidence" the spec prohibits; not adopted. |
| AI chat/briefing | `api/ai/*` using Gemini SDK (paid/cloud) | OpenAI + Valyu (paid) | Mixed | **Replace** with local Ollama behind a planner/executor split |
| News / GDELT | GDELT + RSS | ~120 RSS URLs, GDELT, Polymarket; also has `api/ais`, `api/cables`, `api/pipelines`, `api/military-bases` | GDELT | Optional later; official agency RSS only |
| CCTV (17k cameras) | Verified catalogs of public traffic cams | partial | — | **Out of scope** (privacy/surveillance posture; not in spec) |
| Recon / scanner / Shodan sweep / wallet tracing / Telegram | Verified (`scanner`, `oi`, `crypto`) | — | `lib/recon` + **`puppeteer-extra-plugin-stealth`** bot-detection evasion, captcha-wall detection | **Explicitly excluded.** Offensive/recon and anti-bot evasion conflict with "do not bypass access restrictions". |
| Nostr chat (BitChat) | — | Verified | — | Excluded (irrelevant) |
| Satellites (TLE) | Verified `satellite.js` + CelesTrak | — | Verified | Not in spec; deferred |
| Demographics, electoral, flood, hospitals, SVI, broadband | **None** | **None** | Country-level only | **Original work** — the spec's core differentiator |
| Computer vision on user imagery | **Verified**: `src/lib/vision/{server,vision.worker}.ts` use onnxruntime (browser worker + Node) for object detection on camera frames; model/licence of its weights not inspected | — | — | Original, server-side ONNX |
| Tests | Strong (123 files, fixtures, `RUN_LIVE_TESTS` gate) | None | None | Adopt the *practice* (fixtures + live-gated tests) |

## 3. Licence analysis and reuse decision

* **OSIRIS — MIT.** Code could legally be copied with the notice retained. **Decision: no code copied.** The stack differs (Python backend, different data model), its sources would add Gemini/Vercel/paid couplings, and the useful ideas (provider fallback order, live-test gate, AOI draw/export) are small enough to reimplement cleanly. Attribution for *ideas*: credited in README "Acknowledgements". Nothing requires a notice because nothing is copied; if code is ever copied the MIT notice must be added to `THIRD_PARTY_NOTICES.md`.
* **AEGIS — no licence file.** Under default copyright, absence of a licence is *not* permission. **Decision: nothing copied or adapted.** Its paid dependencies (Mapbox, Valyu) are the exact set the spec forbids.
* **Akashic — AGPL-3.0-or-later with adapted World Monitor code.** Copying any file would make GeoFusion a derivative work obliged to publish corresponding source to network users and to carry both copyrights. **Decision: no code copied, no files, no data (`data/countries-cache.json`, recon sources) imported.** Ideas only (workspace-with-graph concept), independently designed. Its use of a stealth plugin to defeat bot detection is a hard "no" under constraint 4.
* **Public API endpoints** named in those repos (adsb.lol, USGS, NWS, FIRMS, …) are facts about third-party services; GeoFusion calls them directly under *their* terms, recorded in `DATA_SOURCES.md`.

Component provenance manifest: `COMPONENT_PROVENANCE.md` — **zero components copied from the three references.** Every third-party package actually used is listed there with its licence.

## 4. Scored decision matrix (1 = poor, 5 = excellent)

| Criterion | OSIRIS | AEGIS | Akashic | Unified GeoFusion (chosen) |
|---|---|---|---|---|
| Architecture fit (single integrated app, Python analytics) | 2 (monolithic Next, no spatial analytics) | 1 | 2 | 5 |
| Offline readiness | 2 (live-first; some cached) | 1 | 2 | 5 (fixture packs) |
| Mac resource demand (16 GB M4, shared with Ollama + other apps) | 3 | 4 | 2 (Chromium) | 4 |
| Licence compatibility | 5 (MIT) | 1 (unlicensed) | 1 (AGPL) | 5 |
| Testability | 4 | 1 | 1 | 5 (fixtures per adapter) |
| Provider dependence on paid/metered | 3 | 1 | 3 | 5 (none) |
| Maintenance cost | 3 (very large surface) | 2 | 2 | 4 |

**Outcome:** build one new application; use the references only as functional checklists. This is the clean-room route the spec asks for when licensing is uncertain.

## 5. Claims that were *not* verified

* OSIRIS README: "17,000+ cameras", "23 live broadcasters", "60 fps with thousands of points" — catalogs exist in source; runtime behaviour not observed.
* Akashic README: "key-free" workspace — several routes call keyed or scraped services; not verified end-to-end.
* AEGIS README: "Military Bases (30+)", "284 Nostr relays" — present as data/code; accuracy unverified.
* osirisai.live/docs was not used as authority; the repository source was.

## 6. What we learned and applied

1. Provider fallback chains with per-source timeouts (OSIRIS flights) → adopted in `adapters/`.
2. Live-test gating (`RUN_LIVE_TESTS`) → adopted as `GEOFUSION_LIVE_TESTS=1`.
3. Mislabelling risk: README capabilities outrun implementation (Akashic causal DAG, AEGIS "AI-powered analysis") → GeoFusion's rule: no number or edge without a recorded derivation.
