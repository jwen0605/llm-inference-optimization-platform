# LLM Inference Optimization Platform

**How can an AI assistant start answering sooner when many users ask about the same document?**

Imagine two employees asking different questions about the same long shipping policy. If both prompts begin with the same policy text, a GPU may be able to reuse work from the first request. But if that GPU is busy, a second GPU could answer sooner even if it has to process the policy again.

This project lets you explore that trade-off on a laptop and measure response times on a real model server.

[中文入门](docs/quickstart-zh.md) · [Experiment guide](docs/experiments.md) · [Deployment guide](docs/deployment.md)

## How a request travels through the system

![AWS reference design with Dynamo routing to GPU replicas and an optional shared cache](docs/architecture.png)

1. **Receive the question.** An AI agent sends a request through the gateway to NVIDIA Dynamo on Amazon EKS.
2. **Choose a GPU.** Dynamo considers which worker has already processed the prompt’s opening text and how busy each worker is.
3. **Generate the answer.** vLLM runs the model. Its KV cache stores intermediate calculations for previously processed tokens. Each user still gets a newly generated answer.
4. **Reuse work across hosts.** LMCache can keep those calculations in host memory. An optional shared cache in Amazon ElastiCache for Valkey lets other hosts retrieve them when that saves time.

This diagram shows a proposed AWS design. The repository provides separate experiments for its components. It does not deploy the entire diagram in one step.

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

## Try one experiment

With Python 3.10 or newer, open a terminal in the project folder and run this command. No GPU, cloud account or packages are needed.

```bash
python3 -m lab.routing
```

Look at the three **burst** rows. They replay the same 200 requests across two simulated workers.

| Strategy | How requests split | What happened |
|---|---:|---|
| Round robin | 100 / 100 | The workers took turns. |
| Prefer a cache hit | 200 / 0 | One worker handled everything while the other sat idle. |
| Consider wait time and cache hits | 102 / 98 | The second worker took traffic as the queue grew. |

The last strategy gave up one cache hit and shortened the queue. These numbers come from a teaching simulation with fictional timings. [See the assumptions](docs/experiments.md).

## Two optional commands

| Command | When to use it | What you get |
|---|---|---|
| `python3 -m lab.demo` | You want to see a benchmark report without a GPU. | A temporary local server sends simulated replies. Open the printed HTML file to compare 1, 4 and 8 concurrent clients. |
| `python3 -m unittest discover -v` | You changed the code and want to check it. | Python finds and runs the automated tests. Each test prints its status. A successful run ends with **OK**. |

When reading the report, check **Success** first. **TTFT** measures the wait for the first piece of text. **P95 TTFT** tells you how quickly 95% of successful requests started receiving text.

## Run on real hardware

| What you have | Where to start |
|---|---|
| One GPU or a running vLLM server | [Compare prefix caching on and off](docs/experiments.md) |
| Two GPUs | [Try NVIDIA Dynamo routing](docs/deployment.md) |
| A workload with long, repeated prompts | [Evaluate LMCache and optional ElastiCache](docs/cache.md) |

The local demo and tests use synthetic data. GPU, Kubernetes and AWS deployment examples still need validation on their target infrastructure. [Verification record](docs/validation.md) · [MIT license](LICENSE)
