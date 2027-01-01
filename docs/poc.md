# Two-host proof of concept

Start with the [cloud setup](../README.md#installation-and-quick-start). Run these commands on the cloud instances over SSH.

**Scenario** — An employee asks about vacation on host A. Another asks about sick leave on host B. The identical token prefix contains a handbook. The final question differs. Reusing the prefix avoids some prefill work without reusing an answer. Similar meaning alone does not qualify.

## Installation

Run these steps on both Linux hosts from the repository root. This example uses Python 3.12 with compatible CUDA 13 wheels. Check the [LMCache installation guide](https://docs.lmcache.ai/getting_started/installation.html) and [vLLM compatibility table](https://docs.lmcache.ai/getting_started/compatibility.html) before choosing versions. For other CUDA builds, follow the matching wheel instructions. The ranges below are minimums, not a tested lockfile.

### 1. Create an isolated environment

```bash
nvidia-smi
python3.12 -m venv .venv-poc
source .venv-poc/bin/activate
python -m pip install --upgrade pip
python -m pip install 'vllm>=0.20.0' 'lmcache>=0.5.8rc1' aiofiles huggingface_hub
python -m pip check
python -c 'import torch; assert torch.cuda.is_available(); print(torch.cuda.get_device_name())'
python -c 'from lmcache.integration.vllm.lmcache_mp_connector import LMCacheMPConnector'
lmcache server --help
```

For C, also run `python -m pip install boto3 'valkey-glide-sync>=2.3.0'` and repeat `python -m pip check`. Compare `python -m pip freeze` on both hosts. Resolve version differences before benchmarking.

### 2. Prepare weights and credentials

Use the same model revision on both machines. If you already have matching weights, point MODEL_DIR at that directory and skip the download.

```bash
export MODEL_DIR="$HOME/ai-platform-lab/models/qwen-3b"
hf download Qwen/Qwen2.5-3B-Instruct --local-dir "$MODEL_DIR"
test -s "$MODEL_DIR/config.json"
```

Create a private key once per host. The command refuses to overwrite an existing file.

```bash
python - <<'PYKEY'
import os, secrets
path = os.path.expanduser("~/.kv-lab-vllm.key")
with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
    f.write(secrets.token_urlsafe(32))
PYKEY
```

### 3. Prepare each terminal

```bash
source .venv-poc/bin/activate
export MODEL_DIR="$HOME/ai-platform-lab/models/qwen-3b"
export VLLM_API_KEY="$(cat "$HOME/.kv-lab-vllm.key")"
export PYTHONHASHSEED=0
export LMCACHE_API_KEY_FILE="$HOME/.inference-lab-lmcache.key"
```

Adjust MODEL_DIR if you reused weights. For A, continue directly to [startup](#start-one-configuration-at-a-time). For B and C, create the separate LMCache key using the [key setup instructions](cache.md#local-host-memory). Stop before the local-only server commands.

### Keep the comparison fair

Use two dedicated Linux GPU hosts with the same GPU type, drivers, model revision, tokenizer, FP16 precision and software versions. Use a compatible vLLM and LMCache environment per the [setup guide](cache.md#local-host-memory). Run from the repo root. On each host set MODEL_DIR to a local Qwen2.5-3B-Instruct directory and export a private VLLM_API_KEY in the engine and client terminals. Use separate credentials for LMCache. Keep ports local.

For B and C, use identical chunk settings and an isolated shared directory or key namespace per trial. Verify the shared deployment before measuring.

## Start one configuration at a time

Run the same row on both hosts. Start the storage server first where applicable, then the engine in another terminal. Stop the previous engine and server before changing rows.

| Label | LMCache server | Engine |
|---|---|---|
| gpu | None | `bash deploy/lmcache/engine.sh gpu` |
| shared | [Mount and configure storage](cache.md#self-managed-shared-l2), then run `python3 deploy/lmcache/server.py --backend shared --start` | `bash deploy/lmcache/engine.sh lmcache` |
| elasticache | [Configure AWS](cache.md#optional-shared-l2-on-aws), then run `python3 deploy/lmcache/server.py --backend elasticache --start` | `bash deploy/lmcache/engine.sh lmcache` |

Check registration with `curl -fsS -H "Authorization: Bearer $VLLM_API_KEY" http://127.0.0.1:8000/v1/models`. Warm each engine with an unrelated short question before collecting metrics. Keep B free of handbook requests until the read phase.

## Run each row

Use the matching label in both terminals. The label records the configuration you started. It cannot switch or detect backends.

Use the [two-host command table](../README.md#3--cross-host-reuse). Set the same PROFILE and trial name on each host, for example `export PROFILE=mixed RESULTS=results/mixed-01`. Choose a new directory and backend namespace for each repetition.

1. On A, prime the documents. Verify that asynchronous storage writes have finished before sending any handbook requests to B.
2. On B, run the read phase once, then the control phase. Restart B before control to remove local state for a fully cold trial. Keep storage available. Check the backend separately for reads.
3. Stop the engine, drain pending writes and stop LMCache before starting the next configuration. Run GPU only plus one or both alternatives. For the managed comparison use the same EC2 pair for every configuration.
4. On B, use `make cache-compare` for reads and `make cache-compare PHASE=control` for controls. Keep results from different software versions or trials separate. The benchmark checks workload settings but cannot verify hardware or service identity.

Each phase sends 32 requests at concurrency four with a 64-token output limit. Tickets 0–31 prime different documents. Tickets 32–63 reuse their prefixes with new questions. Control changes the seed and body. Run repeated trials in alternating order before making any production latency claim.

## Decision record

On a dedicated host, the client samples [LMCache MP counters](https://docs.lmcache.ai/mp/observability/metrics.html) at 127.0.0.1:8080/metrics before and after shared and managed phases. Leave port 8080 private and dedicated to the lab. Check the installed version exposes these metrics. No label values or credentials are stored in reports.

- **Observed** means the L2 hit-token or completed-chunk counter increased during the window. Verify the storage mount or adapter, compare against control, and corroborate with backend reads. This signal alone cannot attribute a hit to a specific request.
- **L2 token coverage** divides L2 hit tokens by requested lookup tokens minus L1 hits. Unserved tokens are the remainder, including any failed loads. It differs from the percentage of requests with hits. Loaded chunks can include prefetches. Do not subtract these from queries to infer misses.
- **Unknown** means insufficient evidence. Missing initial series, an endpoint error, changing labels or a counter reset can prevent a delta. Warm the exporter with unrelated documents and repeat using fresh trial data. A reported zero requires a valid denominator.
- For the optional cost column set `export HOURLY_USD=5.50` before each reader phase, replacing the example with the actual total hourly price of that configuration. Leave unset for unavailable. Set `CACHE_IFACE` to your Linux network interface (for example `export CACHE_IFACE=eth0`) to record total received MiB during the phase, including unrelated traffic. For retrieval latency and recomputed tokens use [LMCache tracing](https://docs.lmcache.ai/mp/observability/traces.html) and engine telemetry where available. Do not treat TTFT as retrieval time.

Record one row per configuration and repetition. Use the same measurement window for throughput and costs.

| Evidence | How to collect it |
|---|---|
| P95 TTFT, P95 TPOT, tokens/s | Reader JSON and comparison output. Missing token usage remains unavailable. Output throughput is per active reader, not fleet capacity. |
| Remote reuse | Check L2 token coverage on B against the control. Confirm reads at the backend. GPU prefix hits alone cannot prove sharing. |
| Retrieval latency | Capture P95 fetch and restore time from LMCache traces. Compare with cold prefill for the same prefix. |
| Network utilization | Measure receive-byte deltas on B, subtract background traffic and divide bits per second by link capacity. |
| Cost per million output tokens | Divide total USD for the window by generated output tokens and multiply by one million. Include GPU hosts, cache, network and allocated operator time. |

For example, use the reader's measured output tokens/s and the full hourly operating cost at sustained load. Estimated USD per million output tokens = hourly USD × 1,000,000 / (3,600 × output tokens/s). Count idle reserved capacity. For a fleet decision, replay representative traffic including cache fills, idle time and misses, then use the full fleet's billed cost and output. A primed reader alone overstates potential savings.

**Exit criteria** — Set latency and cost targets with the customer before testing. Reject incomplete runs. Require evidence of remote reads plus improvement over A and the unseen control. Compare B and C against the same targets. Include recovery from a backend failure in a dedicated test environment before rollout. Record the decision, remaining risks and rollback to A.
