# Enterprise LLM Inference Optimization

**Can an enterprise serve more users on its existing GPUs?**

This project tests three ways to reduce repeated work in long-context inference. Reuse attention state during generation, route requests to a warm GPU with NVIDIA Dynamo, or share KV blocks across hosts with LMCache.

[Python guide](docs/python-guide.md) · [Measured results](#benchmark-results) · [Cost calculator](#cost-and-break-even) · [Quick start](#installation-and-quick-start) · [Experiments](#reproduce-the-experiments)

**Run this lab on cloud GPU instances.** Use your laptop for file transfer and SSH. In this guide, *local cache* means memory on a cloud GPU worker.

## Business problem

Adding replicas can shorten queues while spreading related requests across separate GPU caches. Before buying more GPUs, measure how much time the fleet spends processing documents it has already seen. If generating new tokens dominates latency, sharing input prefixes may do little.

## Enterprise use case

Imagine an HR assistant for 10,000 employees. Three employees have access to the same handbook. Each request starts with the same exact handbook tokens and ends with a different question.

| Employee | Question | What can be reused? |
|---|---|---|
| Alice | How many vacation days do I get? | The first request builds the handbook cache. |
| Ben | How do I request sick leave? | Matching handbook blocks can be reused. |
| Cara | What is the parental leave policy? | The same blocks can serve another new answer. |

The model still generates each answer. Similar meaning alone does not guarantee a hit. Keep authorization boundaries intact and isolate cache namespaces across trust domains.

## Before and after

### Before · Independent GPU caches

![Round-robin routing sends three questions to separate GPUs that each process the same handbook.](docs/before.png)

### After · Production reference architecture (illustrative)

![Enterprise requests pass through a gateway to NVIDIA Dynamo on Kubernetes. GPU replicas run vLLM with local KV cache and LMCache in host RAM. A shared storage tier connects the hosts.](docs/architecture.png)

## How it works

**Blue lines show routing.** NVIDIA Dynamo can favor a worker that already has a matching prefix, subject to queue pressure. **Green lines show data movement.** A different worker can load stored attention tensors and generate a fresh answer.

The diagram combines routing and storage in a reference Kubernetes deployment. The labs run on cloud instances without a Kubernetes cluster. The controlled experiment calls two workers directly so routing cannot hide a remote miss. The [Dynamo routing experiment](docs/deployment.md) runs separately. This project does not provision Kubernetes, a gateway or storage.

## Benchmark results

| Experiment | Comparison | Evidence |
|---|---|---|
| 1 · Single GPU | Generation with KV cache off vs. on | Historical T4 measurements below |
| 2 · Routing | Round-robin vs. Dynamo KV-aware routing | Live test included, results pending |
| 3 · Storage | GPU-local vs. self-managed vs. managed | Two-host procedure included, results pending |

### Experiment 1 · Why cache?

**At 1,024 input tokens, generating 100 tokens took 3.85 seconds with KV cache enabled, down from 33.31 seconds.** That is an 8.65× speedup and an 88.43% reduction in median generation time.

| Input tokens | Cache off | Cache on | Speedup | Latency reduction |
|---:|---:|---:|---:|---:|
| 128 | 6.65 s | 3.62 s | 1.84× | 45.59% |
| 512 | 18.15 s | 3.68 s | 4.93× | 79.73% |
| 1,024 | 33.31 s | 3.85 s | **8.65×** | **88.43%** |

Tencent Cloud · one NVIDIA Tesla T4 (16 GB) · Qwen2.5-3B FP16 · PyTorch / Transformers · three runs per setting. Percentages come from the original benchmark output. Displayed times are rounded.

**What changed?** With `use_cache=True`, the model reused attention keys and values from earlier tokens while generating a single answer. The longer the input, the more repeated computation it avoided in this test.

**What remains to measure?** All three storage configurations already use local KV caching. The two-host experiment measures the *additional* benefit of reusing a prefix across machines. Distributed results are pending. The 8.65× figure applies only to the single-GPU test.

### Experiment 2 · Where should requests go?

Hold local prefix caching constant and change only the Dynamo routing policy. Check whether repeated prefixes improve time to first token (TTFT) at comparable throughput. Run unique prefixes as a control.

### Experiment 3 · How do workers share state?

| Run | Where reusable attention keys and values live | Question |
|---|---|---|
| A · GPU baseline | vLLM prefix cache on each GPU | What does repeated prefill cost when traffic changes hosts? |
| B · Self-managed | GPU + LMCache host RAM + shared filesystem | Can a second host reuse blocks at an acceptable operating cost? |
| C · Managed | GPU + LMCache host RAM + a managed distributed cache | Is the managed service worth its price for a small operations team? |

LMCache runs on both hosts in B and C. Only the shared storage changes. Local RAM or NVMe alone cannot share blocks across machines.

## Cost and break-even

**Throughput per GPU** is how many requests one GPU can complete each second while meeting the same latency target. If fetching cached handbook blocks is faster than processing the text again, the GPU can spend the saved time serving more requests.

**Example · 1,000 requests per second.** These are estimates for the same workload and P95 latency target.

- **Local cache only:** 100 GPUs × 10 requests/s = 1,000 requests/s.
- **With shared caching:** A hypothetical 20% gain raises each GPU from 10 to 12 requests/s. Divide 1,000 by 12 and round up to **84 GPUs**, enough for 1,008 requests/s.

At $2,000 per GPU per month, removing 16 GPUs saves $32,000. Subtract $15,000 for shared caching and networking to get **$17,000 in net monthly savings**.

| Gain per GPU | Requests/s per GPU | GPUs needed | Net savings per month |
|---:|---:|---:|---:|
| 0% | 10 | 100 | −$15,000 |
| 10% | 11 | 91 | $3,000 |
| **20%** | **12** | **84** | **$17,000** |
| 30% | 13 | 77 | $31,000 |

**Savings start at 92 GPUs or fewer.** Run `make cost` to reproduce the estimates. Use sustained requests/s per GPU at the same latency target. A short reader test and output tokens/s alone cannot establish fleet capacity.

## Trade-offs

**Should workers share a KV cache?** Keep local caching in both designs. Add a shared tier only when workers frequently need prefixes cached on other hosts.

| Decision factor | Local cache only | Local + distributed cache |
|---|---|---|
| New worker receives a familiar document | Recomputes the missing prefix | Can fetch matching blocks from another host |
| Time to first token | Pays for prefill on a local miss | Saves time if lookup, transfer and restore beat prefill |
| Cost | May spend more GPU time on repeated work | Adds storage and network charges, even if reuse is low |
| Reliability | No remote cache dependency | Needs timeouts and a fallback to local computation |

**Keep it local** for mostly unique prompts or when Dynamo already routes requests to warm workers. **Test sharing** for repeated long documents across hosts. Adopt it if P95 TTFT improves within budget or cost per request falls while latency stays on target.

## Distributed cache options

| Provider | Technology | Integration in this repo |
|---|---|---|
| Tencent Cloud | FlexKV with shared storage or peer transfer | Self-managed alternative |
| Google Cloud | Bigtable or Managed Lustre | Storage alternatives |
| Alibaba Cloud | PAI FlashKV | Platform-specific alternative |
| AWS | ElastiCache for Valkey with distributed KV caching | Optional LMCache adapter configuration |
| Azure, other clouds or on premises | Mooncake Store with LMCache | Self-managed alternative |

[Compare providers and configure storage](docs/cache.md). The lab includes a filesystem adapter and an AWS adapter. No cloud resources are provisioned. These backends have different connector requirements.

**Validation** — The tests cover command construction, cache settings and streaming measurements. GPU performance and cross-host hits must be verified on your hardware.

## Installation and quick start

### 1 · Choose the cloud setup

Choose a cloud provider with compatible NVIDIA GPUs and Ubuntu images. Provision only the resources for the experiment you want.

| Experiment | Cloud resources |
|---|---|
| 1 · Generation | One GPU instance with one NVIDIA GPU. |
| 2 · Dynamo routing | One instance with two supported GPUs. One GPU is sufficient for a smoke test. Check [runtime compatibility](docs/deployment.md#before-launch) before renting. |
| 3 · Cross-host reuse | Two matching GPU instances in one private network, one GPU each. Use the same pair for every run. Place shared storage nearby. Check [managed backend requirements](docs/cache.md#optional-shared-l2-on-aws) before choosing a region for C. |

Use an Ubuntu image with a compatible NVIDIA driver. Allow SSH only from your trusted source or bastion. Keep inference, metrics and storage ports private. No cloud resources are created by the scripts.

### 2 · Connect to the cloud

SSH to each instance from your laptop using your own key and login.

```bash
ssh -i /path/to/key.pem ubuntu@YOUR_INSTANCE
```

Run all remaining commands on the **cloud instances**. Copy the repository HTTPS URL from GitHub → Code. Use Ubuntu with a working NVIDIA driver and Python 3.10+ (3.12 for the two-host walkthrough).

```bash
sudo apt-get update
sudo apt-get install -y git make curl python3 python3-venv
read -r -p "Repository HTTPS URL: " REPO_URL
git clone "$REPO_URL" kv-lab
cd kv-lab
git rev-parse HEAD
nvidia-smi
make test
```

Alternatively, transfer the release ZIP and extract it into a fresh directory. Run commands from the folder containing Makefile. Use the same revision on both hosts. Each new SSH session needs its own working directory and environment. Loopback addresses refer to that cloud instance.

## Reproduce the experiments

### 1 · Single GPU

![One GPU runs the same prompt with KV caching off and on, then compares median generation time.](docs/generation.png)

Use an idle CUDA GPU with room for the model and activations. Stop the serving lab first. Create an isolated environment on the instance with `python3 -m venv .venv-single` and activate it with `source .venv-single/bin/activate`. Install [CUDA-enabled PyTorch](https://pytorch.org/get-started/locally/) for the driver, then run the following.

```bash
python3 -m pip install 'transformers>=4.45,<5' safetensors
make gpu-benchmark
```

Use `make gpu-benchmark MODEL_ID="$HOME/ai-platform-lab/models/qwen-3b"` for existing weights. The script alternates cache settings, warms each once, times three runs each with CUDA synchronization and prints medians. It recreates the protocol with a new fixed prompt. Model revision, software and hardware can change results.

### 2 · Dynamo routing

![Dynamo routes requests to two vLLM workers with separate GPU caches.](docs/routing.png)

Follow the [Docker and NVIDIA prerequisites](docs/deployment.md#before-launch). On one GPU, only run the startup check with `make dynamo-install`, `make dynamo-start WORKERS=1` and `make dynamo-stop`. For the comparison reserve two GPUs on one VM.

```bash
make dynamo-install
export RESULTS="results/router-$(date +%s)"
make dynamo-start ROUTER_MODE=round-robin
make dynamo-benchmark
make dynamo-stop
make dynamo-start ROUTER_MODE=kv
make dynamo-benchmark
make dynamo-stop
make dynamo-compare
```

Repeat with `export GROUPS_COUNT=0` and a fresh RESULTS directory for unique documents. [Inspect routing metrics](docs/deployment.md#compare-routing-policies). This experiment uses a smaller model than experiment 1 and has no shared storage.

### 3 · Cross-host reuse

![Host A writes prefix blocks through LMCache to shared storage. Host B reads them from the same backend.](docs/sharing.png)

The baseline bypasses both LMCache processes. This test calls the engines directly. [Install and start the matching engine on each host](docs/poc.md) **before each row**. The Make targets send traffic to an existing service. They do not select the live backend.

| Configuration | Host A first | Host B after writes finish |
|---|---|---|
| GPU only | `make cache-baseline PHASE=prime` | `make cache-baseline PHASE=read` |
| Shared filesystem | `make cache-shared PHASE=prime` | `make cache-shared PHASE=read` |
| Managed service | `make cache-managed PHASE=prime` | `make cache-managed PHASE=read` |

Run the baseline plus either or both alternatives. For each row repeat the host B command with `PHASE=control` to test unseen documents. Use a fresh directory per trial. On B, run `make cache-compare` and `make cache-compare PHASE=control`. See [how to verify L2 reads and estimate cost](docs/poc.md#decision-record).

### Reading the results

Both comparisons show P95 TTFT, time per output token (TPOT), output tokens/s and requests/s. Positive changes indicate improvement. Routing divides requests/s between two active GPUs. Storage measures one active reader with the other host idle. Compare within each experiment only. An unknown L2 result cannot establish reuse.

Choose a synthetic profile with `export PROFILE=hr`, `tech`, `chat` or `mixed` before benchmarking. Use the same profile on both hosts and a separate RESULTS directory for each run set. Chat uses a transcript in one prompt. These workloads test prefix locality, not answer quality.

## Python files worth reading first

| Question | Start here | Look for |
|---|---|---|
| How does Dynamo start? | [**serve.py**](deploy/dynamo/serve.py) | Frontend and worker processes |
| How long did users wait? | [**bench.py**](lab/bench.py) | First-token latency and requests/s |
| Did the reader use shared storage? | [**evidence.py**](lab/evidence.py) | L2 counter changes and token coverage |
| Which configuration performed better? | [**compare.py**](lab/compare.py) | Latency and throughput changes against the baseline |

[**Explore all eight Python files with diagrams and worked results**](docs/python-guide.md) · Includes the T4 timing chart, a cache-coverage calculation and a comparison where faster first tokens come with slower generation.

## Cloud cleanup

Save the results before releasing resources. Run `make dynamo-stop` for Dynamo or stop the vLLM engine and then the LMCache server for experiment 3. Stopping a process leaves the cloud instance running. Release dedicated lab instances, storage and cache resources you no longer need. Keep shared infrastructure intact.
