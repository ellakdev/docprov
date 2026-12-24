<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# ADR-0020: Output and problem schemas follow the reference schemas of Π1, with declared optional fields

- Status: Proposed
- Date: 2026-12-22
- Deciders: Paris Kasidiaris
- Supersedes: [ADR-0010](0010-output-and-problem-schemas.md), once accepted

## Context
ADR-0010 wrote the output schema `0.2.0` and the problem schema `0.1.0` before the reference schemas of Π1
(Annex A) had been received, and planned to align them on arrival. ΕΕΛΛΑΚ has now provided them
(`0.2.0-draft` for the output, `0.1.0-draft` for the problem report) with examples. Π1 makes their structure
binding: names and types they define do not change; useful extra fields may stay if optional and declared.

## Decision
Both schemas use the names and types of the reference schemas.

- Stages are `S0` to `S8` and the arrangement is `D1`, `D2` or `D3`. The code, the configuration and the
  working document keep their descriptive names; the assembly stage and the problem report convert them.
- `document.pages[]` has `number`, `text_source`, `language` and `quality`; `config_digest` is text;
  `model_revisions` is a list of `{model, revision}`; a rule's `message` is text (Greek) and its `severity`
  can be `info`.
- The problem report has exactly the reference properties: `document_digest` becomes `digest`, the version of
  a component is part of `component`, and `schema_version`, `title_el`, `component_version`, `element_id` and
  `occurred_at` are removed. `title` and `detail` are in Greek, as in the reference examples.
- `schema_version` stays `0.2.0`, the final version of the draft.

The output keeps these optional fields, which the reference schema does not have:

| Field | Why it stays |
|---|---|
| `provenance.basis` | Tells a value that was read from one that was derived or searched for and not found |
| `document.input_media_type` | An image is wrapped as PDF at intake; this is the type received |
| `processing.job_id` | Links the output to the job in the logs |
| `processing.reference_date` | The date the date rules were evaluated against |

Four earlier additions are dropped from the output: `document_type.pages`, `processing.warnings`,
`fields[].required` and `currency` (fields and entities). `required`, `currency` and the pages stay in the
working document; a missing threshold section is reported in the log (`THRESHOLD-DEFAULT`).

`document.pages[].width` and `height` exist in the reference schema, where they are required. Here they are
optional, and the pipeline always writes them.

## Consequences
- The reference examples validate against our schemas once `schema_version` is changed. Our outputs differ
  from the reference schema only by the version and the fields above. `tests/test_output_schemas.py` checks
  both, against the copy in `tests/fixtures/reference-schemas/`.
- Consumers of the earlier `0.2.0` output must adapt.
- `stage_runs[].duration_ms` and the `confidence` and `status` of table cells, which were never filled, are
  removed.
- The output no longer says which currency an amount is in (always euro at this version), nor which fields the
  template requires; the completeness rule still reports missing required fields.
- Some values are narrower than the reference allows (enums, patterns, required spans of cells); the
  main ones are listed in [output-schema.md](../architecture/output-schema.md#020-draft--020).

## Alternatives considered
- Keeping our names and declaring the differences: consumers would need a translation, and Π1 makes the
  structure binding.
- Renaming the stages in the code too: a large change with no benefit to consumers.
- Dropping every added field: loses the reference date and the basis, which a reviewer needs to interpret a
  rule result or an empty field.
