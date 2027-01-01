# LMCache and optional AWS ElastiCache

## Decide which problem to solve

| Symptom | First experiment | What could go wrong |
|---|---|---|
| The same long prompt is recomputed on one worker | vLLM automatic prefix caching (APC) | Unstable tokens early in the prompt limit reuse |
| A warm replica exists but traffic misses it | KV-aware routing with queue cost | Strict affinity can overload one GPU |
| Reusable blocks disappear under GPU memory pressure | LMCache L1 in host memory | Host memory and transfer time increase |
| Another host needs the same evicted blocks | LMCache with shared L2 | Network, storage and management costs can exceed saved prefill |

KV reuse depends on compatible token prefixes and model state. Similar meaning alone does not produce a hit. Cached tensors are sensitive. Separate trust domains, restrict access, and change the namespace with model revision, adapter, tokenizer or cache layout changes. A key prefix is only a naming convention. Enforce boundaries with ACLs and independent resources where required.

## Distributed KV cache options

The [reference architecture](architecture.png) uses AWS. Choose one path based on who should operate the cache and where your GPUs run.

| Environment | Example stack | Who operates the cache? |
|---|---|---|
| AWS | vLLM + LMCache + [ElastiCache for Valkey](https://docs.aws.amazon.com/AmazonElastiCache/latest/dg/distributed-kv-caching.html) | AWS manages the specialized cache cluster. You run LMCache. |
| Tencent Cloud | vLLM + [FlexKV](https://github.com/taco-project/FlexKV) on GPU hosts | You run Tencent's open-source cache manager and configure shared storage or peer transfer. |
| Google Cloud | LMCache + [Bigtable](https://docs.lmcache.ai/mp/l2_storage/bigtable.html) or [Managed Lustre](https://cloud.google.com/blog/products/storage-data-transfer/choosing-google-cloud-managed-lustre-for-your-external-kv-cache) | Google manages storage. You configure KV reuse. |
| Alibaba Cloud | [PAI FlashKV](https://www.alibabacloud.com/help/en/pai/inferx-kv-cache) | PAI provides a dedicated service for supported deployments. |
| Azure, other clouds or on-premises | LMCache + [Mooncake Store](https://docs.lmcache.ai/kv_cache/mooncake.html) | You deploy and operate the distributed cache. |

Only AWS has an optional cloud adapter example in this repository. The other rows are design alternatives. FlexKV and FlashKV change the integration above the storage layer too. A generic Redis or Valkey endpoint alone cannot enable cross-worker KV reuse.

## Local host memory

Use a **new environment** on a supported Linux GPU machine. Preserve the historical vLLM 0.8.5.post1 environment. Select a matched CUDA, PyTorch, vLLM and LMCache build using the [installation guide](https://docs.lmcache.ai/getting_started/installation.html) and [compatibility matrix](https://docs.lmcache.ai/getting_started/compatibility.html). The external MP connector requires vLLM 0.20.0 or newer. The AWS path below follows its documented LMCache 0.5.8rc1 or newer requirement. These are lower bounds, not a tested package lock. Verify the installed server supports the flags in [server.py](../deploy/lmcache/server.py) and use the same LMCache release across participating hosts.

```bash
python3 -m pip check
python3 -c 'import torch, vllm, lmcache; print(torch.__version__, vllm.__version__, lmcache.__version__)'
python3 -c 'from lmcache.integration.vllm.lmcache_mp_connector import LMCacheMPConnector'
lmcache server --help
export PYTHONHASHSEED=0
export LMCACHE_API_KEY_FILE="$HOME/.inference-lab-lmcache.key"
python3 - <<'PY'
import os, secrets
path = os.environ["LMCACHE_API_KEY_FILE"]
with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
    f.write(secrets.token_urlsafe(32))
PY
python3 deploy/lmcache/server.py
python3 deploy/lmcache/server.py --start
```

Create the key once and retain it. The first invocation checks settings only. The second starts an MP server on loopback port 5555 with a 4 GB L1 budget and 256-token chunks. Confirm free host memory and pinned memory limits. Keep auxiliary ports private. In a second shell with the same environment, export a distinct VLLM_API_KEY and set the following.

```bash
export LMCACHE_API_KEY_FILE="$HOME/.inference-lab-lmcache.key"
export MODEL_DIR="$HOME/ai-platform-lab/models/qwen-3b"
bash deploy/lmcache/engine.sh
```

Use a third shell with the same vLLM credential to run the benchmark. Verify the engine loads the MP connector. The connector requests recomputation if a KV load fails. A successful response alone gives no evidence of a cache hit. Stop the engine first. Before shutting down the server, wait for outstanding L2 writes to drain and follow the AWS shutdown procedure linked below.

## Optional shared L2 on AWS

The example targets the **distributed KV caching** feature of node-based ElastiCache for Valkey 9.1+ on cache.i8ge.48xlarge using the large-object module. This is a specialized infrastructure choice. Confirm regional availability, price and supported configuration with AWS before planning a PoC. A generic Redis endpoint or a serverless cache does not satisfy this profile.

1. Use an existing deployment in a private AWS VPC, colocated with GPU clients in one Availability Zone. This integration uses TLS over TCP 6379 and the `blob-tcp` transport. It requires no EFA setup. RDMA is a separate experiment.
2. Follow [AWS setup steps 7–9](https://docs.aws.amazon.com/AmazonElastiCache/latest/dg/distributed-kv-caching-getting-started.html) and [Valkey adapter requirements](https://docs.lmcache.ai/mp/l2_storage/valkey.html). Verify the module on all shards, your Valkey user permissions including the probe key, and the credential argument order of the installed adapter and GLIDE versions. Resolve incompatibilities before launch.
3. Install matching `valkey-glide-sync` (at least 2.3.0 for blob-tcp) and `boto3` in the server environment. Confirm support for the LMCACHE_VALKEY_USERNAME and LMCACHE_VALKEY_PASSWORD environment variables. Keep a plain password string in Secrets Manager. The GPU role needs access to that one secret and, for a customer-managed key, suitable decrypt permissions. Never include the password in the command.
4. Stop the local experiment before starting this one. Set the same local API key file and PYTHONHASHSEED as above. Replace the example values.

```bash
export AWS_REGION=us-east-1
export CACHE_ENDPOINT=example.example.cache.amazonaws.com
export CACHE_USER=inference-lab
export CACHE_SECRET_ID=inference/lab/valkey
export CACHE_NAMESPACE=labA-qwen-rev1-fp16-tp1
python3 deploy/lmcache/server.py --backend elasticache
```

This command validates the shape of the settings offline. On a reviewed AWS environment only, add `--start` to fetch the secret and run LMCache. The adapter has a 1,800 second per-key TTL. Capacity pressure may evict keys earlier. Restart the engine using the same connector. Rotation requires the server to refresh credentials by restarting. Restrict process inspection and logs to trusted operators.

**Prove remote reuse.** Send a long shared prefix on host A and allow asynchronous writes to complete. Send the same prefix with a changed suffix on a cold host B, using identical model, dtype, parallelism, chunk size, hashing and namespace. Check LMCache retrieval metrics, ElastiCache read traffic and P95 TTFT. Use a new namespace for a negative control. Separate host-memory hits from L2 hits. Stop if transfer and queue time outweigh prefill savings.

## Terraform scope

[The module](../deploy/terraform/main.tf) uses an existing GPU role, secret ARN and two existing security groups. A non-null `integration` adds an inline role policy and one ingress rule. It never creates the cache, secret, cluster, instances or VPC. With no input, it manages zero resources. Run in a dedicated state. Clearing a previously configured input would remove managed access on apply.

```bash
terraform -chdir=deploy/terraform init -backend=false
terraform -chdir=deploy/terraform validate
```

For a reviewed plan, supply an ignored tfvars file with an `integration` object containing `gpu_role_name`, `secret_arn`, `gpu_sg_id` and `cache_sg_id`. Use AWS_REGION and a role in the intended account. Check existing rules, egress and KMS separately. Avoid mixing standalone rules with inline rules on the same group. The lab and CI never run apply.
