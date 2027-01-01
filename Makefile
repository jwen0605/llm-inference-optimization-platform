.DEFAULT_GOAL := help
.PHONY: help gpu-benchmark dynamo-install dynamo-start dynamo-benchmark dynamo-compare dynamo-stop cache-baseline cache-shared cache-managed cache-compare cost test
WORKERS ?= 2
ROUTER_MODE ?= kv
GROUPS_COUNT ?= 3
RESULTS ?= results
PROFILE ?= hr
PHASE ?= read
COST_ARGS ?= --sensitivity
MODEL_ID ?= Qwen/Qwen2.5-3B-Instruct
export RESULTS PROFILE

help:
	@echo '1: gpu-benchmark | 2: dynamo-install/start/benchmark/compare/stop | 3: cache-baseline/shared/managed PHASE=prime|read|control, cache-compare | Offline: cost test'

gpu-benchmark:
	python3 -m lab.local --model "$(MODEL_ID)"

dynamo-install:
	@command -v curl >/dev/null
	@python3 -c 'import sys; sys.exit(sys.version_info < (3,10))'
	nvidia-smi
	docker compose -f deploy/dynamo/compose.yaml pull router

dynamo-start:
	WORKERS=$(WORKERS) ROUTER_MODE=$(ROUTER_MODE) bash dynamo.sh up

dynamo-benchmark:
	bash dynamo.sh bench $(GROUPS_COUNT)

dynamo-compare:
	python3 -m lab.compare "$(RESULTS)" --groups "$(GROUPS_COUNT)"

dynamo-stop:
	bash dynamo.sh down

cache-baseline:
	bash trial.sh gpu "$(PHASE)"

cache-shared:
	bash trial.sh shared "$(PHASE)"

cache-managed:
	bash trial.sh elasticache "$(PHASE)"

cache-compare:
	python3 -m lab.compare "$(RESULTS)" --phase "$(PHASE)"

cost:
	python3 cost_calculator.py $(COST_ARGS)

test:
	python3 -m unittest discover -v
