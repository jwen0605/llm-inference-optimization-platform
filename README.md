# Enterprise LLM inference · Is a shared KV cache worth the cost?

An enterprise is scaling a self-hosted vLLM assistant across GPU instances. Employees ask different questions about the same long documents. When the next request lands on another GPU, the model may process the entire document again.

**The customer decision** — Keep GPU-local caching, operate shared storage, or pay for a managed cache? This proof of concept tests whether faster first responses justify the extra network, storage and operations costs.

## Measured results · Single-GPU KV cache

**At 1,024 input tokens, generating 100 tokens took 3.85 seconds with KV cache enabled, down from 33.31 seconds.** That is an 8.65× speedup and an 88.43% reduction in median generation time.

| Input tokens | Cache off | Cache on | Speedup | Latency reduction |
|---:|---:|---:|---:|---:|
| 128 | 6.65 s | 3.62 s | 1.84× | 45.59% |
| 512 | 18.15 s | 3.68 s | 4.93× | 79.73% |
| 1,024 | 33.31 s | 3.85 s | **8.65×** | **88.43%** |

Tencent Cloud · one NVIDIA Tesla T4 (16 GB) · Qwen2.5-3B FP16 · PyTorch / Transformers · three runs per setting. Percentages come from the original benchmark output. Displayed times are rounded.

**What changed?** With `use_cache=True`, the model reused attention keys and values from earlier tokens while generating a single answer. The longer the input, the more repeated computation it avoided in this test.

**What remains to measure?** All three configurations below already use local KV caching. The two-host experiment measures the *additional* benefit of reusing a prefix across machines. Distributed results are pending. The 8.65× figure applies only to the single-GPU test.

## Three configurations, one workload

| Run | Where reusable attention keys and values live | Question |
|---|---|---|
| A · GPU baseline | vLLM prefix cache on each GPU | What does repeated prefill cost when traffic changes hosts? |
| B · Self-managed | GPU + LMCache host RAM + shared filesystem | Can a second host reuse blocks at an acceptable operating cost? |
| C · Managed | GPU + LMCache host RAM + a managed distributed cache | Is the managed service worth its price for a small operations team? |

LMCache runs on both hosts in B and C. Only the shared storage changes. Local RAM or NVMe alone cannot share blocks across machines.

## Trade-offs

| Decision | Benefit | Cost or risk |
|---|---|---|
| Stay GPU-local | Fast hits with no network dependency | Another replica may repeat the entire prefill |
| Route to a warm GPU with Dynamo | Reuse existing blocks without transferring them | A long queue can erase the gain |
| Share a filesystem | Control placement, capacity and portability | Your team owns performance, cleanup and recovery |
| Use a managed cache | Delegate backend maintenance and availability tasks | Service charges, network dependency and provider-specific integration |

**When does sharing pay off?** If a cold worker needs 200 ms to recompute a prefix, a 70 ms fetch and restore could save 130 ms. At 250 ms, recomputing wins. These are illustrative timings. Include queue time, misses and storage charges in the final decision.

Start with the GPU baseline. Add sharing only if remote reads improve P95 time to first token at the required throughput. Choose between self-managed and managed storage by comparing total cost per million output tokens, including operator time. If neither meets the target, keep the baseline or test routing alone.

## How the request travels

![Enterprise requests pass through a gateway to NVIDIA Dynamo on Amazon EKS. GPU replicas run vLLM with local KV cache and LMCache in host RAM. A shared ElastiCache tier connects the hosts.](docs/architecture.png)

**Blue lines show routing.** NVIDIA Dynamo can favor a worker that already has a matching prefix, subject to queue pressure. **Green lines show data movement.** A different worker can load stored attention tensors and generate a fresh answer.

The diagram uses Amazon EKS and ElastiCache as one deployment example. The controlled experiment calls two workers directly so routing cannot hide a remote miss. The [Dynamo routing experiment](docs/deployment.md) runs separately. This project does not provision EKS, a gateway or storage.

## Installation

Download or clone the repository and open its root directory. Pick the experiment that matches your hardware.

**One Linux host · NVIDIA Dynamo routing.** Install the NVIDIA driver, [Docker Engine and Compose](https://docs.docker.com/engine/install/), [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html), curl and Python 3.10+. Configure Docker for GPU access. The launcher pulls the Dynamo runtime and model.

```bash
nvidia-smi
docker compose version
WORKERS=1 bash dynamo.sh up
curl -fsS http://127.0.0.1:8000/v1/models
bash dynamo.sh down
```

One GPU checks inference. Use [two GPUs to compare routing policies](docs/deployment.md#compare-routing-policies).

**Two Linux hosts · Distributed KV cache.** [Install vLLM and LMCache on both machines](docs/poc.md#installation), download identical model weights and set the local credentials. Then select a backend.

| Run | Additional setup | Start the engine on each host |
|---|---|---|
| A | No cache server | `bash deploy/lmcache/engine.sh gpu` |
| B | [Mount shared storage and start LMCache](docs/cache.md#self-managed-shared-l2) | `bash deploy/lmcache/engine.sh lmcache` |
| C | [Connect the managed cache and start LMCache](docs/cache.md#optional-shared-l2-on-aws) | `bash deploy/lmcache/engine.sh lmcache` |

## Run the customer PoC

1. [Prepare two GPU hosts and select A, B or C](docs/poc.md). Keep the model, precision, hardware and workload fixed.
2. Prime 32 fictional handbooks on host A. Ask new questions about those same handbooks on a cold host B. Repeat with unseen documents.
3. Compare first-token latency, generation speed and backend reads. [Calculate the cost per million output tokens](docs/poc.md#decision-record) before selecting a provider.

After all three runs, execute `python3 -m lab.compare` on host B. It prints a Markdown table with P95 TTFT and TPOT reductions and output throughput change relative to the GPU-local baseline. Positive percentages indicate improvement. Negative values indicate a regression. Verify remote reads before attributing changes to shared caching.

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
