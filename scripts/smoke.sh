#!/usr/bin/env bash
# End-to-End-Smoke-Test gegen einen laufenden Stack.
#   ADMIN_API_KEY=... ./scripts/smoke.sh [http://localhost]
set -euo pipefail
BASE="${1:-http://localhost}"
KEY="${ADMIN_API_KEY:?ADMIN_API_KEY setzen}"
H=(-H "X-API-Key: $KEY" -H "Content-Type: application/json")

jq_() { python3 -c "import sys,json; d=json.load(sys.stdin); print($1)"; }

run_job() {  # model, params-json
  local id status
  id=$(curl -fsS "${H[@]}" -d "{\"model\":\"$1\",\"params\":$2}" "$BASE/v1/jobs" | jq_ "d['job_id']")
  echo "[$1] job $id"
  for _ in $(seq 1 900); do
    status=$(curl -fsS "${H[@]}" "$BASE/v1/jobs/$id" | jq_ "d['status']")
    case "$status" in
      succeeded) break ;;
      failed|cancelled) echo "FEHLER: $status"; curl -fsS "${H[@]}" "$BASE/v1/jobs/$id"; exit 1 ;;
    esac
    sleep 2
  done
  [ "$status" = succeeded ] || { echo "Timeout"; exit 1; }
  local url size
  url=$(curl -fsS "${H[@]}" "$BASE/v1/jobs/$id" | jq_ "d['asset_url']")
  size=$(curl -fsS "$BASE$url" | wc -c)
  [ "$size" -gt 100 ] && echo "[$1] OK ($size bytes)" || { echo "Asset zu klein"; exit 1; }
}

curl -fsS "$BASE/healthz" >/dev/null && echo "healthz OK"
run_job flux-schnell '{"prompt":"a red fox in snow","steps":4,"width":512,"height":512}'
run_job kokoro '{"text":"Hallo Welt, das ist ein Test."}'
run_job musicgen-medium '{"prompt":"calm lo-fi beat","duration":5}'
run_job ltx-video '{"prompt":"waves on a beach at sunset","num_frames":25,"steps":20,"width":512,"height":320}'

echo "Quota/Usage:"; curl -fsS "${H[@]}" "$BASE/v1/me"; echo
echo "ALLE TESTS OK"
