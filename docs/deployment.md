# Deployment guide

Use an isolated lab host on a private network. Keep inference, telemetry, discovery and cache endpoints off the public internet. Local Docker examples require Linux, a compatible NVIDIA driver and Container Toolkit, and Docker Compose v2. Inspect images and pin reviewed digests for use beyond this exercise. The historical vLLM version is for reproducing a single-user lab only.

## One GPU with local Qwen weights

Skip Compose if you already have vLLM running. A second copy can exhaust the GPU and conflict on port 8000. The client defaults to localhost. An SSH tunnel can connect a laptop to a loopback-only service.

```bash
ssh -N -L 8000:127.0.0.1:8000 ubuntu@YOUR_GPU_HOST
```

For a new Compose instance, use a **free** GPU 0 on the Linux host. The existing model directory must contain a complete Hugging Face snapshot with weights, configuration, tokenizer and chat template. Avoid symlinks outside the mount. The container reads those files directly. It needs neither your host Python environment nor a copy of the weights in the image.

```bash
nvidia-smi
df -h /
export MODEL_DIR="$HOME/ai-platform-lab/models/qwen-3b"
test -s "$MODEL_DIR/config.json" && ls "$MODEL_DIR"/*.safetensors
# Generate a fresh key ONLY for a new lab server, in this shell
export VLLM_API_KEY="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
export APC_FLAG=--no-enable-prefix-caching
docker compose config --quiet
docker compose up -d --wait --wait-timeout 300
curl -fsS http://127.0.0.1:8000/health
python3 -m lab.bench --requests 4 --concurrency 1 --out results/probe.json
```

Use [the experiment plan](experiments.md). When ready to change APC on this dedicated lab instance, run the following. This replaces that container and clears its in-memory cache.

```bash
export APC_FLAG=--enable-prefix-caching
docker compose up -d --wait --wait-timeout 300
docker compose logs --tail 60 vllm
```

Confirm the startup log reflects the intended setting. Log data and rendered Compose configuration can contain private information. Avoid posting them without review. On startup failure, check free VRAM, the driver, mount permissions and the image architecture. The image uses FP16, eager execution, 4,096 context tokens and up to 16 sequences with a GPU memory budget of 0.85. An idle GPU can still reserve VRAM for weights and KV capacity. Check running and waiting requests, utilization and KV occupancy together. Run `docker compose down` to release this stack's GPU.

## Monitoring on the Linux host

This independent stack uses host networking and loopback bindings to scrape the local vLLM service. It assumes the lab exposes /metrics locally without a token. If your endpoint requires authorization, configure Prometheus with a mounted credentials file first. Never disable authentication to make a scrape work.

```bash
curl -fsS http://127.0.0.1:8000/metrics | grep '^vllm:' | head
read -rs -p 'New Grafana admin password: ' GRAFANA_PASSWORD
export GRAFANA_PASSWORD
docker compose -f deploy/monitoring/compose.yaml up -d
```

Use localhost port 9090 for Prometheus targets and alerts, and port 3000 for Grafana. Forward those ports with SSH when remote. Sign in as admin and open **Inference | vLLM**. The six panels show TTFT, token rate, queue, active requests, KV occupancy and scrape health. Missing series are unknown. The rules detect scrape failures, persistent queueing and slow first tokens. They evaluate locally. Delivery to email, paging or a cloud notification service requires a separate Alertmanager or managed alert policy. GPU SM and DRAM activity require a GPU exporter and are outside the included dashboard.

Stop with `docker compose -f deploy/monitoring/compose.yaml down`. The named Prometheus volume remains. The Grafana container is disposable.

## Two GPUs with NVIDIA Dynamo

Use another host with two available GPUs supported by the NVIDIA runtime, compatible drivers, NGC access, disk capacity and outbound model access. The example defaults to Qwen3-0.6B, independent of the single-T4 model. The router runs inside the frontend. Workers publish KV events over ZMQ. The wrapper uses NVIDIA's matching launch script so that worker flags and event ports follow the selected release.

```bash
git clone --depth 1 --branch v1.8.0 https://github.com/ai-dynamo/dynamo.git ../dynamo-1.8.0
export DYNAMO_SRC="$(cd ../dynamo-1.8.0 && pwd)"
cat "$DYNAMO_SRC/examples/backends/vllm/launch/agg_router.sh"
docker compose -f deploy/dynamo/compose.yaml config --quiet
docker compose -f deploy/dynamo/compose.yaml up
```

