# Enterprise LLM Inference Optimization

**Can an enterprise serve more users on its existing GPUs?**

This project tests three ways to reduce repeated work in long-context inference. Reuse attention state during generation, route requests to a warm GPU with NVIDIA Dynamo, or share KV blocks across hosts with LMCache.

[Measured results](#benchmark-results) · [Cost calculator](#cost-and-break-even) · [Quick start](#installation-and-quick-start) · [Experiments](#reproduce-the-experiments)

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

### After · Cache-aware routing and optional shared storage

![Enterprise requests pass through a gateway to NVIDIA Dynamo on Amazon EKS. GPU replicas run vLLM with local KV cache and LMCache in host RAM. A shared ElastiCache tier connects the hosts.](docs/architecture.png)

## How it works

**Blue lines show routing.** NVIDIA Dynamo can favor a worker that already has a matching prefix, subject to queue pressure. **Green lines show data movement.** A different worker can load stored attention tensors and generate a fresh answer.

The diagram uses Amazon EKS and ElastiCache as one deployment example. The controlled experiment calls two workers directly so routing cannot hide a remote miss. The [Dynamo routing experiment](docs/deployment.md) runs separately. This project does not provision EKS, a gateway or storage.

## Benchmark results

| Experiment | Comparison | Evidence |
|---|---|---|
| 1 · Single GPU | Generation with KV cache off vs. on | Historical T4 measurements below |
| 2 · Routing | Round-robin vs. Dynamo KV-aware routing | Live test included, results pending |
| 3 · Storage | GPU-local vs. self-managed vs. managed | Two-host procedure included, results pending |

### Single-GPU measurements

**At 1,024 input tokens, generating 100 tokens took 3.85 seconds with KV cache enabled, down from 33.31 seconds.** That is an 8.65× speedup and an 88.43% reduction in median generation time.

| Input tokens | Cache off | Cache on | Speedup | Latency reduction |
|---:|---:|---:|---:|---:|
| 128 | 6.65 s | 3.62 s | 1.84× | 45.59% |
| 512 | 18.15 s | 3.68 s | 4.93× | 79.73% |
| 1,024 | 33.31 s | 3.85 s | **8.65×** | **88.43%** |

Tencent Cloud · one NVIDIA Tesla T4 (16 GB) · Qwen2.5-3B FP16 · PyTorch / Transformers · three runs per setting. Percentages come from the original benchmark output. Displayed times are rounded.

**What changed?** With `use_cache=True`, the model reused attention keys and values from earlier tokens while generating a single answer. The longer the input, the more repeated computation it avoided in this test.

**What remains to measure?** All three storage configurations already use local KV caching. The two-host experiment measures the *additional* benefit of reusing a prefix across machines. Distributed results are pending. The 8.65× figure applies only to the single-GPU test.

### Three storage configurations, one workload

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

**Savings start at 92 GPUs or fewer.** Run `make cost` to reproduce the estimates. Validate throughput under load before resizing.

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

Use Tencent Cloud CVM with Ubuntu as the example for experiments 1 and 2, or equivalent GPU instances on another provider. Provision only the resources for the experiment you want.

| Experiment | Cloud resources |
|---|---|
| 1 · Generation | One GPU instance with one NVIDIA GPU. The historical run used a Tesla T4. |
| 2 · Dynamo routing | One instance with two supported GPUs. One GPU is sufficient for a smoke test. Check [runtime compatibility](docs/deployment.md#before-launch) before renting. |
| 3 · Cross-host reuse | Two matching GPU instances in one private network, one GPU each. For the full A/B/C comparison, run all three on the same EC2 pair near the ElastiCache cluster. On CVM, compare A and B with private shared storage. |

Use an Ubuntu image with a compatible NVIDIA driver. Allow SSH only from your trusted source or bastion. Keep inference, metrics and storage ports private. No cloud resources are created by the scripts.

### 2 · Transfer the release and connect

**On your Mac**, replace the key path and SSH target. Repeat for each cloud instance. Use the ZIP you downloaded.

```bash
KEY="$HOME/Downloads/your-key.pem"
HOST="ubuntu@your-instance-address"
chmod 600 "$KEY"
scp -i "$KEY" "$HOME/Downloads/kv-lab-v0.8.4.zip" "$HOST:~/kv-lab.zip"
ssh -i "$KEY" "$HOST"
```

**On each Ubuntu cloud instance**, use a fresh working directory. Run every remaining command in the cloud SSH session. The address 127.0.0.1 refers to the instance you connected to.

```bash
sudo apt-get update
sudo apt-get install -y make unzip curl python3 python3-venv
mkdir -p ~/kv-lab-v0.8.4
unzip -n ~/kv-lab.zip -d ~/kv-lab-v0.8.4
cd ~/kv-lab-v0.8.4/llm-inference-optimization-platform
nvidia-smi
python3 --version
make test
```

Use Python 3.10 or later for the general tools. Experiment 3 uses Python 3.12 in its setup example. For experiment 1, skip directly to [single GPU](#single-gpu).

### 3 · Start the selected experiment

**One Linux host · NVIDIA Dynamo routing.** Install the NVIDIA driver, [Docker Engine and Compose](https://docs.docker.com/engine/install/), [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html), curl and Python 3.10+. Configure Docker for GPU access. The launcher pulls the Dynamo runtime and model.

```bash
nvidia-smi
docker compose version
make install
make start WORKERS=1
curl -fsS http://127.0.0.1:8000/v1/models
make stop
```

Here `make install` checks prerequisites and pulls the Dynamo image. One GPU checks inference. Use [two GPUs to compare routing policies](docs/deployment.md#compare-routing-policies).

**Two Linux hosts · Distributed KV cache.** [Install vLLM and LMCache on both machines](docs/poc.md#installation), download identical model weights and set the local credentials. Then select a backend.

| Run | Additional setup | Start the engine on each host |
|---|---|---|
| A | No cache server | `bash deploy/lmcache/engine.sh gpu` |
| B | [Mount shared storage and start LMCache](docs/cache.md#self-managed-shared-l2) | `bash deploy/lmcache/engine.sh lmcache` |
| C | [Connect the managed cache and start LMCache](docs/cache.md#optional-shared-l2-on-aws) | `bash deploy/lmcache/engine.sh lmcache` |

## Reproduce the experiments

### Single GPU

Use an idle CUDA GPU with room for the model and activations. Stop the serving lab first. Create an isolated environment on the instance with `python3 -m venv .venv-single` and activate it with `source .venv-single/bin/activate`. Install [CUDA-enabled PyTorch](https://pytorch.org/get-started/locally/) for the driver, then run the following.

```bash
python3 -m pip install 'transformers>=4.45,<5' safetensors
make single-gpu
```

Use `make single-gpu MODEL_ID="$HOME/ai-platform-lab/models/qwen-3b"` for existing weights. The script alternates cache settings, warms each once, times three runs each with CUDA synchronization and prints medians. It recreates the protocol with a new fixed prompt. Model revision, software and hardware can change results.

### 2 · Dynamo routing

On two GPUs after `make install`, compare fresh workers with three repeated document prefixes. Repeat both modes with `make benchmark GROUPS_COUNT=0` for unique documents.

```bash
make start ROUTER_MODE=round-robin
make benchmark
make stop
make start ROUTER_MODE=kv
make benchmark
make stop
```

[Read the TTFT and worker counter results](docs/deployment.md#compare-routing-policies). The routing test uses a smaller default model than the T4 test. Compare policies within this experiment only.

### 3 · Cross-host reuse

1. [Prepare two GPU hosts and select A, B or C](docs/poc.md). Keep the model, precision, hardware and workload fixed.
2. Prime 32 fictional handbooks on host A. Ask new questions about those same handbooks on a cold host B. Repeat with unseen documents.
3. Compare first-token latency, generation speed and backend reads. [Calculate the cost per million output tokens](docs/poc.md#decision-record) before selecting a provider.

For A/B only, compare the two reader JSON summaries directly. After all three runs, execute `make compare` on host B. It prints a Markdown table with P95 TTFT and TPOT reductions and output throughput change relative to the GPU-local baseline. Positive percentages indicate improvement. Negative values indicate a regression. Verify remote reads before attributing changes to shared caching.

## Cloud cleanup

Save the results before releasing resources. Run `make stop` for Dynamo or stop the vLLM engine and then the LMCache server for experiment 3. Stopping a process leaves the cloud instance running. Release dedicated lab instances, storage and cache resources you no longer need. Keep shared infrastructure intact.
