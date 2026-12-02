#!/usr/bin/env bash
# Pre-demo checklist: health, local model warm-up, all eight scenarios, optional live-cache warm-up. Read-only except for caches.
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; API=http://127.0.0.1:8850; ok=1
say() { printf "%-34s %s\n" "$1" "$2"; }
curl -fsS $API/api/health >/dev/null 2>&1 && say "API" "ok" || { say "API" "NOT RUNNING (run scripts/start.sh)"; exit 1; }
curl -fsS -o /dev/null http://127.0.0.1:8851/ && say "UI" "ok" || { say "UI" "NOT RUNNING"; ok=0; }
curl -fsS $API/api/system | python3 -c "import sys,json;d=json.load(sys.stdin);o=d['ollama'];print('%-34s %s' % ('Local AI (Ollama)', ('ok · '+o['model']) if o['up'] and o['model_present'] else 'OFFLINE/MISSING — demo works, narratives/NL routing degrade')); print('%-34s %s GB free' % ('Disk', d['disk']['free_gb']))"
for k in aviation_weather maritime_weather wildfire_exposure quake_infrastructure population_insights electoral_geography infrastructure_resilience computer_vision; do
  r=$(curl -s -o /tmp/gf_pf.json -w "%{http_code} %{time_total}" -X POST $API/api/run/card/$k -H 'content-type: application/json' -d '{}'); c=${r%% *}; t=${r##* }
  [ "$c" = 200 ] && say "card $k" "ok (${t}s)" || { say "card $k" "FAILED ($c)"; ok=0; }
done
curl -s -o /dev/null -X POST $API/api/ask -H 'content-type: application/json' -d '{"question":"How many people live within 10 km of the fires?"}' && say "Ask (warms model)" "done"
if [ "$1" = "--live" ]; then
  for k in aviation_weather wildfire_exposure; do r=$(curl -s -o /dev/null -w "%{http_code} %{time_total}" -X POST $API/api/run/card/$k -H 'content-type: application/json' -d '{"mode":"live"}'); say "live refresh $k" "$r (warms zone/provider caches)"; done
else say "live refresh" "skipped (use --live with network to warm caches)"; fi
[ $ok = 1 ] && echo "READY" || { echo "NOT READY"; exit 1; }
