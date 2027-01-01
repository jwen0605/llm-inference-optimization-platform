# Enterprise LLM inference · Is a shared KV cache worth the cost?

An AWS-first enterprise is scaling a self-hosted vLLM assistant across GPU instances. Employees ask different questions about the same long documents. When the next request lands on another GPU, the model may process the entire document again.

**The customer decision** — Keep GPU-local caching, operate shared storage, or pay for a managed cache? This proof of concept tests whether faster first responses justify the extra network, storage and operations costs.

## Three configurations, one workload

| Run | Where reusable attention keys and values live | Question |
|---|---|---|
| A · GPU baseline | vLLM prefix cache on each GPU | What does repeated prefill cost when traffic changes hosts? |
| B · Self-managed | GPU + LMCache host RAM + shared filesystem | Can a second host reuse blocks at an acceptable operating cost? |
| C · Managed | GPU + LMCache host RAM + Amazon ElastiCache for Valkey | Is the managed service worth its price for a small operations team? |

LMCache runs on both hosts in B and C. Only the shared storage changes. Local RAM or NVMe alone cannot share blocks across machines.

## How the request travels

![Enterprise requests pass through a gateway to NVIDIA Dynamo on Amazon EKS. GPU replicas run vLLM with local KV cache and LMCache in host RAM. A shared ElastiCache tier connects the hosts.](docs/architecture.png)

**Blue lines show routing.** NVIDIA Dynamo can favor a worker that already has a matching prefix, subject to queue pressure. **Green lines show data movement.** A different worker can load stored attention tensors and generate a fresh answer.

The diagram shows the target AWS design. The controlled experiment calls two workers directly so routing cannot hide a remote miss. The [Dynamo routing experiment](docs/deployment.md) runs separately. This project does not provision EKS, a gateway or storage.

## Run the customer PoC

1. [Prepare two GPU hosts and select A, B or C](docs/poc.md). Keep the model, precision, hardware and workload fixed.
2. Prime 32 fictional handbooks on host A. Ask new questions about those same handbooks on a cold host B. Repeat with unseen documents.
3. Compare first-token latency, generation speed and backend reads. [Calculate the cost per million output tokens](docs/poc.md#decision-record) before selecting a provider.

After all three runs, execute `python3 -m lab.compare` on host B. It reads your measured results. No example performance numbers are bundled.

## Recommendation to validate

For an AWS-first team with limited operations capacity, start by evaluating **ElastiCache**. Adopt it only if remote hits lower tail latency, generation stays within target and the total cost fits the budget. Favor self-managed storage for private deployments or portability when the team can operate it. Keep GPU-local caching if prefixes rarely repeat or transfers take longer than recomputation.

## Distributed cache options

| Provider | Technology | Integration in this repo |
|---|---|---|
| AWS | ElastiCache for Valkey with distributed KV caching | Optional LMCache adapter configuration |
| Tencent Cloud | FlexKV with shared storage or peer transfer | Self-managed alternative |
| Google Cloud | Bigtable or Managed Lustre | Storage alternatives |
| Alibaba Cloud | PAI FlashKV | Platform-specific alternative |
| Azure, other clouds or on premises | Mooncake Store with LMCache | Self-managed alternative |

[Compare providers and configure storage](docs/cache.md). The lab includes a filesystem adapter and an AWS adapter. No cloud resources are provisioned. These backends have different connector requirements.

**Validation** — The tests cover command construction, cache settings and streaming measurements. GPU performance and cross-host hits must be verified on your hardware.
