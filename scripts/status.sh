#!/usr/bin/env bash
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; RUN="$ROOT/data/runtime/pids"
for n in api ui; do f="$RUN/$n.pid"; if [ -f "$f" ] && kill -0 "$(cat "$f")" 2>/dev/null; then echo "$n: running (pid $(cat "$f"))"; else echo "$n: stopped"; fi; done
curl -fsS http://127.0.0.1:8850/api/health 2>/dev/null || echo "API health: unreachable"; echo
