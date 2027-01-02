# Python guide · From a prompt to a decision

A second employee asks a new question about the same handbook. Did the reply start sooner? Did the worker actually reuse cached blocks? **Read the timing report and the cache counters together.**

[Cloud setup](../README.md#installation-and-quick-start) · [Run the experiments](../README.md#reproduce-the-experiments) · [Two-host setup](poc.md)

![Dynamo and LMCache are separate experiments. Both feed the streaming benchmark and comparison tool.](python-flow.png)

The diagram covers experiments 2 and 3. Experiment 1 runs independently. The cost calculator takes your assumptions separately.

## 1 · What does the GPU save?

[**lab/local.py**](../lab/local.py) runs directly on one cloud GPU. Run `make gpu-benchmark` after [installing the single-GPU dependencies](../README.md#1--single-gpu). The name “local” means the model runs in this Python process on the instance.

The script changes `use_cache` while keeping the input length and 100 generated tokens fixed. It synchronizes CUDA before and after generation so the timer includes the GPU work. It discards one warm-up per setting, then prints the raw timings, medians, speedup and latency reduction to the terminal.

![Historical T4 results. At 1,024 input tokens the median fell from 33.31 to 3.85 seconds.](t4-latency.png)

**Measured on a Tesla T4.** At 1,024 input tokens, 33.31 ÷ 3.85 gives about **8.65×**. This measures reuse within one answer. The original timings predate the current script, which uses a new fixed prompt. Distributed performance remains unmeasured.

## 2 · Is the service ready?

| Python file | What starts it | What to look for |
|---|---|---|
| [**deploy/dynamo/serve.py**](../deploy/dynamo/serve.py) | `make dynamo-start` via Docker Compose | Starts the frontend and one vLLM worker per selected GPU. Watch for `Starting dynamo.frontend` and `Starting dynamo.vllm`. If one exits, the supervisor stops the others. |
| [**deploy/dynamo/check.py**](../deploy/dynamo/check.py) | The same startup command | Checks model registration, nonempty worker metrics and a generated answer. `Waiting:` means retrying. `Model response:` confirms inference. |
| [**deploy/lmcache/server.py**](../deploy/lmcache/server.py) | [Storage setup](cache.md) on each host | Without `--start`, validates configuration only. With it, launches LMCache using host RAM and optional shared storage. [engine.sh](../deploy/lmcache/engine.sh) launches vLLM separately. |

For routing, watch logs with `bash dynamo.sh logs`. For the two-host test, leave each server and engine running in its own terminal. A successful answer can come from recomputation, so check the evidence below.

## 3 · How long did the user wait?

[**lab/bench.py**](../lab/bench.py) sends streaming requests. Follow these functions in order.

1. `workload()` builds a reproducible document and a question. A new ticket can reuse an identical prefix.
2. `measure()` opens the connection. `parse_sse()` reads the streamed events and times the first and last nonempty text chunks.
3. `summarize()` calculates percentiles and throughput. `save()` prints the summary and writes a JSON file with settings and individual samples.

**One illustrative request.** The first content arrives at 200 ms and the last at 1,180 ms. The server reports 50 output tokens. TTFT is 200 ms. Average TPOT is (1,180 − 200) ÷ 49 = **20 ms**. Streaming chunks can contain several tokens, so this is an estimate. E2E includes completion of the stream.

| Command | Default output |
|---|---|
| `make dynamo-benchmark` | `results/dynamo-*/run.json` and worker counter snapshots |
| `make cache-baseline PHASE=read` | `results/gpu-read.json` |
| `make cache-shared PHASE=read` | `results/shared-read.json` |
| `make cache-managed PHASE=read` | `results/elasticache-read.json` |

Run the corresponding [prime phase](poc.md#run-each-row) on A before testing B. The commands send requests to the already running backend. Use a fresh RESULTS directory for repeats.

## 4 · Was the shared cache used?

[**lab/evidence.py**](../lab/evidence.py) runs automatically for shared and managed trials. It reads LMCache counters twice and subtracts the initial values. Check the `l2` object in the reader JSON.

**Illustrative counter deltas**

| Lookup tokens | Already served by L1 | Additional L2 hits | Still unserved |
|---:|---:|---:|---:|
| 10,000 | 2,000 | 6,000 | 2,000 |

L2 covered 6,000 ÷ (10,000 − 2,000) = **75%** of the tokens left after L1. That percentage says nothing by itself about time saved.

- **observed** · L2 hit tokens or completed loads increased. Check backend reads and compare against unseen documents on an isolated reader.
- **no hits** · Valid token counters show zero L2 coverage with a positive denominator and no observed loads.
- **unknown** · Check the metrics endpoint, exporter, changed labels and counter resets before drawing conclusions.

## 5 · Did the change help?

[**lab/compare.py**](../lab/compare.py) reads saved JSON and prints Markdown tables. Run `make dynamo-compare` for two routing policies or `make cache-compare` for GPU-only plus one or both storage options. Run `make cache-compare PHASE=control` separately for unseen documents.

**Worked example from [test_relative_changes](../tests/test_poc.py).** These are synthetic test inputs passed through the report formatter. The table below condenses the output.

| Metric | GPU only | Shared | Improvement |
|---|---:|---:|---:|
| P95 TTFT | 200 ms | 150 ms | +25% |
| P95 TPOT | 20 ms | 22 ms | −10% |
| Output tokens/s | 50 | 60 | +20% |
| Requests/s | 5 | 6 | +20% |

**The first text arrived sooner, but subsequent tokens came more slowly.** If the P95 TPOT budget is 21 ms, the shared configuration misses it. Check both targets before recommending deployment. A P95 of 150 ms means at least 95% of the measured requests received first content within 150 ms.

A missing value appears as `n/a`. The cost column needs HOURLY_USD and token usage. NIC traffic needs CACHE_IFACE and includes unrelated traffic. See [measurement limits](poc.md#decision-record).

## 6 · Could the fleet cost less?

[**cost_calculator.py**](../cost_calculator.py) runs with `make cost`. It models capacity from assumed gains. It never imports the preceding test results.

**Scenario output** · At a hypothetical 20% gain, 100 ÷ 1.2 rounds up to 84 GPUs. Removing 16 at $2,000 each saves $32,000 per month before $15,000 in added costs. Net savings would be **$17,000 per month**. Validate sustained requests per GPU at the same latency target before using that number.

## Check the code without GPUs

Run `make test` from the repository root. The release check reported **31 tests passed**. [Streaming and launch tests](../tests/test_lab.py), [workload checks](../tests/test_poc.py), [counter and reporting tests](../tests/test_reporting.py) and [cost calculations](../tests/test_cost.py) check software behavior. They do not establish live GPU speed or cross-host reuse.
