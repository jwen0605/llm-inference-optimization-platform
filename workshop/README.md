# AI Infrastructure Workshop

Can a policy assistant answer more employees without making them wait too long? By the end, you will have evidence for a capacity recommendation.

- **Laptop only** — 01 → 04 → 06 → 07 → 10. Use the synthetic server, recorded data, routing simulator and offline configuration checks.
- **One GPU** — 02 → 03 → 05 → 08 → 10. Keep the same server shell and key. Stop your disposable stack when done.
- **Platform engineering** — 06 → 07 → 09. Study routing, shared storage and deployment separately.

Run commands from the project root in Bash. Use new output names for repeats. Never commit credentials. The laptop path creates no cloud resources. GPU hosts may incur charges even after containers stop. Hardware instructions require your own environment.

| Lab | What you will do | Environment |
|---|---|---|
| 01 | [Follow one AI request](01.md) | Laptop |
| 02 | [Serve a model with vLLM](02.md) | 1 GPU |
| 03 | [Find the concurrency limit](03.md) | 1 GPU |
| 04 | [Understand the KV cache](04.md) | Laptop |
| 05 | [Test automatic prefix caching](05.md) | 1 GPU |
| 06 | [Route to the right GPU](06.md) | Laptop |
| 07 | [Plan a shared KV cache](07.md) | Offline |
| 08 | [Diagnose slow responses](08.md) | Live endpoint |
| 09 | [Inspect Kubernetes deployment](09.md) | Laptop + kubectl |
| 10 | [Decide whether to scale](10.md) | Laptop |

## Your final recommendation

Copy this table into your lab notes. Keep synthetic, recorded and live results separate.

| Evidence type | Configuration | Successful requests | P95 TTFT | Output tok/s | Meets target? |
|---|---|---:|---:|---:|---|
| Recorded T4 | 8 clients | 64/64 | 1,121 ms | 233.84 | No, target 1,000 ms |
| Your run | | | | | |

Which setting meets the latency target at the lowest estimated cost? What would you test before adding hardware?

[Return to project](../README.md)
