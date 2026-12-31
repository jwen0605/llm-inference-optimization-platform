#!/usr/bin/env bash
# Reuse one running endpoint. Never restarts processes or provisions resources.
set -euo pipefail
label="${1:?Usage: bash lab/sweep.sh NAME [prefix-count]}"
groups="${2:-4}"
[[ "$label" =~ ^[a-zA-Z0-9_-]+$ && "$groups" =~ ^[0-9]+$ ]] || exit 2
out="results/$label-g$groups"
mkdir -p results
mkdir "$out"
for c in 1 4 8; do
  python3 -m lab.bench --concurrency "$c" --requests "${REQUESTS:-32}" \
    --groups "$groups" --warmup 4 --label "$label-c$c" \
    --url "${LAB_URL:-http://127.0.0.1:8000}" --model "${MODEL_NAME:-qwen-3b}" --out "$out/c$c.json"
done
python3 -m lab.compare "$out"/c*.json --out "$out/report.html"
