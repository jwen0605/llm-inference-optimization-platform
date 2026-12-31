# LLM Inference Optimization Platform

**v0.1 · A reproducible lab for cache-aware inference**

When a GPU already has the right prompt in its KV cache, how long should a new request wait for that GPU? This project explores that decision with a two-worker simulator, a streaming HTTP benchmark and deployment examples for running the experiments on real hardware.

[Experiments](docs/experiments.md) · [GPU deployment](docs/deployment.md) · [Distributed cache](docs/cache.md) · [Validation and sources](docs/validation.md) · [中文入门](docs/quickstart-zh.md)

## Try it in under a minute

From the repository root, use Python 3.10+ on macOS or Linux. The three commands use the standard library, local files and a temporary loopback server. No credentials, GPU or model downloads are needed.

```bash
python3 -m lab.routing
python3 -m lab.demo
python3 -m unittest discover -v
```

The demo prints the path to an offline HTML report. Open it in a browser. Its three client loads exercise the same stream parser used for vLLM. All responses and token counts in this demo are synthetic.

### What a high cache hit rate can hide

This is a **simulation**, reproduced with `python3 -m lab.routing --seed 42`. In a burst of 200 requests sharing one prefix, strict affinity sends every request to the first warm worker.

| Routing policy | Hits / 200 | Requests per worker | P95 queue, simulated ms | P95 TTFT, simulated ms |
|---|---:|---:|---:|---:|
| Round robin | 197 | 100 / 100 | 0 | 26 |
| Prefer any cache hit | 199 | 200 / 0 | 3,196 | 3,201 |
| Minimize queue + prefill | 198 | 102 / 98 | 7 | 22 |

One additional cache miss allows the second worker to take load. The cost model is intentionally simple. These values describe the simulator only. They do not measure NVIDIA Dynamo, cloud savings or GPU throughput.

## Architecture

Each branch is a **separate experiment**. Run one serving path at a time on port 8000.

```mermaid
flowchart TD
    B["Python streaming client"] --> A["Single GPU · vLLM"]
    B --> D["Dynamo Frontend · KV Router"]
    B --> C["vLLM · LMCache MP connector"]
    D --> W1["Worker 0 · GPU KV"]
    D --> W2["Worker 1 · GPU KV"]
    W1 -. "cache events" .-> D
    W2 -. "cache events" .-> D
    C --> H["LMCache · host RAM"]
    H -. "optional L2" .-> E["ElastiCache for Valkey"]
    P["Prometheus"] -->|scrape| A
    G["Grafana"] --> P
```

| Question | Implementation | Status |
|---|---|---|
| What happens under hot or unique prefixes? | [Routing replay](lab/routing.py) with bounded LRU caches | Local tests passed |
| How do I measure time to first token and goodput? | [Streaming client](lab/bench.py), [HTML comparison](lab/compare.py) | Tested with synthetic SSE |
| Does automatic prefix caching help on one T4? | [Compose](compose.yaml) and [concurrency sweep](lab/sweep.sh) | GPU measurement required |
| Can a frontend choose a warm replica? | [Two-GPU NVIDIA Dynamo example](deploy/dynamo/compose.yaml) | Upstream launch integration, unrun |
| Can evicted KV blocks be reused? | [LMCache MP](deploy/lmcache/server.py) with optional Valkey L2 | Configuration tested offline |
| How do I operate it? | [Prometheus and Grafana](deploy/monitoring), [Kubernetes](deploy/k8s), [Terraform](deploy/terraform) | Deployment scaffolds |

## Benchmark a running server

For an existing local vLLM server, export the API key in the client shell. Use a private SSH tunnel for a remote server. Start small.

```bash
python3 -m lab.bench --model qwen-3b --requests 8 --concurrency 1 \
  --warmup 1 --label smoke --out results/smoke.json
python3 -m lab.compare results/smoke.json --out results/smoke.html
```

Run `python3 -m lab.bench --help` for workload controls. Use `--key-env OPENAI_API_KEY` only if that variable holds the intended local credential. The client records aggregate statistics and per-request timing without prompt text, model responses, endpoint addresses or credentials.

## Scope

This release contains a working local lab and infrastructure examples. No GPU performance claim, production SLA or savings estimate is bundled. The GPU environments are deliberately independent. A fresh checkout makes no calls to AWS. The Terraform module defaults to zero managed resources.

The [MIT license](LICENSE) covers original repository code. Model weights, vendor images and upstream code retain their own licenses. Review [publication checks](docs/validation.md) before pushing.
