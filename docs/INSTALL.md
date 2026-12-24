<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# Installing, running and verifying AI4Evidence

## Requirements

- Linux on x86_64, CPU only. About 4 GB of RAM and 10 GB of disk for the image and models.
- Docker 24 or later with BuildKit, to build and run the release image.
- For development without Docker: Python 3.15, [uv](https://docs.astral.sh/uv/), Tesseract 5 with the
  `ell` and `eng` languages, poppler-utils and qpdf.
- Network access at build time only (Python packages and the model files pinned in `models.lock`).
  The pipeline makes no network call when it processes a document.

## Build

```sh
make build                      # docker build --target release -t ai4evidence:local .
```

The release image is built in stages from a base image pinned by digest. Python dependencies come from
`uv.lock` (`uv sync --frozen --no-dev`); Tesseract `tessdata_best` and the Docling model files are
downloaded at build time and checked against the SHA-256 values in `models.lock`. The image runs as a
non-root user and records its own digest in every output (`AI4E_IMAGE_DIGEST`).

## Run

```sh
docker run --rm --network none -v "$PWD/in:/in:ro" -v "$PWD/out:/out" ai4evidence:local \
  run /in/certificate.pdf --reference-date 2026-12-17 --out /out
```

`run` writes `result.json` (exit code 0), or `problem.json` for a rejected (4) or failed (5) document.
Exit code 6 means the configuration is invalid. Options: `--client-reference <text>`,
`--reference-date YYYY-MM-DD`, `--config <dir>` (a copy of `config/`).

The configuration directory holds the stage graph (`pipeline.yaml`: intake, text, classification,
entities, fields, personal_data, rules, mapping, assembly), one settings file per stage
(`stages/<stage>.yaml`), the field templates (`templates/`), the rules, the vocabulary mapping and the
thresholds. `run` checks the stage graph before it touches a document.

Without Docker, from a clone:

```sh
make sync                       # locked environment
make models                     # model files from models.lock, verified
python -m ai4evidence run fixtures/reference/case-a.pdf --reference-date 2026-12-17 --out /tmp/out
```

A single stage runs over a working document with
`ai4evidence stage <stage> --input <working document> --artifacts <dir> --output <layer.json>`.

## Verify

```sh
make check                      # lint, types, licences, commit messages, unit tests
make demo DEMO_OUT=/tmp/demo    # the four reference cases; prints "case a: PASS" ... and fails on any FAIL
make sbom                       # reports/sbom.spdx.json (SPDX 2.3, packages with version, licence, origin)
make fixtures                   # build the synthetic set into fixtures/generated and check it against the lock
make eval                       # classification accuracy and field exact match on it (reports/eval.json)
make verify-host                # needs Docker: build, demo with --network none, fresh clone reproduces
```

`make verify-host` writes `reports/host-verify.json` with `image_built`, `demo_network_none` and
`fresh_clone_reproduces`. Two runs of the same input give the same output apart from timestamps and
job and document IDs.

The reference cases (`fixtures/reference/`) are synthetic: a scanned tax clearance certificate that is
accepted (A), the same with a smudged expiry date that stays below threshold (B), the same processed
with a component that drops word positions and is rejected (C), and a truncated PDF that fails (D).
