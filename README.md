# NVIDIA Dynamo & Distributed KV Cache

**Can a second GPU answer a new question without processing the same document again?**

Imagine 10,000 employees using an HR assistant. Alice asks about vacation, Ben asks about sick leave, and Cara asks about parental leave. Their prompts start with the same handbook and end with different questions.

During **prefill**, the model computes attention keys and values for the input tokens. Keeping these tensors in a **KV cache** lets the model skip work on matching prefix blocks. Each answer is still generated separately. Put the stable handbook first and individual questions last. A paraphrase or an employee ID at the start can break the match.

## 1 · Route the request to the cache

If GPU A already processed the handbook, NVIDIA Dynamo can use KV events and worker load to favor A. If A has a 500 ms queue and B can recompute in 200 ms, B may still be faster.

```mermaid
flowchart TD
    Q["Handbook + employee question"] --> D["NVIDIA Dynamo Frontend · KV-aware router"]
    D -->|Warm prefix| A["GPU A · vLLM · local KV cache"]
    D -->|Shorter queue| B["GPU B · vLLM · local KV cache"]
    A -. KV events .-> D
    B -. KV events .-> D
```

**Run on a compatible Linux GPU host** with Docker Compose v2, NVIDIA Container Toolkit, Bash, curl and Python 3.10+. [Check GPU compatibility and ports](docs/deployment.md) first. Run from the repository root.

```bash
bash dynamo.sh up        # Start Dynamo and two real vLLM workers
bash dynamo.sh bench 1   # Ask different questions about one handbook
bash dynamo.sh down      # Stop the container
```

With one GPU, use `WORKERS=1 bash dynamo.sh up` for an inference check. Comparing routing policies needs two workers. [Compare round-robin and KV-aware routing](docs/deployment.md#compare-routing-policies).

## 2 · Share the cache across hosts

When the warm worker is busy, another host can fetch compatible KV blocks from shared storage. This **separate experiment** uses LMCache. The Dynamo commands above keep tensors local and exchange metadata only.

```mermaid
flowchart TD
    A["Host A · vLLM GPU cache"] --> LA["LMCache · host A RAM"]
    B["Host B · vLLM GPU cache"] --> LB["LMCache · host B RAM"]
    LA -->|Write reusable blocks| S["Shared L2 · ElastiCache for Valkey"]
    S -->|Read on local miss| LB
```

| When it helps | What to measure |
|---|---|
| Many requests repeat a long prefix | Less duplicate prefill and lower time to first token (TTFT) |
| A new replica joins or GPU blocks are evicted | Remote hits on a cold worker while shared blocks remain available |
| GPUs spend significant time recomputing documents | More completed requests per GPU-hour at the same latency target |

**Decision rule** — Compare lookup, transfer and restore time with the prefill time saved. Short or unique prompts may cost more with shared storage. Include network and storage charges before claiming savings.

## Distributed cache options

| Provider | Technology | Integration in this repo |
|---|---|---|
| AWS | ElastiCache for Valkey with distributed KV caching | Optional LMCache adapter configuration |
| Tencent Cloud | FlexKV with shared storage or peer transfer | Self-managed alternative |
| Google Cloud | Bigtable or Managed Lustre | Storage alternatives |
| Alibaba Cloud | PAI FlashKV | Platform-specific alternative |
| Azure, other clouds or on premises | Mooncake Store with LMCache | Self-managed alternative |

[Compare providers and test a cold host](docs/cache.md). Only the AWS path includes adapter code. No cloud resources are provisioned. These backends have different connector requirements.

**Validation** — The tests cover command construction, cache settings and streaming measurements. GPU performance and cross-host hits must be verified on your hardware.
