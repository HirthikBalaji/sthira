.PHONY: setup test gen solve bench-small bench-full plots docs-numbers deploy destroy local-aws

PYTHON ?= .venv/bin/python
PIP ?= .venv/bin/pip
PYTEST ?= .venv/bin/pytest
RUFF ?= .venv/bin/ruff
MYPY ?= .venv/bin/mypy

setup:
	python3.12 -m venv .venv
	$(PIP) install --upgrade pip
	$(PIP) install -e ".[dev,bench]"

test:
	$(RUFF) check solver tests bench
	$(MYPY) solver tests bench
	$(PYTEST) -q

gen:
	$(PYTHON) -m solver.cli generate --n-guests 400 --seed 42 --out results/demo_instance.json

solve:
	$(PYTHON) -m solver.cli solve --instance results/demo_instance.json --out results/demo_plan.json

bench-small:
	$(PYTHON) -m bench.run_bench --config bench/configs/small.json --out results/bench_small.json

bench-full:
	$(PYTHON) -m bench.run_bench --config bench/configs/full.json --out results/bench_full.json

plots:
	$(PYTHON) -m bench.plots --in results/bench_full.json --out-dir results/

docs-numbers:
	$(PYTHON) -m bench.analyze --in results/bench_full.json --update-doc docs/BENCHMARK.md

deploy:
	sam build --template-file infra/template.yaml
	$(PYTHON) infra/build_zips.py
	sam deploy --guided --capabilities CAPABILITY_IAM

destroy:
	sam delete --stack-name $${AWS_STACK_NAME:-sthira-stack}

local-aws:
	docker build --platform linux/amd64 -t sthira-solve:local -f lambdas/solve/Dockerfile .
	$(PYTHON) -m lambdas.local_aws_runner
