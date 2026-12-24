<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# AI4Evidence architecture and design

This folder describes how AI4Evidence 0.2.0 is built, why it is built that way, and how to continue it.
It is written for engineers who did not take part in building it: a reader should be able to run the
pipeline, find the code behind any behaviour, change a document type or rule, and add a stage, using
these pages, the code and the [architecture decision records](../adr/README.md).

The pages describe the code as it is in this repository. Where the design is ahead of the code, or the
code differs from an earlier design document, the page says so.

## What AI4Evidence does

AI4Evidence takes **one file** (a PDF, or a JPEG, PNG or TIFF image) holding a Greek or English
public-sector supporting document, such as a tax clearance certificate or a solemn declaration, and
writes **one JSON file**:

- `result.json`, an output document (schema 0.2.0): the document type, the fields of that type's
  template, tables, named entities, personal-data marks, business-rule results and vocabulary
  mappings. Every element carries a confidence, a status and its **provenance** (the stage and
  component that produced it and at least one page region).
- or `problem.json`, an RFC 9457 problem report (schema 0.1.0) when the output is **rejected**
  (an element has no page region) or processing **failed** (for example a corrupt file).

It runs on a CPU-only Linux machine and makes no network call while it processes a document. Nothing
it writes or logs contains the input file's name, and logs never contain document text or values.

## Scope of this version

Version 0.2.0 is the interim build. It covers the agreed core capabilities with one stage arrangement
(sequential) and a command-line interface.

