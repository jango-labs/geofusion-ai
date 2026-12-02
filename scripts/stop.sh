#!/usr/bin/env bash
# Stop only the processes this project started: recorded PID AND working directory inside this project (never pkill by name).
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; RUN="$ROOT/data/runtime/pids"
ours() { lsof -a -p "$1" -d cwd -Fn 2>/dev/null | grep -q "^n$ROOT"; }
stop_pid() { f="$RUN/$1.pid"; [ -f "$f" ] || { echo "$1: not running"; return; }; pid="$(cat "$f")"
  if ! kill -0 "$pid" 2>/dev/null; then echo "$1: already stopped"; rm -f "$f"; return; fi
  if ours "$pid"; then kill "$pid"; for i in 1 2 3 4 5 6 7 8 9 10; do kill -0 "$pid" 2>/dev/null || break; sleep 0.3; done; kill -0 "$pid" 2>/dev/null && kill -9 "$pid"; echo "$1: stopped ($pid)"; rm -f "$f"
  else echo "$1: pid $pid is not a GeoFusion process — left alone (pid file kept)"; fi; }
stop_pid ui; stop_pid api
