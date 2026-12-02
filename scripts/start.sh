#!/usr/bin/env bash
# Start GeoFusion AI (API :8850, UI :8851), both bound to 127.0.0.1. Fails fast if a port is taken; never touches other apps.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; cd "$ROOT"
API_PORT="${GEOFUSION_API_PORT:-8850}"; UI_PORT="${GEOFUSION_UI_PORT:-8851}"
RUN="$ROOT/data/runtime/pids"; LOGS="$ROOT/logs"; mkdir -p "$RUN" "$LOGS"
busy() { lsof -nP -iTCP@127.0.0.1:"$1" -sTCP:LISTEN >/dev/null 2>&1; }   # loopback only: `tailscale serve` listens on the tailnet addresses of the same port
for p in "$API_PORT" "$UI_PORT"; do
  if busy "$p"; then
    if [ -f "$RUN/api.pid" ] || [ -f "$RUN/ui.pid" ]; then echo "GeoFusion already running (see scripts/status.sh). Run scripts/stop.sh first."; else echo "Port $p is in use by another program. Refusing to start (I never reuse or kill other apps' ports)."; fi
    exit 1
  fi
done
[ -x backend/.venv/bin/python ] || { echo "Missing backend env: cd backend && UV_PROJECT_ENVIRONMENT=.venv uv sync --python 3.12"; exit 1; }
[ -d data/packs/basemap ] || { echo "Missing data packs: cd backend && PYTHONPATH=. .venv/bin/python scripts/build_packs.py basemap hamptonroads wildfire quake population resilience electoral cv"; exit 1; }
( cd backend; export GEOFUSION_API_PORT="$API_PORT"; nohup .venv/bin/python -m uvicorn geofusion.app:app --host 127.0.0.1 --port "$API_PORT" --no-access-log --timeout-keep-alive 120 </dev/null >> "$LOGS/api.log" 2>&1 & echo $! > "$RUN/api.pid" )
for i in $(seq 1 40); do curl -fsS "http://127.0.0.1:$API_PORT/api/health" >/dev/null 2>&1 && break; sleep 0.5; [ "$i" = 40 ] && { echo "API failed to start — see logs/api.log"; exit 1; }; done
if [ ! -d web/.next ] || [ "${1:-}" = "--build" ]; then echo "Building UI (first run)…"; ( cd web && npm run build >> "$LOGS/ui-build.log" 2>&1 ) || { echo "UI build failed — see logs/ui-build.log"; exit 1; }; fi
( cd web; nohup node_modules/.bin/next start -H 127.0.0.1 -p "$UI_PORT" </dev/null >> "$LOGS/ui.log" 2>&1 & echo $! > "$RUN/ui.pid" )
for i in $(seq 1 60); do curl -fsS "http://127.0.0.1:$UI_PORT/" >/dev/null 2>&1 && break; sleep 0.5; [ "$i" = 60 ] && { echo "UI failed to start — see logs/ui.log"; exit 1; }; done
echo "GeoFusion AI is running:  http://127.0.0.1:$UI_PORT   (API http://127.0.0.1:$API_PORT/api/health)"
