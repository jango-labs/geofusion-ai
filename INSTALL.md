# Installing GeoFusion AI

**Verified:** macOS 26 on Apple silicon. **Unverified:** Linux (CI runs backend tests and the web build on Ubuntu). **Unsupported:** Windows.

## Requirements

| Component | Version |
|---|---|
| Python | 3.12 (via [`uv`](https://docs.astral.sh/uv/)) |
| Node.js | 24 (20.9+ should work, unverified) |
| Ollama | optional; `ollama pull gemma4:e4b` for planning and narratives (without it the app uses a keyword router and shows numbers only) |
| Disk | about 150 MB for code, data packs and the detector model, plus dependencies |

## Steps

```bash
git clone https://github.com/jango-labs/geofusion-ai.git && cd geofusion-ai
cd backend && UV_PROJECT_ENVIRONMENT=.venv uv sync --python 3.12
PYTHONPATH=. .venv/bin/python scripts/build_packs.py cv      # YOLOX-s model (36 MB, SHA-256 verified)
cd ../web && npm ci && npm run build && cd ..
./scripts/start.sh       # http://127.0.0.1:8851 (UI), http://127.0.0.1:8850/api/health (API)
./scripts/status.sh
./scripts/stop.sh        # stops only the processes this project started
```

The bundled data packs (`data/packs/`) make all eight scenarios work offline. To rebuild them from their public sources:

```bash
cd backend && PYTHONPATH=. .venv/bin/python scripts/build_packs.py basemap hamptonroads wildfire quake population resilience electoral cv
```

## Tests

```bash
cd backend && PYTHONPATH=. .venv/bin/python -m pytest tests -q      # requires the CV model for the vision tests
cd ../web && npx tsc --noEmit && npx playwright test                # browser suite: needs the app running and Playwright browsers installed
```

Live-provider tests are opt-in: `GEOFUSION_LIVE_TESTS=1`.

## Optional free credentials

None are needed for the demonstration. See [CONFIGURATION.md](CONFIGURATION.md) for AISStream (live AIS) and manual election-data import.

## Validated installation

- **Platforms:** macOS 26 on Apple silicon (verified). Linux: backend tests and web build run in CI. Windows: not supported.
- **Last validated:** 2026-12-04, fresh clone on macOS: detector model verified against its pinned checksum, 138/138 backend tests, web type-check and build. Linux CI on every pull request.
