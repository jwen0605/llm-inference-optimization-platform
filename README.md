# LLM Inference Optimization Platform

**Can one GPU serve more people without making them wait too long?**

Three employees ask an AI assistant about vacation, sick leave and parental leave. Each question starts with the same employee handbook. Processing those pages repeatedly takes time. Reusing the calculations can help, but sending everyone to the same busy GPU can create a queue.

This lab helps you decide **when to reuse work, when to send a request elsewhere, and when to add GPUs**.

[中文入门](docs/quickstart-zh.md) · [T4 results](docs/t4.md) · [Cloud options](#distributed-kv-cache-options) · [Deployment](docs/deployment.md)

## Hands-on workshop

**[Start with Lab 01](workshop/01.md)** or [choose a learning path](workshop/README.md). No GPU? Try 01, 04, 06, 07 and 10 with Python 3.10+.

| Lab | What you will do | Environment |
|---|---|---|
| 01 | [Follow one AI request](workshop/01.md) | Laptop |
| 02 | [Serve a model with vLLM](workshop/02.md) | 1 GPU |
| 03 | [Find the concurrency limit](workshop/03.md) | 1 GPU |
| 04 | [Understand the KV cache](workshop/04.md) | Laptop |
| 05 | [Test automatic prefix caching](workshop/05.md) | 1 GPU |
| 06 | [Route to the right GPU](workshop/06.md) | Laptop |
| 07 | [Plan a shared KV cache](workshop/07.md) | Offline |
| 08 | [Diagnose slow responses](workshop/08.md) | Live endpoint |
| 09 | [Inspect Kubernetes deployment](workshop/09.md) | Laptop + kubectl |
| 10 | [Decide whether to scale](workshop/10.md) | Laptop |

## What you will learn

| Question | What to look for |
|---|---|
| Why does a long prompt take time? | **Prefill** processes the input. **Decode** generates the answer one token at a time. |
| What can be reused? | A **KV cache** saves intermediate calculations. **Prefix caching** lets different requests reuse matching opening tokens. |
| Which GPU should answer? | **Cache-aware routing** weighs time saved by reuse against time spent waiting in line. |
| When should you add capacity? | Measure how many requests meet the response-time target per second (**goodput**) and compare the cost of meeting that target. |

## What one Tesla T4 showed

Two separate experiments on Tencent Cloud with Qwen2.5-3B illustrate different decisions.

**1. Reuse work during generation.** With 1,024 input tokens and 100 output tokens, enabling the KV cache cut median generation time from **33.31 s to 3.85 s**. This measured reuse within a single answer. Cross-request reuse needs its own test.

**2. Balance throughput and waiting time.** With vLLM, increasing concurrency from 1 to 8 produced about **6× more output tokens per second** across all users. The wait for the first token also grew.

| Concurrent requests | Combined output | P95 time to first token |
|---:|---:|---:|
| 1 | 38.68 tokens/s | 181 ms |
| 8 | 233.84 tokens/s | 1,121 ms |

If the goal is for 95% of requests to start answering within one second, the 8-request run missed it. **Test 2 and 4 concurrent requests next** before deciding whether to buy another GPU. These are small samples. [See the original lab measurements and limits](docs/t4.md).

## Try the routing decision without a GPU

Which GPU wins if a busy one has the handbook cached and an idle one must read it again?

| Simulated choice | Queue | Processing | First token |
|---|---:|---:|---:|
| Busy GPU with cached context | 90 ms | 5 ms | 95 ms |
| Idle GPU with no cached context | 0 ms | 65 ms | **65 ms** |

Here the idle GPU answers 30 ms sooner. The numbers are illustrative. The simulator below explores the same decision over 200 requests.

From the project folder, choose any command with Python 3.10+. No cloud account or additional packages are required.

| I want to… | Command | What to check |
|---|---|---|
| Compare routing strategies | `python3 -m lab.routing` | In **burst**, compare the worker split and first-token wait. |
| See a sample report | `python3 -m lab.demo` | Open the printed HTML path. It uses simulated replies at 1, 4 and 8 concurrent clients. |
| Check the code | `python3 -m unittest discover -v` | The last line says **OK** when all tests pass. |

[Experiment guide](docs/experiments.md) · [Benchmark a real vLLM server](docs/deployment.md)

## How a request travels through the system

![AWS reference design with Dynamo routing to GPU replicas and an optional shared cache](docs/architecture.png)

1. **Receive the question.** An AI agent sends a request through the gateway to NVIDIA Dynamo on Amazon EKS.
2. **Choose a GPU.** Dynamo considers which worker has already processed the prompt’s opening text and how busy each worker is.
3. **Generate the answer.** vLLM runs the model. Its KV cache stores intermediate calculations for previously processed tokens. Each user still gets a newly generated answer.
4. **Reuse work across hosts.** LMCache can keep those calculations in host memory. An optional shared cache in Amazon ElastiCache for Valkey lets other hosts retrieve them when that saves time.

This diagram shows a proposed AWS design. The repository provides separate experiments for its components. It does not deploy the entire diagram in one step.

**Where should cached data live?** Start with fast, limited GPU memory. Host RAM and local SSD can hold more data but take time to read. For multiple hosts, measure whether fetching shared data over the network is faster and cheaper than processing the prompt again.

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
