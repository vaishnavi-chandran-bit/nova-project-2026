#!/usr/bin/env bash
# 60-second NOVA demo. Start the server first (fresh database recommended):
#   rm -f nova.db && uvicorn app.main:app
# Then:  bash scripts/demo.sh
BASE="${1:-http://127.0.0.1:8000}"
pp() { python -m json.tool; }
post() { curl -s -X POST "$BASE$1" -H 'Content-Type: application/json' -d "$2"; }
step() { printf '\n\033[1m== %s ==\033[0m\n' "$1"; }

step "1. Register the fleet (node ids are intersections on the 8x8 city grid)"
for u in '{"type":"ambulance","location":0}'  '{"type":"ambulance","location":63}' \
         '{"type":"fire_truck","location":27}' '{"type":"police","location":36}'; do
  post /resources "$u" > /dev/null
done
curl -s "$BASE/resources" | pp

step "2. Three emergencies arrive at once"
post /emergencies '{"type":"accident","location":9,"victims":3,"description":"multi-vehicle crash, trapped"}' | pp
post /emergencies '{"type":"medical","location":60,"victims":1,"description":"unconscious, not breathing"}' | pp
post /emergencies '{"type":"fire","location":28,"victims":0,"description":"small kitchen fire"}' | pp

step "3. Allocate with the optimal (Hungarian) strategy: note assignments, unserved calls, conflicts"
post "/allocate?strategy=optimal" '{}' | pp

step "4. Two roads on the best route jam: A* reroutes around them"
curl -s "$BASE/route?src=0&dst=63" | pp
post /traffic '{"node_a":10,"node_b":11,"multiplier":8}' > /dev/null
post /traffic '{"node_a":11,"node_b":12,"multiplier":8}' > /dev/null
curl -s "$BASE/route?src=0&dst=63" | pp

step "5. Performance so far"
curl -s "$BASE/metrics" | pp
printf '\nInteractive API docs: %s/docs\n' "$BASE"
