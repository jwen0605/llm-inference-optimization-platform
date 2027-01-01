# The employee handbook workshop

An HR policy update triggers a rush of questions. Can the assistant start answering 95% of them within one second? Work through ten decisions, then recommend whether to add GPUs.

[Read the business case](../README.md) · [See the architecture](../docs/architecture.png) · [Start Lab 01](01.md)

## Choose a lab

All chapters can be read without setup. The last column applies only to the optional exercise.

| Lab | Decision | Concept | Exercise |
|---|---|---|---|
| 01 | [Why does the first word take so long?](01.md) | Prefill and decode | Laptop |
| 02 | [Should the model stay loaded?](02.md) | vLLM serving | GPU |
| 03 | [How many requests can one GPU handle?](03.md) | Concurrency benchmarks | GPU |
| 04 | [Why reuse earlier calculations?](04.md) | KV cache | Laptop |
| 05 | [Can different questions share work?](05.md) | Prefix caching | GPU |
| 06 | [Which GPU should answer?](06.md) | KV-aware routing | Laptop |
| 07 | [When should workers share a cache?](07.md) | Offloading and shared storage | Laptop |
| 08 | [Does high memory use mean overload?](08.md) | Observability | GPU |
| 09 | [Will a second replica double capacity?](09.md) | Kubernetes | kubectl |
| 10 | [Should we buy more GPUs?](10.md) | Cost per request | Laptop |

## Choose an exercise path

- **Laptop** — Use Python 3.10+ for Labs 01, 04, 06, 07 and 10. These cover synthetic traffic, recorded results, a routing simulation and offline configuration checks.
- **One GPU** — Follow Labs 02, 03, 05 and 08 on a dedicated Linux host. Keep the server key in the same shell. Stop the lab stack when finished.
- **Cluster planning** — Render the Kubernetes manifest in Lab 09. Compare [cloud storage options](../docs/cache.md#distributed-kv-cache-options) before choosing a shared cache.

Use Bash from the project root and stop on any error. Use new result filenames for repeat runs.

## Make your recommendation

Record peak demand, the number of requests per second that meet the target, and cost per on-time response. If the data is incomplete, specify the next experiment. The [single-GPU measurements](../docs/t4.md) give you a starting point.
