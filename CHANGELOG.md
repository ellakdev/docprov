<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# Changelog

All notable changes are recorded here. The format follows Keep a Changelog; versions follow SemVer.

## [Unreleased]

### Changed
- The output and the problem report match the reference schemas of Π1 (Annex A): stage codes `S0` to `S8`,
  arrangement `D1`, `document.pages[]` with `number`, `text_source`, `language` and `quality`,
  `config_digest` as text, `model_revisions` as a list, rule messages as text, rule severity `info`. In the
  problem report `document_digest` is now `digest`, the title is Greek, `component` includes the version, and
  `schema_version`, `title_el`, `component_version` and `element_id` are gone. Fields added to the reference
  schema are optional and listed in ADR-0020.

### Removed
- `document_type.pages`, `processing.warnings`, `fields[].required` and `currency` from the output. A missing
  threshold section is now logged as `THRESHOLD-DEFAULT`.

## [0.2.0] - 2026-12-18

First working release of the document pipeline.

### Added
- `ai4evidence run <file>` turns one PDF, JPEG, PNG or TIFF into `result.json` (output schema 0.2.0), or
  into `problem.json` (problem report schema 0.1.0, RFC 9457) when the document is rejected or processing
  fails. Exit codes: 0 complete, 4 rejected, 5 failed, 6 invalid configuration. Options:
  `--reference-date`, `--client-reference` and `--config`.
- Nine stages, run in the order set in `config/pipeline.yaml`: intake, text, classification, entities,
  fields, personal_data, rules, mapping and assembly. `ai4evidence stage <name>` runs one of them over a
  working document.
- Five document types, in Greek and English: tax clearance certificate, social security clearance
  certificate, GEMI general certificate, certificate of representation and solemn declaration. Each has a
  field template in `config/templates/`.
- Text from the embedded text layer or, for scanned pages, Tesseract OCR; tables from Docling. Every word,
  entity and field carries the page regions it came from, and an output that loses them is rejected.
- Entity recognition with check digits for tax IDs, AMKA and IBAN, and normalised dates and amounts.
- Personal-data marks that point to elements and never copy values (`config/personal_data.yaml`).
- Business rules checked against a reference date (`config/rules.yaml`, validated against
  `schemas/rules.schema.json`).
- Vocabulary mapping of document types, fields and entities (`config/mapping.yaml`, with an SSSOM copy in
  `config/mapping.sssom.tsv`).
- Per-type confidence thresholds (`config/thresholds.yaml`); a value below its threshold is marked, never
  dropped.
- Four reference cases in `fixtures/reference/` (accepted, below threshold, rejected, failed) and
  `make demo`.
- Release image built from pinned base images, running as a non-root user and with no network access
  while processing (`make build`); SPDX bill of materials (`make sbom`); `make verify-host`.
- Synthetic test documents: a generator for all five types, including issued-document layouts, with a
  manifest lock (`make fixtures`); `make eval` for classification accuracy and field exact match.
