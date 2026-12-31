# Validation record and release checklist

## Verification boundary for v0.1

| Layer | Checked during packaging | Still requires |
|---|---|---|
| Python 3.12 | Unit tests, HTTP loopback, fixture authentication, error paths, HTML rendering, route replay | Real model, GPU and traffic traces |
| Deployment files | YAML/JSON parsing, service mapping, model flags, shell syntax, offline adapter construction | Docker Compose, registry pulls and GPU driver validation |
| Observability | Provisioning files and scrape targets inspected | promtool, live series, rules and dashboard rendering |
| Cluster and AWS | Manifest consistency, optional fields, documented interfaces | Cluster dry run, Terraform validation, IAM and live L2 tests |

[GitHub Actions](../.github/workflows/ci.yml) defines additional validation without cloud credentials. Its presence does not certify a passing remote run. No model inference, remote customer trial or cost reduction was measured while packaging.

## Sources for the deployment examples

* [vLLM Docker](https://docs.vllm.ai/en/v0.8.5.post1/deployment/docker.html), [engine arguments](https://docs.vllm.ai/en/v0.8.5.post1/serving/engine_args.html), [metrics](https://docs.vllm.ai/en/v0.8.5/serving/metrics.html). The Compose and Kubernetes examples use the same historical version for lab continuity.
* [NVIDIA runtime artifacts](https://docs.nvidia.com/dynamo/v1.8.0/reference/release-artifacts), [KV routing](https://docs.nvidia.com/dynamo/v1.8.0/cli/kv-aware-routing), [vLLM examples](https://docs.nvidia.com/dynamo/recipes/cli-templates/v-llm). Use a matching source checkout with the bundled runtime.
* [LMCache engine compatibility](https://docs.lmcache.ai/getting_started/compatibility.html), [Valkey transport](https://docs.lmcache.ai/mp/l2_storage/valkey.html).
* [AWS distributed KV caching](https://docs.aws.amazon.com/AmazonElastiCache/latest/dg/distributed-kv-caching.html), [setup and limitations](https://docs.aws.amazon.com/AmazonElastiCache/latest/dg/distributed-kv-caching-getting-started.html), [observability](https://docs.aws.amazon.com/AmazonElastiCache/latest/dg/distributed-kv-caching-monitoring.html).
* [Terraform security group rule](https://registry.terraform.io/providers/hashicorp/aws/latest/docs/resources/vpc_security_group_ingress_rule).

## Before publishing

1. Review the MIT license and contributor attribution. Keep model assets, private benchmarks, TF state, credentials, real endpoints and customer names outside version control.
2. Run `make test` and `make demo`. For static configuration checks install PyYAML in a disposable environment and run `python3 tests/check_configs.py`.
3. From the extracted repository root, initialize Git locally and review the staged content.

```bash
git init -b main
git add .
git diff --cached --check
git diff --cached --stat
git status --short
```

4. Review every staged file before committing. Publish only to the intended repository with permission. Retain hidden files such as .github and .gitignore.
5. For each future measured result, record hardware, software versions, flags, workload, run count, cache state and failures. Include raw sanitized artifacts and separate estimates from measurements.
