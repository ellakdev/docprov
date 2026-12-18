<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# Changelog

All notable changes are recorded here. The format follows Keep a Changelog; versions follow SemVer.

## [Unreleased]

### Added
- Assembly stage (thresholds, status propagation, provenance check), `ai4evidence run` orchestrator with
  the `config/pipeline.yaml` stage graph, problem reports for rejected and failed documents, and four
  reference cases in `fixtures/reference/` (`make cases`).
- Personal-data, rules and mapping stages: personal-data marks (`config/personal_data.yaml`), business
  rules validated against `schemas/rules.schema.json` (`config/rules.yaml`), and vocabulary mapping
  (`config/mapping.yaml`, `config/mapping.sssom.tsv`, `config/vocabularies.yaml`).
- Classification, entities and fields stages: document-type classifier (TF-IDF + logistic regression,
  `make train-classifier`), rule-based entity recognisers with check digits, YAML field templates per
  document type (`config/templates/`), thresholds (`config/thresholds.yaml`) and `make eval`.
- Intake and text stages: format detection from the bytes, images wrapped into a PDF, words with boxes
  from the embedded text or Tesseract OCR per page, and tables from Docling (`make models`).
- Output schema 0.2.0 (`schemas/ai4evidence-output.schema.0.2.0.json`) and problem report schema 0.1.0
  (`schemas/ai4evidence-problem.schema.0.1.0.json`, RFC 9457), with examples in `schemas/examples/`.
- Working document, nine layer schemas (`schemas/layers/`) and the stage runner.
- Synthetic document generator (`fixtures/generator/`) for five document types, including issued-document
  layouts, source registry (`data/sources.yaml`) and fixture lock.
- Repository base: licences (EUPL-1.2, CC-BY-4.0, CC0-1.0), REUSE metadata, `ai4evidence` command-line
  skeleton, local checks (`make check`), dependency licence check and commit message check.