Review upstream discovery settings, model access and GPU assignments before launch. The repository is mounted read-only. If the upstream script needs writable directories, use a disposable working copy inside the runtime. No external discovery or NATS service is provisioned. In a second shell, wait for both workers to register. Inspect the model ID returned by the server.

```bash
curl -fsS http://127.0.0.1:8000/v1/models
curl -fsS http://127.0.0.1:8081/metrics | head
curl -fsS http://127.0.0.1:8082/metrics | head
# Isolated frontend only. Do not send an unrelated inference key.
env -u VLLM_API_KEY MODEL_NAME=Qwen/Qwen3-0.6B bash lab/sweep.sh routed 4
```

Change MODEL_NAME to match the endpoint if needed. Check logs for cache events and traffic per worker. Stop in the original shell with Ctrl-C and `docker compose -f deploy/dynamo/compose.yaml down`. This wrapper has no gateway, tenant isolation or API authentication. Its disposable model cache may download again after recreation.

## Kubernetes scaffold

Use an existing GPU cluster with a working NVIDIA device plugin, an isolated namespace, permitted image pull, and a prepopulated PVC named `qwen-weights` with the snapshot at its root. Supply a Secret named `inference-auth` with field `api-key` through your secret manager. Apply namespace ingress restrictions before deployment. ClusterIP can be reachable by other pods.

```bash
kubectl config current-context
kubectl kustomize deploy/k8s
kubectl -n inference-lab apply --dry-run=server -k deploy/k8s
```

After review, `kubectl -n inference-lab apply -k deploy/k8s` deploys one GPU pod. Check `kubectl -n inference-lab rollout status deployment/qwen` and use `kubectl -n inference-lab port-forward svc/qwen 8000:8000`. Recreate avoids requiring a spare GPU at rollout and causes downtime. For multiple replicas, plan model placement, volume access modes, cache locality, GPU capacity and availability before changing replicas. This Service alone does not implement KV-aware routing. Remove only the lab resources with `kubectl -n inference-lab delete -k deploy/k8s`. Existing PVC and Secret are external.

## Verification and references

| Layer | Checked during packaging | Still requires |
|---|---|---|
| Python 3.12 | Unit tests, HTTP loopback, fixture authentication, error paths, HTML rendering, route replay | Real model, GPU and traffic traces |
| Deployment files | YAML/JSON parsing, service mapping, model flags, shell syntax, offline adapter construction | Docker Compose, registry pulls and GPU driver validation |
| Observability | Provisioning files and scrape targets inspected | promtool, live series, rules and dashboard rendering |
| Cluster and AWS | Manifest consistency, optional fields, documented interfaces | Cluster dry run, Terraform validation, IAM and live L2 tests |

[GitHub Actions](../.github/workflows/ci.yml) defines additional validation without cloud credentials. Its presence does not certify a passing remote run. No model inference, remote customer trial or cost reduction was measured while packaging.

### Component documentation

* [vLLM Docker](https://docs.vllm.ai/en/v0.8.5.post1/deployment/docker.html), [engine arguments](https://docs.vllm.ai/en/v0.8.5.post1/serving/engine_args.html), [metrics](https://docs.vllm.ai/en/v0.8.5/serving/metrics.html). The Compose and Kubernetes examples use the same historical version for lab continuity.
* [NVIDIA runtime artifacts](https://docs.nvidia.com/dynamo/v1.8.0/reference/release-artifacts), [KV routing](https://docs.nvidia.com/dynamo/v1.8.0/cli/kv-aware-routing), [vLLM examples](https://docs.nvidia.com/dynamo/recipes/cli-templates/v-llm). Use a matching source checkout with the bundled runtime.
* [LMCache engine compatibility](https://docs.lmcache.ai/getting_started/compatibility.html), [Valkey transport](https://docs.lmcache.ai/mp/l2_storage/valkey.html).
* [AWS distributed KV caching](https://docs.aws.amazon.com/AmazonElastiCache/latest/dg/distributed-kv-caching.html), [setup and limitations](https://docs.aws.amazon.com/AmazonElastiCache/latest/dg/distributed-kv-caching-getting-started.html), [observability](https://docs.aws.amazon.com/AmazonElastiCache/latest/dg/distributed-kv-caching-monitoring.html).
* [Terraform security group rule](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/resources/vpc_security_group_ingress_rule).
