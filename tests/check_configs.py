"""Static consistency checks. Run from the repository root with PyYAML installed."""
import json
from pathlib import Path
import yaml


def load(name):
    return yaml.safe_load(Path(name).read_text())


for path in Path(".").rglob("*.y*ml"):
    list(yaml.safe_load_all(path.read_text()))

for path in Path("deploy").rglob("*.json"):
    json.loads(path.read_text())

gpu = load("compose.yaml")["services"]["vllm"]
router = load("deploy/dynamo/compose.yaml")["services"]["router"]
for svc, count in [(gpu, 1), (router, 2)]:
    assert all(x.startswith("127.0.0.1:") for x in svc["ports"])
    assert len(svc["deploy"]["resources"]["reservations"]["devices"][0]["device_ids"]) == count
    assert svc["volumes"][0]["read_only"]
    assert ":latest" not in svc["image"]

dep, svc = yaml.safe_load_all(Path("deploy/k8s/vllm.yaml").read_text())
pod = dep["spec"]["template"]
assert svc["spec"]["selector"] == pod["metadata"]["labels"]
assert svc["spec"]["type"] == "ClusterIP"
worker = pod["spec"]["containers"][0]
assert worker["image"] == gpu["image"]
assert worker["resources"]["limits"]["nvidia.com/gpu"] == 1
assert worker["env"][0]["valueFrom"]["secretKeyRef"]["key"] == "api-key"
assert [x if not x.startswith("$") else "--enable-prefix-caching"
        for x in gpu["command"]] == worker["args"]
prom = load("deploy/monitoring/prometheus.yml")
assert prom["scrape_configs"][0]["static_configs"][0]["targets"] == ["127.0.0.1:8000"]
assert len(load("deploy/monitoring/alerts.yml")["groups"][0]["rules"]) == 3
print("YAML, JSON and topology consistency checks passed.")
