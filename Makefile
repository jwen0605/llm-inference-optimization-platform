.DEFAULT_GOAL := help
.PHONY: help install start benchmark compare cost stop test single-gpu
WORKERS ?= 2
ROUTER_MODE ?= kv
GROUPS_COUNT ?= 3
RESULTS ?= results
COST_ARGS ?= --sensitivity
MODEL_ID ?= Qwen/Qwen2.5-3B-Instruct

help:
	@echo 'Dynamo: install start benchmark stop | Single GPU: single-gpu | Two hosts: compare | Offline: cost test'

install:
	@command -v curl >/dev/null
	@python3 -c 'import sys; sys.exit(sys.version_info < (3,10))'
	nvidia-smi
	docker compose -f deploy/dynamo/compose.yaml pull router

start:
	WORKERS=$(WORKERS) ROUTER_MODE=$(ROUTER_MODE) bash dynamo.sh up

benchmark:
	bash dynamo.sh bench $(GROUPS_COUNT)

stop:
	bash dynamo.sh down

single-gpu:
	python3 -m lab.local --model "$(MODEL_ID)"

compare:
	python3 -m lab.compare "$(RESULTS)"

cost:
	python3 cost_calculator.py $(COST_ARGS)

test:
	python3 -m unittest discover -v
