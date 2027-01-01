# Enterprise LLM Inference Optimization

**Can an enterprise serve more users on its existing GPUs?**

This project tests three ways to reduce repeated work in long-context inference. Reuse attention state during generation, route requests to a warm GPU with NVIDIA Dynamo, or share KV blocks across hosts with LMCache.

[Measured results](#benchmark-results) · [Cost calculator](#cost-and-break-even) · [Quick start](#installation-and-quick-start) · [Experiments](#reproduce-the-experiments)

## Business problem

Adding replicas can shorten queues while spreading related requests across separate GPU caches. Before buying more GPUs, measure how much time the fleet spends processing documents it has already seen. If generating new tokens dominates latency, sharing input prefixes may do little.

## Enterprise use case

Imagine an HR assistant for 10,000 employees. Three employees have access to the same handbook. Each request starts with the same exact handbook tokens and ends with a different question.

| Employee | Question | What can be reused? |
|---|---|---|
| Alice | How many vacation days do I get? | The first request builds the handbook cache. |
| Ben | How do I request sick leave? | Matching handbook blocks can be reused. |
| Cara | What is the parental leave policy? | The same blocks can serve another new answer. |

The model still generates each answer. Similar meaning alone does not guarantee a hit. Keep authorization boundaries intact and isolate cache namespaces across trust domains.

## Before and after

### Before · Independent GPU caches

![Round-robin routing sends three questions to separate GPUs that each process the same handbook.](docs/before.png)

### After · Cache-aware routing and optional shared storage

![Enterprise requests pass through a gateway to NVIDIA Dynamo on Amazon EKS. GPU replicas run vLLM with local KV cache and LMCache in host RAM. A shared ElastiCache tier connects the hosts.](docs/architecture.png)

## How it works

**Blue lines show routing.** NVIDIA Dynamo can favor a worker that already has a matching prefix, subject to queue pressure. **Green lines show data movement.** A different worker can load stored attention tensors and generate a fresh answer.

The diagram uses Amazon EKS and ElastiCache as one deployment example. The controlled experiment calls two workers directly so routing cannot hide a remote miss. The [Dynamo routing experiment](docs/deployment.md) runs separately. This project does not provision EKS, a gateway or storage.

## Benchmark results

| Experiment | Comparison | Evidence |
|---|---|---|
| 1 · Single GPU | Generation with KV cache off vs. on | Historical T4 measurements below |
| 2 · Routing | Round-robin vs. Dynamo KV-aware routing | Live test included, results pending |
| 3 · Storage | GPU-local vs. self-managed vs. managed | Two-host procedure included, results pending |

### Single-GPU measurements

**At 1,024 input tokens, generating 100 tokens took 3.85 seconds with KV cache enabled, down from 33.31 seconds.** That is an 8.65× speedup and an 88.43% reduction in median generation time.

| Input tokens | Cache off | Cache on | Speedup | Latency reduction |
|---:|---:|---:|---:|---:|
| 128 | 6.65 s | 3.62 s | 1.84× | 45.59% |
| 512 | 18.15 s | 3.68 s | 4.93× | 79.73% |
| 1,024 | 33.31 s | 3.85 s | **8.65×** | **88.43%** |

Tencent Cloud · one NVIDIA Tesla T4 (16 GB) · Qwen2.5-3B FP16 · PyTorch / Transformers · three runs per setting. Percentages come from the original benchmark output. Displayed times are rounded.

**What changed?** With `use_cache=True`, the model reused attention keys and values from earlier tokens while generating a single answer. The longer the input, the more repeated computation it avoided in this test.

**What remains to measure?** All three storage configurations already use local KV caching. The two-host experiment measures the *additional* benefit of reusing a prefix across machines. Distributed results are pending. The 8.65× figure applies only to the single-GPU test.

### Three storage configurations, one workload

| Run | Where reusable attention keys and values live | Question |
|---|---|---|
| A · GPU baseline | vLLM prefix cache on each GPU | What does repeated prefill cost when traffic changes hosts? |
| B · Self-managed | GPU + LMCache host RAM + shared filesystem | Can a second host reuse blocks at an acceptable operating cost? |
| C · Managed | GPU + LMCache host RAM + a managed distributed cache | Is the managed service worth its price for a small operations team? |

LMCache runs on both hosts in B and C. Only the shared storage changes. Local RAM or NVMe alone cannot share blocks across machines.

## Cost and break-even

**Illustrative scenario only.** Assume load tests show six GPUs with shared caching can serve the same traffic at the same P95 latency as eight GPUs without sharing. The single-GPU speedup above cannot establish that capacity.

| Monthly USD | Eight GPUs | Six GPUs with sharing |
|---|---:|---:|
| GPU capacity at $1,000 per GPU | $8,000 | $6,000 |
| Shared cache | $0 | $800 |
| Additional network | $0 | $200 |
| Total | $8,000 | $7,000 |

At these hypothetical rates the savings are **$1,000 per month** or **$12,000 per year**. Storage breaks even at $1,800 per month after network charges. If seven GPUs are needed, the same cache and network costs consume all savings.

Run `make cost` to reproduce the example. Supply real monthly prices and a one-time setup cost with Python 3.

```bash
python3 cost_calculator.py --before 8 --after 6 --gpu 1000 --cache 800 --network 200 --ops 300 --setup 2800
```

Year-one ROI divides first-year net savings by setup plus twelve months of additional cache, network and operations costs. Payback divides setup by monthly savings. A negative cache budget means even free storage cannot cover the other recurring costs.

## Trade-offs

| Decision | Benefit | Cost or risk |
|---|---|---|
| Stay GPU-local | Fast hits with no network dependency | Another replica may repeat the entire prefill |
| Route to a warm GPU with Dynamo | Reuse existing blocks without transferring them | A long queue can erase the gain |
| Offload to CPU RAM | Retain more blocks on the host | PCIe copies add latency |
| Spill to local NVMe | Lower cost per GB | Slower reads and no cross-host reuse by itself |
| Share a filesystem | Control placement, capacity and portability | Your team owns performance, cleanup and recovery |
| Use a managed cache | Delegate backend maintenance and availability tasks | Service charges, network dependency and provider-specific integration |

**When does sharing pay off?** If a cold worker needs 200 ms to recompute a prefix, a 70 ms fetch and restore could save 130 ms. At 250 ms, recomputing wins. These are illustrative timings. Include queue time, misses and storage charges in the final decision.

Start with the GPU baseline. Add sharing only if remote reads improve P95 time to first token at the required throughput. Choose between self-managed and managed storage by comparing total cost per million output tokens, including operator time. If neither meets the target, keep the baseline or test routing alone.

## Distributed cache options

| Provider | Technology | Integration in this repo |
|---|---|---|
| Tencent Cloud | FlexKV with shared storage or peer transfer | Self-managed alternative |
| Google Cloud | Bigtable or Managed Lustre | Storage alternatives |
| Alibaba Cloud | PAI FlashKV | Platform-specific alternative |
| AWS | ElastiCache for Valkey with distributed KV caching | Optional LMCache adapter configuration |
| Azure, other clouds or on premises | Mooncake Store with LMCache | Self-managed alternative |

[Compare providers and configure storage](docs/cache.md). The lab includes a filesystem adapter and an AWS adapter. No cloud resources are provisioned. These backends have different connector requirements.

**Validation** — The tests cover command construction, cache settings and streaming measurements. GPU performance and cross-host hits must be verified on your hardware.

## Installation and quick start

Download or clone the repository and open its root directory. Use GNU Make and Python 3.10+. On a laptop, run `make test` and `make cost` without a GPU.

**One Linux host · NVIDIA Dynamo routing.** Install the NVIDIA driver, [Docker Engine and Compose](https://docs.docker.com/engine/install/), [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html), curl and Python 3.10+. Configure Docker for GPU access. The launcher pulls the Dynamo runtime and model.

```bash
nvidia-smi
docker compose version
make install
make start WORKERS=1
curl -fsS http://127.0.0.1:8000/v1/models
make stop
```

Here `make install` checks prerequisites and pulls the Dynamo image. One GPU checks inference. Use [two GPUs to compare routing policies](docs/deployment.md#compare-routing-policies).

**Two Linux hosts · Distributed KV cache.** [Install vLLM and LMCache on both machines](docs/poc.md#installation), download identical model weights and set the local credentials. Then select a backend.

| Run | Additional setup | Start the engine on each host |
|---|---|---|
| A | No cache server | `bash deploy/lmcache/engine.sh gpu` |
| B | [Mount shared storage and start LMCache](docs/cache.md#self-managed-shared-l2) | `bash deploy/lmcache/engine.sh lmcache` |
| C | [Connect the managed cache and start LMCache](docs/cache.md#optional-shared-l2-on-aws) | `bash deploy/lmcache/engine.sh lmcache` |

## Reproduce the experiments

### 1 · Single GPU

Use an idle CUDA GPU with room for the model and activations. Stop the serving lab first. In a separate Python virtual environment with [CUDA-enabled PyTorch](https://pytorch.org/get-started/locally/) installed, run the following.

```bash
python3 -m pip install 'transformers>=4.45,<5' safetensors
make local
```

Use `make local MODEL_ID="$HOME/ai-platform-lab/models/qwen-3b"` for existing weights. The script alternates cache settings, warms each once, times three runs each with CUDA synchronization and prints medians. It recreates the protocol with a new fixed prompt. Model revision, software and hardware can change results.

### 2 · Dynamo routing

On two GPUs after `make install`, compare fresh workers with three repeated document prefixes. Repeat both modes with `make benchmark GROUPS_COUNT=0` for unique documents.

```bash
make start ROUTER_MODE=round-robin
make benchmark
make stop
make start ROUTER_MODE=kv
make benchmark
make stop
```

[Read the TTFT and worker counter results](docs/deployment.md#compare-routing-policies). The routing test uses a smaller default model than the T4 test. Compare policies within this experiment only.

### 3 · Cross-host reuse

1. [Prepare two GPU hosts and select A, B or C](docs/poc.md). Keep the model, precision, hardware and workload fixed.
2. Prime 32 fictional handbooks on host A. Ask new questions about those same handbooks on a cold host B. Repeat with unseen documents.
3. Compare first-token latency, generation speed and backend reads. [Calculate the cost per million output tokens](docs/poc.md#decision-record) before selecting a provider.

After all three runs, execute `make compare` on host B. It prints a Markdown table with P95 TTFT and TPOT reductions and output throughput change relative to the GPU-local baseline. Positive percentages indicate improvement. Negative values indicate a regression. Verify remote reads before attributing changes to shared caching.
