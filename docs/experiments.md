# Experiment design

## 1. Make the scheduling decision explicit

Run `python3 -m lab.routing --capacity 4`. Each simulated worker executes one job at a time. A cold prefix costs 65 ms until first token, a hit costs 5 ms and decoding adds 40 ms. Queue time is the remaining reserved time on that worker. All costs are invented for teaching.

* Round robin alternates workers even when only one has the prefix.
* Affinity orders by hit, then queue. A hot worker can accumulate a backlog.
* Cost chooses the smallest queue plus remaining prefill cost. A warm worker with 90 ms of queued work loses to an idle cold worker because 90 + 5 exceeds 65.

The cache reserves one slot per prefix at admission. A new entry becomes readable at simulated prefill completion. LRU eviction occurs at admission. The simulation excludes continuous batching, partial hits, network transfer, TTL and failures. It does not implement NVIDIA's internal scheduler.

The reused trace draws seven policies, the unique trace changes the policy every time, and the burst trace has one hot policy. Set capacity to zero to remove cache hits. With unique inputs, a router cannot recover prefill work by matching those policy IDs.

## 2. Measure a single GPU

Use [the deployment guide](deployment.md) for server startup. For an existing service, skip server startup and give the run an accurate label such as `existing` if its cache setting is unknown.

```bash
# With APC disabled on a dedicated, freshly started server
bash lab/sweep.sh off 4
bash lab/sweep.sh off 0

# Restart the same server with APC enabled, then run
bash lab/sweep.sh on 4
bash lab/sweep.sh on 0

python3 -m lab.compare results/{off,on}-g4/c*.json --out results/shared.html
python3 -m lab.compare results/{off,on}-g0/c*.json --out results/unique.html
```

Use Bash for brace expansion. Each sweep sends 32 measured requests per concurrency level, plus four warm-ups per level, with at most 64 generated tokens. Prefix groups cycle deterministically. Four warm-ups prime four groups. Zero groups varies the policy identifier early, though chat templates may still share a short prefix. Use `REQUESTS=200 bash lab/sweep.sh repeat 4` after a smoke test. Preserve raw files with new run names. Check disk space before collecting logs.

* A single concurrency sweep measures a warmed endpoint over time. For independent cold samples, restart between runs, choose a new seed and use `--warmup 0`. A cold batch can warm itself. Measure the first request separately.
* Keep model revision, tokenizer, hardware, flags, concurrency, workload, client placement and output cap fixed. Alternate run order and collect at least three repeats. Compare length distributions as the model may stop early. Record server-side prefix hit counters and load alongside timing.
* Request count and prompt lines are separate controls. Lines are **not tokens**. This chat workload differs from fixed 512-input / 200-output random completions. Avoid comparing numbers from those protocols directly.
* A closed-loop concurrency limit holds down submission during a slowdown. An open-loop arrival-rate test is a separate capacity experiment. Inspect errors first. At a given SLO, favor greater successful goodput with acceptable tail latency and cost.

## 3. Read the report

| Field | Interpretation |
|---|---|
| TTFT | Request start to first non-empty streamed text delta, including transport |
| E2E | Request start through the SSE completion marker |
| TPOT | Interval between first and last text chunks divided by reported completion tokens minus one. Approximate when chunks bundle tokens or hidden tokens count |
| Output tok/s | Total reported completion tokens of successes divided by wall time of the measured batch |
| Goodput | Successful requests with TTFT at or under the target per wall second. Default target is an illustrative 1,000 ms |
| USD per million output tokens | Optional total hourly USD × batch seconds ÷ 3,600 × 1,000,000 ÷ generated tokens |

Use `--hourly-usd` with a total configuration price that includes any cache and compute costs. This extrapolates sustained utilization and excludes idle time and startup. It cannot substitute for a bill. If any successful stream lacks output usage, cost per million tokens and token throughput stay unavailable. TPOT excludes single-token or single-chunk responses. The JSON contains sample counts. P50, P95 and P99 use nearest rank on successes. Eight samples give a weak tail estimate.

The employee-handbook-v1 workload rotates three fictional HR questions. The report rejects comparisons with older warehouse prompts. With `--hourly-usd`, the JSON field `usd_per_on_time_request` divides measured batch cost by successful requests that met the TTFT target. It is unavailable when none qualified or no price was supplied.

The client opens a fresh HTTP connection per request, expects single-line JSON SSE data events and a final `[DONE]`, and applies a socket inactivity timeout. No automatic retries are made. The benchmark exits nonzero on any request error. A failed warm-up stops the run before measurement. For HTTP 401, verify that the correct key variable is exported in the current terminal without printing its value.

## 4. Extend to replicated serving

Use the same two workers for both a load-balancing control and KV-aware treatment. Record the router mode, worker IDs, per-worker requests, cache hits, queue depth, token counts and P95 TTFT. Verify that both workers actually receive traffic. Compare hot and unique workloads separately. A lower TTFT alone does not prove that the cache was used.

An L2 experiment changes a different variable. Repeat a long prefix on another host or after restarting the local cache, observe remote reads and compare transfer time with avoided prefill. Reject an optimization if the hit rate rises while goodput or the latency objective worsens.
