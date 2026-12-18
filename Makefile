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
PYTEST_ARGS ?=

.PHONY: help sync lint format typecheck test licences commits check fixtures demo build sbom

help:
	@echo "targets: sync lint format typecheck test licences commits check fixtures demo build sbom"

sync: ## install the locked environment and the package itself
	uv sync --frozen
	env -u UV_NO_EDITABLE uv pip install --no-deps --editable .

lint: ## ruff and REUSE licence headers
	$(PY) -m ruff check .
	$(PY) -m ruff format --check .
	$(PY) -m reuse lint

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

check: lint typecheck licences commits test

fixtures:
	@echo "fixtures: the synthetic document generator is not available yet" >&2; exit 1

demo:
	@echo "demo: the reference cases are not available yet" >&2; exit 1

build:
	@echo "build: the release image is not defined yet" >&2; exit 1

sbom:
	@echo "sbom: not available yet" >&2; exit 1
