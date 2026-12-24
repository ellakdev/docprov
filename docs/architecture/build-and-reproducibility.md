<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# Build and reproducibility

The aim is that the same input, configuration and image give the same output, on any Linux host with
Docker, without network access at run time
([ADR-0002](../adr/0002-linux-containers-cpu-only.md),
[ADR-0014](../adr/0014-no-network-pinned-models.md)). This page describes how that is achieved and how
to check it. Installation and day-to-day use are in [../INSTALL.md](../INSTALL.md).

## Pinned inputs

| What | Where pinned | How it is checked |
|---|---|---|
| Python | `.python-version`, `requires-python = ">=3.15,<3.16"` in `pyproject.toml` | uv refuses other versions |
| Python dependencies | `uv.lock` | `uv sync --frozen` fails if the lock and `pyproject.toml` disagree |
| Base images and uv | `Dockerfile`: every `FROM` and `COPY --from` carries a `@sha256:` digest | Docker resolves by digest |
| Build tools (syft, hadolint) | `Dockerfile` `ARG …_VERSION` and `…_SHA256` | Checksum verified at build |
| Model files | `models.lock` | `tools/fetch_models.py` verifies each file's SHA-256 |
| Document-type classifier | `config/stages/classification.yaml` `model.sha256` | Verified when the stage loads the model |
| Configuration | `config/` | Its digest is written to every output (`processing.config_digest`) |

## models.lock

`models.lock` lists every model file the pipeline reads, by source, revision and SHA-256, with the
licence of the code that loads it and the licence of the weights:

| Model | Source | Revision | Used by | Code / weights licence |
|---|---|---|---|---|
| `tessdata_best` (`ell`, `eng`) | tesseract-ocr/tessdata_best | `e12c65a9…` | `text` (OCR) | Apache-2.0 / Apache-2.0 |
| `docling_layout_heron` | docling-project/docling-layout-heron | `8f39ad3c…` | `text` (layout) | MIT / Apache-2.0 |
| `docling_tableformer` | docling-project/docling-models | `fc0f2d45…` | `text` (tables) | MIT / CDLA-Permissive-2.0 |

`make models` (`tools/fetch_models.py`) downloads the files into the model store and stops on any
checksum mismatch. It runs at build time only. Stages never download: they read the files from the
store (`AI4E_MODELS`, default `~/.cache/ai4evidence/models`, `/opt/models` in the release image). The
revisions in use are recorded in each output under `processing.components[].model_revisions`.

The document-type classifier is not in `models.lock`: it is a small JSON model trained from the
synthetic set and committed in `src/ai4evidence/resources/doc-type-classifier.json`. `make
train-classifier` retrains it and rewrites its SHA-256 in the stage configuration.

## No network at run time

Three layers keep stages off the network:

1. **Release image.** The image sets `AI4E_FORBID_NETWORK=1` and `HF_HUB_OFFLINE=1`, and it is run
   with `docker run --network none` (see `tools/verify_host.sh`).
2. **Runner.** Every stage runs as a child process with `CUDA_VISIBLE_DEVICES=""`,
   `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1` and `OMP_THREAD_LIMIT=1`. With
   `AI4E_FORBID_NETWORK=1` the runner first runs a probe and refuses to start if a connection is not
   blocked.
3. **In-process guard** (`src/ai4evidence/netguard.py`). Installed in each stage process before stage
   code is imported, it makes every IPv4 and IPv6 socket connection fail; Unix-domain sockets stay
   allowed for local IPC. This covers development containers, where OS-level network namespaces are not
   available.

ADR-0014 also mentions OS-level isolation (`unshare -rn`) for development; at this version only the
in-process guard and Docker's `--network none` are implemented.

## Release image

The `Dockerfile` has four targets:

| Target | Purpose |
|---|---|
| `base` | Development base: Python 3.15, Tesseract with Greek and English, poppler-utils, qpdf, Rust |
| `devcontainer` | Development environment (used by `compose.yml`): the base packages plus syft and hadolint, pinned by version and SHA-256 |
| `release-build` | Compilers (gcc, Rust for glossAPI), `uv sync --frozen --no-dev`, `make models` into `/opt/models`; `SOURCE_DATE_EPOCH=0` |
| `release` | Runtime only: Python virtual environment, model store, Tesseract, `config/`, `schemas/`, reference cases. No compilers. Runs as non-root user 10001 with entrypoint `ai4evidence` |

