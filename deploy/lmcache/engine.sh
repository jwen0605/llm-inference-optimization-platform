#!/usr/bin/env bash
set -euo pipefail
: "${MODEL_DIR:?Set absolute local model directory}"
: "${VLLM_API_KEY:?Export a vLLM API key}"
extra=()
case "${1:-lmcache}" in
  gpu) ;;
  lmcache)
    : "${LMCACHE_API_KEY_FILE:?Set path to the LMCache key}"
    test -r "$LMCACHE_API_KEY_FILE" || { echo "Missing key" >&2; exit 1; }
    extra=(--kv-transfer-config "$(cat "$(dirname "$0")/connector.json")")
    ;;
  *) echo "Use gpu or lmcache" >&2; exit 2 ;;
esac
test -s "$MODEL_DIR/config.json" || { echo "Missing model" >&2; exit 1; }
export PYTHONHASHSEED=0

exec vllm serve "$MODEL_DIR" --served-model-name qwen-3b --host 127.0.0.1 --port 8000 \
  --dtype half --max-model-len 4096 --gpu-memory-utilization 0.85 --max-num-seqs 16 \
  --enforce-eager --enable-prefix-caching "${extra[@]}"
