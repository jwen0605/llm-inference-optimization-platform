# LLM Inference Optimization Platform

**How can an enterprise serve more AI users without continually adding GPUs?**

A company with 10,000 employees uses an AI assistant for HR policies, technical manuals and product information. After a policy update, people wait longer for answers. Before approving more GPUs, the infrastructure team investigates how often the system processes the same pages.

[Read in Chinese](workshop/start-zh.md) · [Explore all 10 decisions](workshop/README.md) · [Measured T4 results](docs/t4.md)

## Three employees, one 100-page handbook

This is an illustrative case. Assume each authorized request starts with the same handbook tokens, the context fits the model, and the first request has already populated its cache.

| Employee | Question | Before · round robin, cold replicas | After · cache-aware placement |
|---|---|---|---|
| A | How many vacation days do I get? | GPU 1 processes the handbook | GPU 1 processes and caches eligible blocks |
| B | How do I request sick leave? | GPU 2 processes it again | Reuse GPU 1 if its queue is short |
| C | What is the parental leave policy? | GPU 3 processes it again | If GPU 1 is busy, fetch shared blocks or recompute on an idle worker |

**Why costs rise.** Independent caches leave work stranded on one host. A load balancer that cannot see cache state may send repeated text to cold workers. Repeated processing consumes GPU time, queues grow and users wait. Extra replicas cost money and can start with empty caches.

**What changes.** NVIDIA Dynamo considers both cache overlap and current load. vLLM generates each employee’s own answer. LMCache can move reusable calculations into host RAM, and a shared backend can make them available to other servers.

If a retrieval system sends different passages, shared prefixes may be short. Retrieve only relevant, authorized text first. Never send an entire handbook just to improve the hit rate.

## Three decisions before adding GPUs

| Decision | Example | Recommendation |
|---|---|---|
| Add capacity or optimize first? | Long prompts repeat during the morning peak. | Measure repeated prefill and goodput. Optimize and retest before adding replicas. |
| Prefer a cache hit or a shorter queue? | GPU 1 waits 500 ms. Idle GPU 2 can recompute in 200 ms. | With other costs equal, GPU 2 saves at least 300 ms. |
| Keep blocks local or share them? | A remote read costs 40 ms versus 100 ms to recompute. | Share if the full transfer path stays faster and its cost is justified. |

## Reference architecture

![Dynamo selects GPU workers on EKS, with optional shared KV storage](docs/architecture.png)

| Cache tier | Benefit | Cost or limit |
|---|---|---|
| GPU VRAM | Immediate access for active requests | Limited space alongside model weights |
| CPU RAM | More local capacity | Host-to-GPU transfer |
| Local NVMe | More storage per dollar in many deployments | Disk I/O and host locality |
| Distributed cache | Reuse across hosts | Network latency, infrastructure and operations |

The AWS diagram is a design proposal. The lab provides separate component examples. The 100-page scenario was not run on the T4 with its 4,096-token limit.

## What one Tesla T4 showed

Two separate experiments on Tencent Cloud with Qwen2.5-3B illustrate different decisions.

**1. Reuse work during generation.** With 1,024 input tokens and 100 output tokens, enabling the KV cache cut median generation time from **33.31 s to 3.85 s**. This measured reuse within a single answer. Cross-request reuse needs its own test.

**2. Balance throughput and waiting time.** With vLLM, increasing concurrency from 1 to 8 produced about **6× more output tokens per second** across all users. The wait for the first token also grew.

| Concurrent requests | Combined output | P95 time to first token |
|---:|---:|---:|
| 1 | 38.68 tokens/s | 181 ms |
| 8 | 233.84 tokens/s | 1,121 ms |

If the goal is for 95% of requests to start answering within one second, the 8-request run missed it. **Test 2 and 4 concurrent requests next** before deciding whether to buy another GPU. These are small samples. [See the original lab measurements and limits](docs/t4.md).

These experiments measured one GPU. The routing simulator uses invented timing assumptions. The proposed multi-host design still needs a live test.

## What you will learn

| Lab | Topic | Decision |
|---|---|---|
| 01 | [LLM Inference · Where does the time go?](workshop/01.md) | What should you investigate first? |
| 02 | [vLLM · Keep the model ready](workshop/02.md) | Should a fresh process load the model again? |
| 03 | [Performance Benchmark · How much traffic can one GPU handle?](workshop/03.md) | How many requests arrive together? |
| 04 | [KV Cache · Reuse work within one answer](workshop/04.md) | Must it compute all earlier keys and values again? |
| 05 | [Prefix Caching · Reuse the handbook](workshop/05.md) | Which parts of the handbook can different requests reuse? |
| 06 | [KV-aware Routing · Wait or recompute?](workshop/06.md) | Is waiting 500 ms worth a cache hit? |
| 07 | [Distributed KV Cache · When should workers share?](workshop/07.md) | When is a network read faster than recomputing? |
| 08 | [Observability · Is the GPU overloaded?](workshop/08.md) | Should the on-call engineer scale immediately? |
| 09 | [Kubernetes · What changes with a second replica?](workshop/09.md) | Will changing replicas from one to two double useful capacity? |
| 10 | [Cost Optimization · Buy GPUs or optimize first?](workshop/10.md) | What evidence should you bring? |

**No setup required to read.** Each chapter opens with the business problem, the proposed change and how to judge it. Commands are optional. [Choose a practical exercise](workshop/README.md#optional-practice).

## Distributed KV cache options

The diagram uses AWS as an example. Choose one path based on who should operate the cache and where your GPUs run.

| Environment | Example stack | Who operates the cache? |
|---|---|---|
| AWS | vLLM + LMCache + [ElastiCache for Valkey](https://docs.aws.amazon.com/AmazonElastiCache/latest/dg/distributed-kv-caching.html) | AWS manages the specialized cache cluster. You run LMCache. |
| Tencent Cloud | vLLM + [FlexKV](https://github.com/taco-project/FlexKV) on GPU hosts | You run Tencent's open-source cache manager and configure shared storage or peer transfer. |
| Google Cloud | LMCache + [Bigtable](https://docs.lmcache.ai/mp/l2_storage/bigtable.html) or [Managed Lustre](https://cloud.google.com/blog/products/storage-data-transfer/choosing-google-cloud-managed-lustre-for-your-external-kv-cache) | Google manages storage. You configure KV reuse. |
| Alibaba Cloud | [PAI FlashKV](https://www.alibabacloud.com/help/en/pai/inferx-kv-cache) | PAI provides a dedicated service for supported deployments. |
| Azure, other clouds or on-premises | LMCache + [Mooncake Store](https://docs.lmcache.ai/kv_cache/mooncake.html) | You deploy and operate the distributed cache. |

Only AWS has an optional cloud adapter example in this repository. The other rows are design alternatives. FlexKV and FlashKV change the integration above the storage layer too. A generic Redis or Valkey endpoint alone cannot enable cross-worker KV reuse.

[Distributed cache guide](docs/cache.md) · [Validation record](docs/validation.md) · [MIT license](LICENSE)
