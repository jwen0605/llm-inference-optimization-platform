#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
: "${VLLM_API_KEY:?Export the local vLLM key first}"
case "${1:-}" in gpu|shared|elasticache) mode=$1 ;; *) echo "Choose gpu, shared or elasticache"; exit 2 ;; esac
case "${2:-}" in prime) offset=0 ;; read) offset=32 ;; control) offset=32 ;; *) echo "Choose prime, read or control"; exit 2 ;; esac
seed=42
if [[ $2 == control ]]; then seed=43; fi
extra=()
if [[ $mode != gpu ]]; then extra+=(--l2-metrics); fi
if [[ -n ${HOURLY_USD:-} ]]; then extra+=(--hourly-usd "$HOURLY_USD"); fi
python3 -m lab.bench "${extra[@]}" --profile "${PROFILE:-hr}" --model qwen-3b --groups 32 --requests 32 --lines 64 \
  --offset "$offset" --seed "$seed" --concurrency 4 --warmup 0 --label "$mode-$2" \
  --out "${RESULTS:-results}/$mode-$2.json"
