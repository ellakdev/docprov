# SPDX-License-Identifier: EUPL-1.2
# Local checks and build entry points. `make check` is the CI equivalent.

SHELL := /bin/bash
.DEFAULT_GOAL := help

# The package is run from the source tree (src layout) without a separate install step.
export PYTHONPATH := $(CURDIR)/src$(if $(PYTHONPATH),:$(PYTHONPATH),)

PY ?= python
# COMMIT_BASE: check only the commits after this revision (default: every commit)
COMMIT_BASE ?=
FIXTURES_OUT ?= fixtures/generated
DEMO_OUT ?= reports/demo
IMAGE ?= ai4evidence:local
VERSION := $(shell sed -n 's/^version = "\(.*\)"/\1/p' pyproject.toml 2>/dev/null)
SYFT_EXCLUDES := --exclude './fixtures/generated/**' --exclude './build/**' --exclude './reports/**' --exclude './.venv/**'
PYTEST_ARGS ?=
# Comparative evaluation (tools/evalcmp): candidate-only environment and model store, outside the product.
EVAL_HOME ?= $(HOME)/.cache/ai4evidence
EVAL_VENV ?= $(EVAL_HOME)/eval-venv
EVAL_MODELS ?= $(EVAL_HOME)/eval-models
EVALCMP_OUT ?= reports/eval-compare
EVALCMP_ARGS ?=
EVALCMP_PDF ?= reports/eval-compare/interim-report.pdf

.PHONY: models help sync lint format typecheck test licences commits check fixtures fixtures-lock no-real-data demo build sbom verify-host train-classifier eval cases eval-env eval-compare eval-report eval-report-pdf

help:
	@echo "targets: sync lint format typecheck test licences commits check fixtures demo build sbom verify-host"

sync: ## install the locked environment and the package itself
	uv sync --frozen
	env -u UV_NO_EDITABLE uv pip install --no-deps --editable .

models: ## download the model files pinned in models.lock (build time only) and verify their SHA-256
	$(PY) tools/fetch_models.py

lint: ## ruff and REUSE licence headers
	$(PY) -m ruff check .
	$(PY) -m ruff format --check .
	$(PY) -m reuse lint
	$(PY) tools/build_schemas.py --check

format:
	$(PY) -m ruff format .
	$(PY) -m ruff check --fix .

typecheck:
	$(PY) -m mypy

test:
	$(PY) -m pytest -q $(PYTEST_ARGS)

licences: ## no AGPL, non-commercial or unknown licence in the installed environment
	$(PY) tools/check_licences.py

commits: ## one-line Conventional Commits; DCO sign-off is a warning unless DCO_STRICT=1
	$(PY) tools/check_commits.py --repo . $(if $(COMMIT_BASE),--range $(COMMIT_BASE)..HEAD)

check: lint typecheck licences commits no-real-data test

FIXTURES_ABS = $(abspath $(FIXTURES_OUT))

fixtures: ## build the synthetic set into FIXTURES_OUT, verify boxes and identifiers, check sources and lock
	cd fixtures/generator && $(PY) -m ai4e_fixtures.build --out $(FIXTURES_ABS)
	cd fixtures/generator && $(PY) -m ai4e_fixtures.verify --out $(FIXTURES_ABS)
	$(PY) tools/check_sources.py $(FIXTURES_ABS)
	$(PY) tools/fixtures_lock.py $(FIXTURES_ABS) --check

fixtures-lock: ## rebuild the set and rewrite fixtures/manifest.lock.json (review the diff)
	cd fixtures/generator && $(PY) -m ai4e_fixtures.build --out $(FIXTURES_ABS)
	cd fixtures/generator && $(PY) -m ai4e_fixtures.verify --out $(FIXTURES_ABS)
	$(PY) tools/fixtures_lock.py $(FIXTURES_ABS) --write

train-classifier: ## train the document-type classifier on the dev split of FIXTURES_OUT and record its SHA-256
	$(PY) tools/train_classifier.py --set $(FIXTURES_ABS)

eval: ## classification accuracy and per-field exact match on the test split (reports/eval.json)
	$(PY) tools/eval_extract.py --set $(FIXTURES_ABS) --out reports/eval.json

cases: ## run the four reference cases and the synthetic test split end to end (reports/cases-summary.json)
	$(PY) tools/run_cases.py --set $(FIXTURES_ABS) --out reports/cases-summary.json

eval-env: ## candidate-only Python 3.14 environment and pinned candidate models for the comparative evaluation
	UV_PYTHON_DOWNLOADS=automatic uv venv --python 3.14 $(EVAL_VENV)
	VIRTUAL_ENV=$(EVAL_VENV) uv pip install --index-strategy unsafe-best-match \
		--extra-index-url https://download.pytorch.org/whl/cpu -r tools/evalcmp/requirements-candidates.txt
	$(EVAL_VENV)/bin/python tools/evalcmp/fetch_candidates.py $(EVAL_MODELS) $(EVAL_HOME)/models \
		$$(dirname $$(find /usr/share/tesseract-ocr -name osd.traineddata | head -1))

eval-compare: ## comparative evaluation on the frozen test split (thresholds: dev split) -> EVALCMP_OUT/*.json
	AI4E_EVAL_PY=$(EVAL_VENV)/bin/python AI4E_EVAL_MODELS=$(EVAL_MODELS) \
		$(PY) -m tools.evalcmp run --out $(EVALCMP_OUT) $(EVALCMP_ARGS)

eval-report: ## freeze EVALCMP_OUT/*.json in docs/evaluation/results/ and render docs/evaluation/interim-report.md
	@mkdir -p docs/evaluation/results
	cp $(EVALCMP_OUT)/*.json docs/evaluation/results/
	$(PY) -m tools.evalcmp render --results docs/evaluation/results --out docs/evaluation/interim-report.md

eval-report-pdf: ## export the rendered report to PDF (EVALCMP_PDF)
	$(PY) -m tools.evalcmp pdf --md docs/evaluation/interim-report.md --out $(EVALCMP_PDF)

no-real-data: ## search tracked files for forbidden real identifiers (hashes only)
	$(PY) tools/check_no_real_data.py

demo: ## run the four reference cases; outputs under DEMO_OUT, one PASS/FAIL line per case
	$(PY) tools/run_cases.py --demo $(DEMO_OUT)

build: ## build the release image (needs Docker)
	docker build --target release -t $(IMAGE) .

sbom: ## SPDX JSON bill of materials of the environment, sources and models (reports/sbom.spdx.json)
	@mkdir -p reports
	syft scan dir:. --source-name ai4evidence --source-version $(VERSION) $(SYFT_EXCLUDES) -o spdx-json=reports/sbom.syft.json -q
	$(PY) tools/sbom.py reports/sbom.syft.json --out reports/sbom.spdx.json

verify-host: ## needs Docker: build, demo with --network none, fresh clone reproduces (reports/host-verify.json)
	tools/verify_host.sh $(IMAGE)
