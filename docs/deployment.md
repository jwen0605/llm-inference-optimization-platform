# NVIDIA Dynamo

Start with the [cloud setup](../README.md#installation-and-quick-start). Run these commands on the cloud instances over SSH.

This is an isolated, single-host lab. The official Dynamo 1.8.0 vLLM runtime contains its own Python and CUDA stack. No upstream source checkout, local vLLM installation or cloud account is required.

### Before launch

Install [Docker Engine and Compose](https://docs.docker.com/engine/install/) and [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html). Enable Docker GPU access before pulling the image.

- Use Linux with Docker Compose v2, NVIDIA Container Toolkit, an appropriate driver for the [runtime image](https://docs.nvidia.com/dynamo/v1.8.0/reference/release-artifacts), and free GPU memory. Check image and model access, disk capacity and port availability. Reserve GPUs for this experiment.
- Use a modern supported GPU host. The historical T4 test used an older standalone vLLM version. Compatibility with this Dynamo image on a T4 is unverified.
- Reserve localhost ports 8000, 8081 and 8082. Stop any conflicting lab first. Do not expose the API or metrics publicly. Only use fictional data on a trusted host.
- The benchmark additionally needs Python 3.10+ and curl on the host. The launcher itself uses Docker and Bash.

```bash
nvidia-smi
docker compose version
docker run --rm --gpus all --entrypoint python3 nvcr.io/nvidia/ai-dynamo/vllm-runtime:1.8.0 -c 'import torch; print(torch.cuda.device_count(),torch.cuda.get_arch_list())'
```

Check that the device count and supported architectures match the host. The initial image and weight downloads can take several minutes.

### Start and inspect

```bash
make dynamo-start
curl -fsS http://127.0.0.1:8000/v1/models
```

For one worker, use `WORKERS=1 make dynamo-start` instead. Each up command recreates this lab container and clears GPU caches. Override the model with `MODEL=Qwen/Qwen2.5-3B-Instruct make dynamo-start` if the GPUs have sufficient memory. Both workers use the same model. The smaller default reduces download size.

[serve.py](../deploy/dynamo/serve.py) launches one frontend and one worker per device inside one container. They share file discovery and PYTHONHASHSEED. Workers publish KV events on separate internal ZMQ ports. The KV router waits for the requested initial worker count. This tests aggregated serving with local GPU caches. It does not move KV tensors between GPUs.

[check.py](../deploy/dynamo/check.py) waits for model registration, nonempty metrics from each worker and a generated answer. The default wait budget is 900 seconds, plus an in-flight request. A successful response verifies inference. Inspect both workers and router events before claiming cache benefits.

```bash
curl -fsS http://127.0.0.1:8000/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"Qwen/Qwen2.5-0.5B-Instruct","messages":[{"role":"user","content":"The handbook grants 15 days of vacation. How many days do I get?"}],"max_tokens":40}'
```

Change the model ID if overridden. If startup fails, run `bash dynamo.sh logs`. Check the first worker error, GPU availability, model download and port conflicts. Use `make dynamo-stop` when finished. The named volume retains weights. Stopping a container does not stop cloud instance charges.

## Compare routing policies

Keep both workers, model, request count and concurrency fixed. Restart between runs to clear local state. Three handbooks avoid pairing each handbook with the same worker on a two-worker round-robin cycle.

```bash
export RESULTS="results/router-$(date +%s)"
for mode in round-robin kv; do
  for groups in 3 0; do
    ROUTER_MODE="$mode" make dynamo-start || break 2
    make dynamo-benchmark GROUPS_COUNT="$groups" || break 2
  done
done
make dynamo-stop
make dynamo-compare GROUPS_COUNT=3
make dynamo-compare GROUPS_COUNT=0
```

Each run sends four warm-ups followed by 32 streamed requests at concurrency four. Three groups reuse documents. Zero gives each request a unique document ID near the start. The chat template can still match.

Open each `$RESULTS/dynamo-*/run.json`. Check errors first, then compare `summary.p95_ttft_ms` and `summary.requests_s`. Repeat with more requests using `export REQUESTS=256` for a steadier estimate.

Inspect the worker snapshots with `grep -H 'prefix_cache_.*_total' $RESULTS/dynamo-*/*.prom`. For matching counter labels, divide the change in hit tokens by the change in queried tokens. Snapshots include warm-ups. Missing counters, resets or zero queries make the ratio inconclusive. A local hit does not prove a remote read. If higher reuse comes with worse TTFT, inspect queueing on the warm worker.
