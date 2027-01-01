#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
export MODEL="${MODEL:-Qwen/Qwen2.5-0.5B-Instruct}"
export WORKERS="${WORKERS:-2}"
export ROUTER_MODE="${ROUTER_MODE:-kv}"
compose=(docker compose -f deploy/dynamo/compose.yaml)
case "${1:-up}" in
  up)
    [[ "$WORKERS" =~ ^[12]$ && "$ROUTER_MODE" =~ ^(round-robin|kv)$ ]] || exit 2
    command -v docker >/dev/null || { echo "Install Docker with NVIDIA Container Toolkit on a GPU host." >&2; exit 1; }
    docker compose version
    "${compose[@]}" up -d --force-recreate
    if ! "${compose[@]}" exec -T router python3 -u - < deploy/dynamo/check.py; then
      "${compose[@]}" logs --tail 60
      echo "Startup check failed. Stop with bash dynamo.sh down." >&2
      exit 1
    fi
    echo "Ready on 127.0.0.1:8000 | $WORKERS worker(s) | $ROUTER_MODE | $MODEL"
    ;;
  logs) "${compose[@]}" logs -f ;;
  down) "${compose[@]}" down ;;
  bench)
    config=$("${compose[@]}" exec -T router python3 -c 'import os; print(os.environ["WORKERS"]); print(os.environ["ROUTER_MODE"]); print(os.environ["MODEL"])')
    count=$(echo "$config" | sed -n '1p')
    mode=$(echo "$config" | sed -n '2p')
    model=$(echo "$config" | sed -n '3p')
    dest="${RESULTS:-results}/dynamo-$count-$mode-${2:-4}-$(date +%Y%m%d-%H%M%S)"
    mkdir -p "${RESULTS:-results}" && mkdir "$dest"
    snapshot() {
      for ((i=0; i<count; i++)); do
        curl -fsS "http://127.0.0.1:$((8081+i))/metrics" > "$dest/worker-$i-$1.prom"
      done
    }
    snapshot before
    unset VLLM_API_KEY
    python3 -m lab.bench --profile "${PROFILE:-hr}" --model "$model" --label "$mode-$count" --groups "${2:-4}" \
      --requests "${REQUESTS:-32}" --concurrency 4 --lines 32 --out "$dest/run.json"
    snapshot after
    echo "Saved benchmark and worker counters to $dest"
    ;;
  *) echo "Usage: bash dynamo.sh up|logs|bench [prefix-count]|down"; exit 2 ;;
esac
