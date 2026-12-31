# The employee handbook case

**Should a company with 10,000 employees add GPUs when its AI assistant slows down?**

Three employees ask different questions about the same 100-page handbook. In the baseline, three cold workers each process the full document. In the proposed design, workers can reuse matching calculations if that is faster than waiting or computing again.

[Before and after](../README.md) · [中文完整案例](start-zh.md) · [Start with the first request](01.md)

## What you will learn

| Lab | Topic | Decision |
|---|---|---|
| 01 | [LLM Inference · Where does the time go?](01.md) | What should you investigate first? |
| 02 | [vLLM · Keep the model ready](02.md) | Should a fresh process load the model again? |
| 03 | [Performance Benchmark · How much traffic can one GPU handle?](03.md) | How many requests arrive together? |
| 04 | [KV Cache · Reuse work within one answer](04.md) | Must it compute all earlier keys and values again? |
| 05 | [Prefix Caching · Reuse the handbook](05.md) | Which parts of the handbook can different requests reuse? |
| 06 | [KV-aware Routing · Wait or recompute?](06.md) | Is waiting 500 ms worth a cache hit? |
| 07 | [Distributed KV Cache · When should workers share?](07.md) | When is a network read faster than recomputing? |
| 08 | [Observability · Is the GPU overloaded?](08.md) | Should the on-call engineer scale immediately? |
| 09 | [Kubernetes · What changes with a second replica?](09.md) | Will changing replicas from one to two double useful capacity? |
| 10 | [Cost Optimization · Buy GPUs or optimize first?](10.md) | What evidence should you bring? |

## Your recommendation

1. Agree on a target, such as 95% of requests receiving text within one second.
2. Compare requests meeting that target per second against peak demand.
3. Test repeated versus unique prefixes. Compare local reads, remote reads and recomputation.
4. Recommend more GPUs only if the measured bottleneck and remaining demand justify the expense.

## Optional practice

Read every chapter without running code. Open the exercise at the bottom of a chapter only when you want to reproduce a concept.

- Laptop with Python 3.10+ — 01, 04, 06, 07 and 10. Includes simulation, offline checks and calculations.
- One GPU — 02, 03, 05 and 08. Use a dedicated server and keep the same shell.
- Local kubectl — 09. Inspect deployment files without creating a cluster.

Use fresh output names. Stop lab services when finished and review cloud billing separately.