`make build` builds the `release` target. When the image runs, the caller can pass its digest as
`AI4E_IMAGE_DIGEST`; it is then written into every component's `artifact_digest` in the output
(otherwise `unknown`).

`make verify-host` (`tools/verify_host.sh`, needs Docker) builds the image, runs the four reference
cases inside it with `--network none`, builds again from a fresh clone of `HEAD`, and compares the
outputs apart from timestamps and job and document IDs. It writes `reports/host-verify.json`. It
needs a Docker host and is not part of `make check`.

## Determinism

- Stage outputs do not include timings: durations go to the log only, so two runs of the same input
  differ only in `document_id`, `job_id` and timestamps.
- Element IDs are derived from content order (`e-1`, `w1-1`, …) or field names (`f-tax-id`), not
  from random values.
- OCR runs single-threaded (`OMP_THREAD_LIMIT=1`) on CPU only.

## SBOM

`make sbom` scans the repository with syft (SPDX JSON) and completes the scan with `tools/sbom.py`:

- the licence of every installed Python package, from its metadata;
- one package per model in `models.lock`, with the weights licence as declared licence and the code
  licence in a comment;
- Tesseract, the one native runtime dependency;
- the project itself (EUPL-1.2).

It fails if a licence stays unknown or is not allowed. The result is `reports/sbom.spdx.json`.

## Licence policy

([ADR-0006](../adr/0006-licensing-and-dependency-policy.md))

- Code is EUPL-1.2; documentation and configuration are CC-BY-4.0; lock files are CC0-1.0. Every file
  carries an SPDX header or is covered by `REUSE.toml`; `make lint` runs `reuse lint`.
- `make licences` (`tools/check_licences.py`) inspects the installed environment and fails on AGPL,
  non-commercial, source-available or unknown licences. Permissive and weak-copyleft licences pass;
  other exceptions must be listed with a reason in `config/licence-allowlist.yaml`.
- Model weights are checked through `models.lock` and the SBOM.

## Make targets

| Target | What it does |
|---|---|
| `sync` | Install the locked environment and the package (editable) |
| `models` | Download the model files in `models.lock` and verify their SHA-256 |
| `lint` | ruff (check and format), REUSE, and `tools/build_schemas.py --check` (generated schemas are up to date) |
| `format` | ruff format and fixes |
| `typecheck` | mypy |
| `test` | pytest (unit and pipeline tests in `tests/`) |
| `licences` | Dependency licence check |
| `commits` | One-line Conventional Commit messages; DCO sign-off is a warning unless `DCO_STRICT=1` |
| `no-real-data` | Search tracked files for the hashed identifiers in `config/forbidden-identifiers.yaml` |
| `check` | `lint`, `typecheck`, `licences`, `commits`, `no-real-data`, `test` |
| `fixtures` | Build the synthetic set into `FIXTURES_OUT`, verify boxes and identifiers, check sources and the lock |
| `fixtures-lock` | Rebuild the synthetic set and rewrite `fixtures/manifest.lock.json` |
| `train-classifier` | Train the document-type classifier on the dev split and record its SHA-256 |
| `eval` | Classification accuracy and per-field exact match on the test split (`reports/eval.json`) |
| `cases` | Run the four reference cases and the synthetic test split end to end (`reports/cases-summary.json`) |
| `demo` | Run the four reference cases, one PASS/FAIL line each, outputs under `DEMO_OUT` |
| `build` | Build the release image (needs Docker) |
| `sbom` | SPDX JSON bill of materials (`reports/sbom.spdx.json`) |
| `verify-host` | Build, demo with `--network none`, fresh-clone reproduction (needs Docker) |

## What has been verified at this version

- `make check` passes in the development container.
- The pipeline runs end to end in the development container, on the synthetic set and on a small set of
  issued documents (see [assumptions-and-open-questions.md](assumptions-and-open-questions.md#measured-on-issued-documents)).
- `make build` and `make verify-host` need a Docker host; they are run there, not in the development
  container.
