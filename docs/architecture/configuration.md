<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# Configuration

Everything that is specific to the document types, the contracting authority's rules or the target
vocabularies is configuration, not code ([ADR-0012](../adr/0012-rules-and-vocabularies-as-config.md)).
This page describes every file under `config/` and how to change it. All files are YAML except the SSSOM
mapping set (TSV), and all carry a `CC-BY-4.0` SPDX header.

## Where configuration comes from

- `ai4evidence run` uses the bundled `config/` directory, or the directory given with `--config`.
- The orchestrator passes each stage its own file, `<config>/stages/<stage>.yaml`. A stage finds the
  shared files (document types, templates, thresholds, …) in the parent of that `stages/` directory.
- `ai4evidence stage <name> --config <file>` runs one stage with the given stage file; shared files are
  taken from the directory above it if it sits in a `stages/` directory, otherwise from the bundled
  `config/`.
- `processing.config_digest` in the output is a SHA-256 over every file in the configuration directory
  (relative path and content hash, in sorted order). Any change to any file changes the digest.

To run with a changed configuration, copy `config/` and pass the copy with `--config`; there is no
merging of partial configuration directories.

## Files

| File | Used by | Purpose |
|---|---|---|
| [`pipeline.yaml`](#pipelineyaml) | orchestrator | Stage arrangement and order |
| [`stages/<stage>.yaml`](#stage-files) | each stage | Settings of one stage |
| [`document_types.yaml`](#document-types) | `classification`, `fields` | Document types and their templates |
| [`templates/<type>.yaml`](#field-templates) | `fields` | Field template of one document type |
| [`thresholds.yaml`](#thresholds) | `classification`, `entities`, `fields`, `assembly` | Confidence thresholds |
| [`personal_data.yaml`](#personal-data) | `personal_data` | Categories and what is marked |
| [`rules.yaml`](#rules) | `rules` | Business rules |
| [`mapping.yaml`](#vocabulary-mapping), `mapping.sssom.tsv` | `mapping` | Vocabulary mapping table and its SSSOM record |
| [`vocabularies.yaml`](#vocabulary-mapping) | `mapping` | Target vocabularies and versions |
| [`forbidden-identifiers.yaml`](#repository-checks) | `make no-real-data` | Hashes of real identifiers that must never be committed |
| [`licence-allowlist.yaml`](#repository-checks) | `make licences` | Documented exceptions to the dependency licence policy |

## pipeline.yaml

```yaml
arrangement: sequential
stages:
  - {id: intake, after: []}
  - {id: text, after: [intake]}
  - {id: classification, after: [text]}
  - {id: entities, after: [classification]}
  - {id: fields, after: [entities]}
  - {id: personal_data, after: [fields]}
  - {id: rules, after: [personal_data]}
  - {id: mapping, after: [personal_data]}
  - {id: assembly, after: [rules, mapping]}
```

Stages run in file order. Before any document is processed, the orchestrator checks that every stage
comes after the stages that write its input layers; a layout that fails the check stops the run with
exit code 6. See [pipeline.md](pipeline.md#the-sequential-layout). Only `sequential` is implemented (`D1` in the output); there is
no `config/layouts/` directory at this version.

## Stage files

| File | Keys |
|---|---|
| `stages/intake.yaml` | `max_bytes` (52428800 = 50 MiB, `FILE-TOO-LARGE`), `max_pages` (100, `FILE-PAGE-LIMIT`) |
| `stages/text.yaml` | `ocr`: `engine` (tesseract), `languages` (`ell+eng`), `dpi` (300), `psm` (3), `oem` (1), `remove_rules` (paint ruling lines white before OCR). `quality`: embedded-text limits under `default` with per-language overrides (`el`: `max_mojibake_share` 0.2). `tables`: `enabled`, `engine` (docling), `mode` (fast) |
| `stages/classification.yaml` | `model.path` and `model.sha256` of the classifier (checked at load), `bottom_margin_pt` (50: footer band ignored), `drop_lines_matching` (regexes for lines removed before features) |
| `stages/entities.yaml` | `tiers` (confidence per kind of evidence), `ocr_weight`, `context_chars`, `context_labels` per scheme, `anchored` (labels whose right-hand value is an entity of a type), `header` (`top_share`, `keywords`), `currency_markers` |
| `stages/fields.yaml` | None besides `stage` |
| `stages/personal_data.yaml` | `personal_data_file`, `mark_threshold` (0.5) |
| `stages/rules.yaml` | `rules_file` (relative to the configuration directory) or an inline `rules:` list |
| `stages/mapping.yaml` | `mapping_file`, `vocabularies_file` |
| `stages/assembly.yaml` | None besides `stage` |

The quality limits of the text stage decide, per page, whether embedded text is used or the page is
OCRed: `min_chars` (20), `min_chars_per_kpt2` (0.02 characters per 1000 square points),
`min_letter_share` (0.35), `max_garbage_share` (0.05), `max_mojibake_share` (0.3). See
[pipeline.md](pipeline.md#2-text--text-and-layout) for how they are applied.

Changing `drop_lines_matching` or `bottom_margin_pt` changes the classifier's input, so retrain it
(`make train-classifier`, which also rewrites `model.sha256`).

## Document types

`document_types.yaml` lists the types the classifier may return, a bilingual label and the template
each one uses:

```yaml
types:
  tax_clearance_certificate:
    label: {el: Αποδεικτικό ενημερότητας (φορολογική), en: Tax clearance certificate}
    template: templates/tax_clearance_certificate.yaml
```

The five types at this version are `tax_clearance_certificate`, `social_security_clearance_certificate`,
`gemi_general_certificate`, `representation_certificate` and `solemn_declaration`. The list is interim
(see [assumptions-and-open-questions.md](assumptions-and-open-questions.md#e1-document-types)). The
classifier only returns codes that are both in its model and in this file; adding a type needs both
(see [extending.md](extending.md#add-a-document-type)).

## Field templates

A template lists the fields to extract from one document type:

```yaml
document_type: tax_clearance_certificate
version: 0.1.0
draft: false
fields:
  - {name: tax_id, value_type: identifier, required: true, entity: {type: IDENTIFIER, scheme: AFM},
     labels: [Α.Φ.Μ., Tax ID (AFM)], fallback: entity}
  - {name: issuing_authority, value_type: string, required: false, entity: {type: ORGANIZATION}, near: header}
```

| Key | Meaning |
|---|---|
| `document_type`, `version` | Type code and template version; the output records `template: <type>@<version>` in the fields component's `model_revisions` |
| `draft` | Informational: `true` marks a template not yet checked against real layouts. The code does not read it |
| `name` | Field name, `[a-z][a-z0-9_.]*`; `[]` marks a repeating group (`representatives[].name`), numbered in the output (`representatives[0].name`) |
| `value_type` | `string`, `number`, `integer`, `boolean`, `date`, `monetary_amount`, `identifier`; decides normalisation (ISO date, compact identifier, collapsed whitespace) |
| `required` | Copied to the working document; checked by completeness rules with input `*required` |
| `labels` | Label texts in Greek and English. The value is the text to the right of the label on the same line. Labels are compared after normalisation over the first six words; labels of six characters or more also match fuzzily (similarity ≥ 0.88) |
| `entity` | `{type, scheme}` (type may be a list). If an entity of that type is on the value's line, it supplies the value and is linked through `entity_refs` |
| `fallback: entity` | If no label is found, take the best entity of the type anywhere in the document (confidence × 0.9) |
| `near: header` | If no label is found, take the best entity of the type found in the page header |
| `kind: paragraph` with `starts` | The value is a paragraph beginning with one of the `starts` texts, up to the next known label |
| `values` | Map of printed text to a normalised code (for example `{Ενεργή: active, Active: active}`) |

A template field that is not found is still written, with `value: null` and `basis: searched`.

## Thresholds

`thresholds.yaml` has one section per kind of element (`document_type`, `entities`, `fields`, `tables`,
`personal_data`) with a `default` and per-type, per-field or per-category overrides. The values and the
lookup order are in [confidence-and-provenance.md](confidence-and-provenance.md#thresholds). A missing
section falls back to the code default and logs `THRESHOLD-DEFAULT`.

Per-field overrides are keyed `<document_type>.<field>` or `<field>`:

```yaml
fields:
  default: 0.6
  per_field:
    tax_clearance_certificate.valid_until: 0.8
```

## Personal data

`personal_data.yaml` defines the categories and three sources of marks, applied in this order; an element
already marked is not marked again:

| Key | Content |
|---|---|
| `categories` | Category codes, each with `special` (special category under GDPR Art. 9; only `health` at this version). The codes must match the output schema enum |
| `person_fields` | Regexes on field names that are in a person context (declarant, representative): the field and its linked entities are marked. This is how a tax ID is recognised as a natural person's |
| `entities` | Entity types (and schemes) that always belong to a person: `PERSON`, `AMKA`, `ADT`, `IBAN` |
| `free_text` | Presidio pattern recognisers (`name`, `category`, `score`, `regex`) for text not covered by an entity or a marked field: e-mail, Greek mobile, Greek landline after a phone label, Greek street address |

## Rules

`rules.yaml` is validated against `schemas/rules.schema.json` before the working document is read; an
invalid file stops the stage with contract code `RULES-INVALID` (a missing file: `RULES-MISSING`).

```yaml
rules:
  - rule_id: R-CERT-VALID-ON-REFDATE
    version: 1.0.0
    kind: validity
    applies_to: [tax_clearance_certificate, social_security_clearance_certificate]
    inputs: [valid_until]
    check: {type: date_within, min_days: 0}
    severity: error
    message: {el: …, en: The certificate is not valid on the reference date.}
```

| Key | Meaning |
|---|---|
| `rule_id` | `R-…`, upper case; copied to the output |
| `version` | Copied to `rule_version` |
| `kind` | `validity`, `completeness` or `consistency`; decides how missing inputs are treated (see [output-schema.md](output-schema.md#validation-results)) |
| `applies_to` | Document type codes; other types get `not_applicable` |
| `inputs` | Field names; `*required` expands to every required field of the template |
| `check` | One of a closed set (below) |
| `severity` | `info`, `warning` or `error` |
| `message` | Bilingual; shown only when the rule fails. Must not contain values |

| Check | Parameters | Passes when |
|---|---|---|
| `required` | — | Every input has a value |
| `pattern` | `regex` | Every input matches the regex in full |
| `check_digit` | `scheme`: `AFM`, `AMKA` or `IBAN` | Every input has a valid check digit (python-stdnum) |
| `date_order` | `strict` (optional) | The input dates are in order (`<`, or `<=` when not strict) |
| `date_within` | `min_days`, `max_days` (optional) | input date − reference date, in days, is within the bounds |
| `equals` | `value` (optional) | Every input equals `value`, or all inputs are equal |

The three rules at this version are `R-AFM-CHECKDIGIT`, `R-CERT-VALID-ON-REFDATE` and
`R-REQUIRED-FIELDS`. A new kind of check is a code change (see [extending.md](extending.md#add-a-rule)).

## Vocabulary mapping

Three files work together:

- `vocabularies.yaml`: the target vocabularies, with title, version, namespace, source and licence. Only
  SEMIC Core Business Vocabulary has a verified version (2.2.0). Core Person and Core Location are
  `unverified` and OOTS evidence types are `not fixed`, so nothing is mapped to them yet.
- `mapping.yaml`: the mapping table, with three sections, `document_types`, `fields` (by field name,
  with `[n]` folded to `[]`) and `entities` (by entity type), each with a `default` entry. Every entry
  has a `status`; `mapped` entries list `mappings` with `vocabulary` (a key of `vocabularies.yaml`),
  `term_uri`, a SKOS `match_type` and a `mapping_ref`; every other status has a `reason`.
- `mapping.sssom.tsv`: the SSSOM record of each mapping (`mapping_id` = `mapping_ref`, subject, SKOS
  predicate, object, justification, author, date, comment). It is the place to record who made a
  mapping and why.

At this version `tax_id` is mapped to `legal:legalIdentifier` (closeMatch, `ai4e-map-0001`) and
`legal_name` to `legal:legalName` (exactMatch, `ai4e-map-0002`). `issue_date` and `valid_until` are
`no_match`; `DATE` and `MONETARY_AMOUNT` entities are `not_applicable`; everything else, including the
document type, is `pending`.

A `mapped` entry that names an unknown vocabulary, or has no mappings, or a non-mapped entry without a
reason, stops the stage with contract code `MAPPING-INVALID`. A unit test also checks that every
`mapping_ref` has a row in the SSSOM file.

## Repository checks

Two files configure checks on the repository itself, not the pipeline:

- `forbidden-identifiers.yaml`: SHA-256 hashes of real identifiers (names, tax IDs, ID numbers, phone
  numbers, e-mail addresses) that must never appear in the repository. Only hashes are stored. `make
  no-real-data` (part of `make check`) fails if any file contains one. The list is empty in the public
  repository; a deployment adds its own.
- `licence-allowlist.yaml`: documented exceptions to the dependency licence policy, one reason per
  package. `make licences` fails on any dependency whose licence is neither allowed by policy nor listed
  here ([ADR-0006](../adr/0006-licensing-and-dependency-policy.md)).

## After changing configuration

Run `make check`: it runs the unit tests, which cover the bundled layout, the rules checks, the mapping
statuses and reasons, and the match between `mapping_ref` values and SSSOM rows. Then run `make cases`
(needs the synthetic set, see [extending.md](extending.md#tests-that-must-pass)): it runs the four
reference cases and compares each with its expectations in `fixtures/reference/expected/`
(exit code, document type, statuses, fields with a value, rule results). If a change alters an
expectation on purpose, update the expectation file in the same change. See [extending.md](extending.md).