| In this version | Not yet |
|---|---|
| Sequential arrangement of nine stages, checked before a run | The gated and routed arrangements (the schema already allows them) |
| Command-line interface: `ai4evidence run` and `ai4evidence stage` | A REST API and a job queue ([deferred design](assumptions-and-open-questions.md#rest-api-deferred)) |
| Five document types with field templates (one final, four drafts) | The final document-type list |
| Rule-based entity recognition with check digits | A statistical named-entity model |
| Personal-data marking (never redaction) | A human-review interface; review is driven by `below_threshold` only |
| Mapping to SEMIC Core Business for two fields | OOTS evidence types, Core Person and Core Location mappings |
| Release image definition, SBOM, pinned models | A published image |

The open points behind the right-hand column are listed in
[assumptions and open questions](assumptions-and-open-questions.md).

## Reading order

1. This page: context and the capability map.
2. [pipeline.md](pipeline.md): the nine stages, the orchestrator, and what happens on failure.
3. [working-document.md](working-document.md): the shared working document, its layers and the stage contract.
4. [output-schema.md](output-schema.md): the output and problem schemas, field by field.
5. [confidence-and-provenance.md](confidence-and-provenance.md): how confidence, thresholds, status and
   provenance work together.
6. [configuration.md](configuration.md): everything under `config/` and how to change it.
7. [build-and-reproducibility.md](build-and-reproducibility.md): models, network isolation, the image,
   the SBOM, licences and `make` targets.
8. [extending.md](extending.md): adding a document type, template, rule, mapping or stage.
9. [assumptions-and-open-questions.md](assumptions-and-open-questions.md): interim assumptions, deferred
   work and known limitations.

[`../INSTALL.md`](../INSTALL.md) covers installing, running and verifying. The decisions behind the
design are in [`../adr/`](../adr/README.md).

## System context

```mermaid
flowchart LR
    caller["Caller<br/>(case-handling system or operator)"]
    subgraph host["CPU-only Linux host, no network during processing"]
        cli["ai4evidence run"]
        orch["Orchestrator"]
        stages["Nine stage processes"]
        wd[("Working document<br/>(temporary)")]
        cfg[["config/ and schemas/"]]
        models[["Pinned model files<br/>(models.lock)"]]
    end
    out["result.json<br/>or problem.json"]
    reviewer["Human reviewer"]

    caller -- "file, reference date,<br/>client reference" --> cli
    cli --> orch
    orch -- "one subprocess per stage" --> stages
    stages <--> wd
    cfg --> orch
    cfg --> stages
    models --> stages
    orch --> out
    out --> caller
    out -. "below_threshold elements,<br/>failed or inconclusive rules" .-> reviewer
```

The caller hands over a file and, optionally, a reference date (the date rules check against) and a
client reference (an opaque string echoed in the output). The orchestrator copies the file into a
temporary job directory, runs the stages one process at a time over a JSON working document, and writes
the result. The job directory, with the copy of the file and the working document, is deleted when the
run ends. Only `result.json` or `problem.json` remains.

## Capability map

The main contract (article 1.1) names eight capabilities. Each maps to one or more stages:

| # | Capability | Stage(s) | Code | Notes |
|---|---|---|---|---|
| 1 | Document classification, with a confidence | `classification` | `src/ai4evidence/stages/classification.py`, `classify.py` | TF-IDF character n-grams and logistic regression; `unknown` below a cut-off |
| 2 | Text extraction from scanned or poor-quality documents, Greek and English | `intake`, `text` | `stages/intake.py`, `stages/text.py`, `text/` | Embedded text when its quality passes, otherwise Tesseract OCR (`ell+eng`) per page |
| 3 | Key information, table and form extraction into predefined output fields | `text` (tables), `fields` | `text/tables.py`, `stages/fields.py`, `config/templates/` | Field templates per document type; Docling for table structure |
| 4 | Named entity recognition (persons, organisations, places, dates, amounts, document numbers) with a confidence per entity | `entities` | `stages/entities.py`, `normalize.py` | Rule recognisers and check digits; no statistical model yet |
| 5 | Business rule validation (validity, completeness, consistency) | `rules` | `stages/rules.py`, `config/rules.yaml` | Closed set of six check types, rules as configuration |
| 6 | Personal data detection and marking | `personal_data` | `stages/personal_data.py`, `config/personal_data.yaml` | Marks by reference to elements, never copies or redacts |
| 7 | Traceability and provenance to the exact point in the source document | every stage; enforced by `assembly` | `provenance.py`, `stages/assembly.py` | An element without a page region rejects the whole output (rule `PROV-001`) |
| 8 | Mapping to European interoperability standards and vocabularies | `mapping` | `stages/mapping.py`, `config/mapping.yaml`, `config/mapping.sssom.tsv` | SEMIC Core Business; SKOS match types; SSSOM records |

## Code map

| Path | What it holds |
|---|---|
| `src/ai4evidence/cli.py` | Entry point: `ai4evidence run` and `ai4evidence stage` |
| `src/ai4evidence/orchestrator.py` | Layout check, job directory, stage loop, final result or problem |
| `src/ai4evidence/runner.py` | Runs one stage in a subprocess, validates and merges its layer |
| `src/ai4evidence/stagekit.py` | What every stage shares: arguments, input checks, exit codes, logging |
| `src/ai4evidence/workdoc.py` | The only code that reads or writes the working document |
| `src/ai4evidence/stages/` | One module per stage, plus a `stub` stage for tests |
| `src/ai4evidence/text/` | Embedded text, OCR, quality signals, table structure, geometry |
| `src/ai4evidence/textview.py` | Read helpers over the `text` layer (label matching, regions) |
| `src/ai4evidence/provenance.py` | The provenance rule `PROV-001` |
| `src/ai4evidence/problem.py` | RFC 9457 problem reports |
| `src/ai4evidence/thresholds.py` | Threshold lookup per kind of element |
| `src/ai4evidence/logs.py`, `netguard.py` | Value-free logging and the network guard |
| `config/` | Stage graph, stage settings, document types, templates, rules, personal data, mapping, thresholds |
| `schemas/` | Output, problem, rules and layer schemas (generated by `tools/build_schemas.py`) |
| `fixtures/` | Synthetic document generator, the four reference cases, the fixture lock |
| `tools/` | Build, check, training, evaluation and release scripts |
| `tests/` | Unit and integration tests (`make test`) |
