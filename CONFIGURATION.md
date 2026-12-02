# Configuration

Source: `backend/geofusion/config.py`. Keys are read from the environment first, then from `data/runtime/secrets.json` (git-ignored). No secret is needed for the demonstration.

| Variable | Default | Purpose |
|---|---|---|
| `GEOFUSION_API_PORT` / `GEOFUSION_UI_PORT` | `8850` / `8851` | Loopback ports. Start-up fails if a port is taken; it never reuses or stops other programs |
| `GEOFUSION_OLLAMA_URL` | `http://127.0.0.1:11434` | Local model server |
| `GEOFUSION_OLLAMA_MODEL` | `gemma4:e4b` | Planner/explainer model |
| `GEOFUSION_OLLAMA_TIMEOUT` | `90` | Seconds per model call |
| `GEOFUSION_AVIATION_PROVIDERS` | `adsb_lol,adsb_fi,opensky` | Live ADS-B provider order |
| `GEOFUSION_AVIATION_POLL_S` | `10` | Shared ADS-B poll interval (minimum 8 s enforced) |
| `GEOFUSION_LIVE_TESTS` | unset | `1` enables tests that call live providers |
| `GEOFUSION_REF_HUB_UI`, `GEOFUSION_REF_PHOTOVAULT_TOKENS` | unset | Optional: paths to sibling apps for a cross-app design-token test (skipped when unset) |
| `AISSTREAM_API_KEY` | unset | Free personal key from aisstream.io for live AIS (env or `secrets.json`) |

Built-in limits (not configurable by environment): 1 GiB HTTP cache, 400 MB exports, 12 MB uploads, 250,000 km² per analysis, 20,000 result rows.

**Election results**: download the two CC0 MIT Election Data and Science Lab files from Harvard Dataverse yourself into `data/inbox/`, then run `build_packs.py electoral`.
