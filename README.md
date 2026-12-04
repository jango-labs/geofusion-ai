# GeoFusion AI

**A local geospatial data-fusion and investigation workspace: it combines public aviation, maritime, weather, hazard, census and infrastructure data, runs deterministic spatial analysis, and uses a local AI model only to choose an approved analysis and explain the sourced result.**

![Public Demonstration Edition](https://img.shields.io/badge/edition-Public%20Demonstration%20Edition-blue) ![Release: v1.1.0](https://img.shields.io/badge/release-v1.1.0-blue) ![License: MIT](https://img.shields.io/badge/license-MIT%20(code)-green) ![Backend tests: 138 passing](https://img.shields.io/badge/backend%20tests-138%20passing-brightgreen)

![GeoFusion AI — Discovery](docs/screenshots/geofusion-discovery.png)

> All screenshots show real public data — historical, cached or live as labelled in the app. Nothing in the demonstration is synthetic.

---

## Maturity

| Aspect | Assessment |
|---|---|
| **Operational maturity** | **Demonstration application.** Run on demand for investigations and demonstrations; not a continuously running service. |
| **Public edition** | **Public Demonstration Edition.** Code plus licensed public data packs (see THIRD_PARTY_NOTICES). |
| **Public release** | **1.1.0, demonstration release.** A stable product release is not planned for this edition. |
| **Supported platforms** | macOS 26 on Apple silicon (verified). Linux: backend tests and web build run in CI. Windows: not supported. |
| **Validation** | 2026-12-04, fresh clone on macOS: detector model verified against its pinned checksum, 138/138 backend tests, web type-check and build. Linux CI on every pull request. |
| **Known limits** | Live connectors depend on third-party public services and their rate limits; the edition is not hardened for multi-user or internet-facing deployment. |

Operational maturity describes the author's own installation; public release maturity describes this repository.

## Executive overview

Questions like "which aircraft were flying under active weather warnings?" or "how many residents and hospitals sit inside this flood zone?" need several public datasets, each with its own format, timing and caveats. Answering them usually takes GIS skills, and AI chat tools tend to blur the difference between live data, old data and guesses.

**GeoFusion AI** brings these datasets together on one map. Each analysis is **deterministic code** (point-in-polygon, buffers, area-weighted exposure, space-time joins); the local language model only **plans** (picks one of the approved analyses from a plain-English question) and **explains** (writes a narrative that is validated against the computed numbers and sources). Every layer and result is labelled **Live, Cached, Historical, Simulated, Forecast or Unavailable**, with timestamps, coverage and provenance.

## Why I built it

I wanted to see whether a single person, at zero additional cost and entirely on a laptop, could build an honest geospatial intelligence demonstration: one that fuses many open sources, never mislabels old data as live, keeps AI out of the arithmetic, and still feels like a modern product. The project was also a study of three open-source OSINT map applications — ideas only; no code was copied ([REFERENCE_AUDIT.md](REFERENCE_AUDIT.md), [COMPONENT_PROVENANCE.md](COMPONENT_PROVENANCE.md)).

## The solution

- **Eight featured scenarios**, each a real saved workflow over bundled, licensed data packs, so the demonstration works offline.
- **Live Map and Live Aviation** for current public feeds (NWS alerts, ADS-B, USGS earthquakes, NDBC buoys, NASA FIRMS, NHC storms, NOAA radar/nowCOAST), with provider outages shown as *Unavailable*, never as empty.
- **Investigations** that turn any map feature into a case with source-backed entities, deterministic relationships with stored derivations, a timeline and notes; AI hypotheses are kept apart from evidence.
- **Reports** as self-contained HTML, including methods, sources and limitations.

## Key capabilities (implemented)

| Scenario | Data state shipped | Area |
|---|---|---|
| Aviation + Weather | Cached snapshot (+ live refresh) | U.S. Mid-Atlantic / Southeast coast |
| Maritime + Marine Weather | Historical day (10 Sep 2023) | Chesapeake Bay / Hampton Roads |
| Wildfire + Population Exposure | Cached 24 h FIRMS snapshot (+ live refresh) | Northern California |
| Earthquake + Infrastructure | Historical (2014 South Napa M6.0) | Napa / Solano / Sonoma |
| Population Insights | Historical (2020 Census + CDC SVI 2022) | Hampton Roads, VA |
| Electoral Geography | Historical boundaries; **results unavailable until a manual import** | Hampton Roads, VA |
| Infrastructure Resilience | Historical (FEMA NFHL + SVI + CMS) | Norfolk – Virginia Beach |
| Computer Vision | Local YOLOX-s model on public-domain images | n/a |

Plus: Ask GeoFusion (natural-language routing to approved analyses), saved queries, an **AI Execution Trace** built from recorded execution events, a Sources/Health page for every adapter, and map-first domain pages.

## See it in action

| Scenario workspace | Live aviation | AI execution trace |
|---|---|---|
| ![Workspace](docs/screenshots/geofusion-workspace.png) | ![Live aviation](docs/screenshots/live-aviation/02-selected-follow-trail-weather.png) | ![Trace](docs/screenshots/v1.1/ai-trace-fixed-workflow.png) |

| Wildfire exposure | Investigation | Infrastructure (map-first) |
|---|---|---|
| ![Wildfire](docs/screenshots/demo-wildfire_exposure.png) | ![Investigation](docs/screenshots/demo-investigation.png) | ![Infrastructure](docs/screenshots/map-first/infrastructure-1440x900.png) |

## Architecture

```mermaid
flowchart LR
    subgraph Data
        PK[("Data packs<br/>licensed, checksummed,<br/>manifest per file")]
        LV["Live public feeds<br/>NWS · ADS-B · USGS · NDBC · FIRMS · NHC · nowCOAST"]
    end
    subgraph Backend["FastAPI backend (127.0.0.1:8850)"]
        AD["Source adapters<br/>rate limits · cache · freshness labels"]
        PL["Planner<br/>local LLM picks an approved tool<br/>(keyword router fallback)"]
        TL["Deterministic analysis tools<br/>Shapely · PyProj · NumPy"]
        EX["Explainer<br/>local LLM narrative, validated against results"]
        INV["Investigations & reports<br/>SQLite"]
        CV["Computer vision<br/>YOLOX-s via ONNX Runtime"]
    end
    UI["Next.js + MapLibre UI (127.0.0.1:8851)"]
    OL["Ollama (local)"]
    PK & LV --> AD --> TL
    UI -->|question| PL --> TL --> EX --> UI
    PL & EX <--> OL
    TL --> INV
    UI <--> INV
    UI <--> CV
```

Details: [ARCHITECTURE.md](ARCHITECTURE.md) · [DATA_SOURCES.md](DATA_SOURCES.md) · [MODEL_INVENTORY.md](MODEL_INVENTORY.md).

## AI implementation

| Concern | How it is handled |
|---|---|
| Where AI is used | Planning (choosing an approved analysis and parameters from a question), narrative explanation, optional hypotheses in investigations, object detection in the CV scenario |
| Where deterministic code is used | All spatial analysis, metrics, joins, relationships, freshness labelling and reports |
| Models | Ollama `gemma4:e4b` by default (configurable); YOLOX-s (Apache-2.0) for detection via ONNX Runtime |
| Local vs cloud | Entirely local. No cloud or paid AI API at runtime |
| Hallucination controls | The model cannot compute numbers; narratives are checked against computed results and sources; hypotheses are labelled and separated from evidence; the app works without AI (keyword router, numbers only) |
| Transparency | The AI Execution Trace shows each recorded step of a run |

## Practical value

**Intended benefits**: a fast, honest way to answer cross-domain "where and who is affected" questions from open data; a teaching example of separating AI planning/explanation from computation; and a reusable pattern for data provenance and freshness labelling.

**Demonstrated here**: 138 backend tests (unit, integration, independent verification of scenario numbers, offline resilience and security) pass in an isolated copy; the web app type-checks and builds. The Playwright browser suite was not re-run for this edition. Timings recorded during development are in [TEST_RESULTS.md](TEST_RESULTS.md) and [RELEASE_READINESS.md](RELEASE_READINESS.md). No adoption or business outcomes are claimed.

## Technology stack

| Layer | Technology |
|---|---|
| Backend | Python 3.12, FastAPI, Shapely, PyProj, NumPy, OpenCV (headless), ONNX Runtime, SQLite, `uv` |
| Web | Next.js 16, React 19, TypeScript, MapLibre GL, Tailwind CSS 4, Playwright |
| AI | Ollama (local LLM), YOLOX-s (COCO-trained detector) |
| Data | Bounded, licensed packs built by `backend/scripts/build_packs.py` with per-file provenance |

## Security and responsible AI

See [SECURITY.md](SECURITY.md). Both servers bind to `127.0.0.1`. No private or individual-level data is collected: no voter files, no facial recognition, no inference of individual political preference. Provider terms and rate limits are respected; nothing bypasses access controls or submits forms on your behalf. Computer vision is general object detection and makes no satellite or identity claims.

## Installation and usage

**Verified:** macOS 26 on Apple silicon, Python 3.12, Node.js 24, Ollama. **Unverified:** Linux (CI runs the backend tests and web build on Ubuntu). Full guide: [INSTALL.md](INSTALL.md).

```bash
git clone https://github.com/jango-labs/geofusion-ai.git && cd geofusion-ai
cd backend && UV_PROJECT_ENVIRONMENT=.venv uv sync --python 3.12
PYTHONPATH=. .venv/bin/python scripts/build_packs.py cv     # downloads the YOLOX-s model (checksum verified)
cd ../web && npm ci && npm run build && cd ..
./scripts/start.sh      # API on 127.0.0.1:8850, UI on http://127.0.0.1:8851
```

The data packs for the eight scenarios are included in the repository; `build_packs.py` can rebuild them from their sources.

## Known limitations

Summarised from [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md), which is the full register:
- No live AIS without a free personal AISStream key; maritime uses a historical day.
- Election results need a manual download (the app will not submit a provider's form for you).
- Cached snapshots describe the moment they were captured, not now; live refresh depends on provider availability and rate limits.
- Population exposure is a screening estimate (uniform density within tracts) with wide bounds.
- The detector is COCO-trained and weak on overhead imagery.
- Coverage is U.S.-focused and limited to the packaged areas for offline scenarios.

## Roadmap

Ideas under consideration, **not implemented**: AIS live integration once a key is configured, a unified historical timeline across scenarios, and address search. See the "Feature gaps" section of [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md).

## Development philosophy

I wrote the specification ([docs/project/BUILD_SPECIFICATION.md](docs/project/BUILD_SPECIFICATION.md)) — the mission, the zero-cost and localhost constraints, the rule that data must never be mislabelled and that AI must not compute results — and reviewed every phase. The implementation was produced through **AI-assisted development** (Anthropic's Claude Code) following that specification, with testing at each milestone and a release-readiness review. I did not hand-write every line; the AI did not decide what was acceptable to ship.

## Related projects

Part of [Jango Labs](https://github.com/jango-labs). Related: [Global Defense Intelligence](https://github.com/jango-labs/global-defense-intelligence) (defense news on a 3D globe) and [AI Universe](https://github.com/jango-labs/ai-universe).

## License and data

Code: [MIT](LICENSE). Data files keep their own licences (mostly U.S. Government public domain; one ODbL 1.0 extract) — see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and [DATA_SOURCES.md](DATA_SOURCES.md).
