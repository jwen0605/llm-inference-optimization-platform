#!/usr/bin/env bash
set -euo pipefail
: "${MODEL_DIR:?Set absolute local model directory}"
: "${VLLM_API_KEY:?Export a vLLM API key}"
: "${LMCACHE_API_KEY_FILE:?Set path to the LMCache key}"
test -s "$MODEL_DIR/config.json" && test -r "$LMCACHE_API_KEY_FILE" || { echo "Missing model or key" >&2; exit 1; }
export PYTHONHASHSEED=0
here="$(cd "$(dirname "$0")" && pwd)"
exec vllm serve "$MODEL_DIR" --served-model-name qwen-3b --host 127.0.0.1 --port 8000 \
  --dtype half --max-model-len 4096 --gpu-memory-utilization 0.85 --max-num-seqs 16 \
  --enforce-eager --enable-prefix-caching --kv-transfer-config "$(cat "$here/connector.json")"
