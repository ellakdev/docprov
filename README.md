<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# AI4Evidence

AI4Evidence turns one PDF of a Greek or English public-sector supporting document (a certificate, a
solemn declaration) into one JSON file of labelled, traceable data. Every value points back to the page
region it came from. It runs on a plain CPU machine, with no network access during processing.

## Pipeline

Nine stages run over a shared JSON working document, in the order set in `config/pipeline.yaml`. Each
stage is a separate command that reads the layers it needs and adds its own; settings per stage are in
`config/stages/<stage>.yaml`.

| Stage | Adds layer | What it does |
|---|---|---|
| `intake` | `source` | Detects the format from the bytes, wraps images into a PDF, records digest and pages |
| `text` | `text`, `layout` | Words with boxes from the embedded text or OCR, per page; tables |
| `classification` | `classification` | Document type, with confidence and runner-up types |
| `entities` | `entities` | Dates, amounts, names, tax IDs and other identifiers (with check digits) |
| `fields` | `fields_tables` | Fills the field template of the document type; copies tables |
| `personal_data` | `personal_data` | Marks elements that hold personal data; never copies values |
| `rules` | `validation` | Checks business rules against a reference date |
| `mapping` | `standards_mapping` | Maps the document type, fields and entities to vocabulary terms |
| `assembly` | — | Applies thresholds and writes the output, or a problem report |

`rules` and `mapping` both run after `personal_data`; `assembly` waits for both.

## Quick start

```sh
make sync                     # install the locked environment (Python 3.15, uv)
make models                   # model files pinned in models.lock, verified by SHA-256
ai4evidence --help
make check                    # lint, type check, licence checks, commit checks, tests
```

Installation, the release image and verification are described in `docs/INSTALL.md`; contribution rules
are in `CONTRIBUTING.md`.

## Documentation

- [Architecture and design](docs/architecture/README.md): the stages, the working document, the output
  schema with its confidence and provenance fields, configuration, build and reproducibility, how to
  extend the pipeline, and open questions.
- [Architecture decision records](docs/adr/README.md).
- [Installing, running and verifying](docs/INSTALL.md).

## Usage

```sh
ai4evidence run fixtures/reference/case-a.pdf --reference-date 2026-12-17 --out /tmp/out
```

`run` writes `/tmp/out/result.json` and exits 0. A rejected document gives `problem.json` and exit
code 4, a failed one exit code 5. Progress is logged to standard error as JSON lines, without document
text or values.

For the synthetic tax clearance certificate of reference case A, `result.json` contains (abridged to a
few keys):

```json
{
  "schema_version": "0.2.0",
  "processing": { "arrangement": "sequential", "status": "complete", "reference_date": "2026-12-17" },
  "document_type": { "code": "tax_clearance_certificate", "confidence": 0.9845, "status": "accepted" },
  "fields": [
    {
      "element_id": "f-tax-id",
      "name": "tax_id",
      "value": "998877666",
      "confidence": 0.9604,
      "status": "accepted",
      "provenance": {
        "stage": "fields",
        "regions": [{ "page": 1, "bbox": [232.32, 202.08, 288.48, 210.0], "text_span": { "start": 185, "end": 194 } }]
      }
    }
  ],
  "validation": [
    { "rule_id": "R-AFM-CHECKDIGIT", "result": "pass" },
    { "rule_id": "R-CERT-VALID-ON-REFDATE", "result": "pass" },
    { "rule_id": "R-REQUIRED-FIELDS", "result": "pass" }
  ]
}
```

One stage can also be run on its own over a working document:
`ai4evidence stage entities --input wd.json --artifacts <dir> --output entities.json`.

## Licence

Code is licensed under the [EUPL-1.2](LICENSE). Data, templates and documentation are licensed under
CC-BY-4.0. Every file carries an SPDX header; see `REUSE.toml` and `LICENSES/`.
