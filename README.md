# LLM Inference Optimization Platform

**How can an enterprise serve more AI users without continually adding GPUs?**

This case study explores how to reduce response times and GPU costs by reusing work across requests. Follow the [10 labs](workshop/README.md) without running code, or jump to the [T4 benchmarks](docs/t4.md) and [architecture](#reference-architecture).

## One handbook, three questions

Imagine a company with 10,000 employees. HR updates a 100-page handbook. As questions pour in, the internal assistant gets slower and the team considers buying more GPUs.

A round-robin load balancer spreads requests evenly, but it cannot see which GPU has already processed the handbook. With isolated caches, three workers can do the same expensive calculation three times.

| Employee | Question | Before · Round robin | After · Cache-aware routing |
|---|---|---|---|
| A | How many vacation days do I get? | GPU 1 reads the handbook. | GPU 1 processes it and keeps reusable calculations. |
| B | How do I request sick leave? | GPU 2 reads it again. | If GPU 1 has a short queue, reuse its work. |
| C | What is the parental leave policy? | GPU 3 reads it again. | If GPU 1 is busy, compare the cost of fetching cached data with processing the text locally. |

Each employee gets a fresh answer. The example assumes the same authorized text appears at the start of each prompt, fits the model and remains cached. In a retrieval system, send only relevant passages the employee can access.

## What you will learn

- [Measure the bottleneck](workshop/01.md). Separate time spent waiting, reading the prompt and generating the answer.
- [Reuse calculations](workshop/04.md). See how a key-value (KV) cache helps within one answer and how matching prefixes enable reuse across requests.
- [Choose a worker](workshop/06.md). Decide when an idle GPU beats a busy one with a cache hit.
- [Scale across hosts](workshop/07.md). Compare local memory, shared storage and [cloud options](docs/cache.md#distributed-kv-cache-options).
- [Make a capacity recommendation](workshop/10.md). Weigh latency, throughput and cost before adding GPUs.

## What one Tesla T4 showed

Two earlier experiments used Qwen2.5-3B on Tencent Cloud. They answer different questions.

| Experiment | Baseline | Change | Finding |
|---|---|---|---|
| Generate 100 tokens after 1,024 input tokens | Cache off · 33.31 s | Cache on · 3.85 s | **8.65× speedup** within one answer |
| Serve 512 input and 200 output tokens per request | 1 client · 38.68 output tokens/s | 8 clients · 233.84 output tokens/s | **6.05× aggregate throughput** |
| Wait for the first token in that serving test | 1 client · 181 ms P95 | 8 clients · 1,121 ms P95 | The higher load missed a one-second target |

**Capacity decision** — If 95% of requests must start receiving text within one second, test two and four concurrent clients next. The original samples were small. [See measurements and limitations](docs/t4.md).

The benchmark client uses a short fictional handbook. The 100-page scenario is illustrative. The single-GPU tests did not measure multi-host cache reuse, Dynamo performance or production cost savings.

## Reference architecture

![Proposed AWS design with a Dynamo frontend, vLLM workers, host RAM and optional shared KV storage](docs/architecture.png)

**NVIDIA Dynamo** selects a worker based on cache overlap and load. **vLLM** generates the answer. **LMCache** can move cached calculations into host memory and connect to a shared backend. The repository includes separate [deployment examples](docs/deployment.md) for evaluating these components.

## Three engineering trade-offs

1. **Add GPUs or optimize first?** Measure how many requests per second meet the latency target. Reduce repeated prompt processing and retest at peak load. Add capacity if GPU saturation still prevents the service from meeting demand.
2. **Cache hit or shorter queue?** GPU 1 has a hit but a 500 ms queue. GPU 2 can start now and process the prompt in 200 ms. With other costs equal, GPU 2 saves at least 300 ms.
3. **Local or distributed cache?** Compare the full retrieval time with the time saved by avoiding computation.

| Storage tier | Why use it? | What to watch |
|---|---|---|
| GPU VRAM | Fastest access during generation | Capacity competes with model weights |
| CPU RAM | More space on the same host | Transfer time back to the GPU |
| Local NVMe | Lower cost per stored byte in many deployments | Disk latency and host locality |
| Distributed cache | Reuse across machines | Network delay, storage cost and operations |

## Try it on a laptop

From the project root, run the routing simulation with Python 3.10 or newer. No GPU or downloads are required once you have the repo.

```bash
python3 -m lab.routing
```

In the **burst** rows, compare how 200 requests split between workers. Always preferring a hit sends all 200 to one worker. Considering queue time splits them 102 / 98. These are [simulated results](docs/experiments.md).

[All labs](workshop/README.md) · [Run a GPU test](docs/deployment.md) · [Compare cloud backends](docs/cache.md#distributed-kv-cache-options) · [MIT license](LICENSE)
