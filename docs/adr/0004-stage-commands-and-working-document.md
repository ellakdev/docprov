<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# ADR-0004: Isolated stage commands over a shared working document

- Status: Accepted
- Date: 2026-12-18
- Deciders: Paris Kasidiaris

## Context
The pipeline has nine stages (Σ0 intake … Σ8 assembly). Components must be replaceable, auditable and
runnable alone; later layouts (gated, routed) reuse the same stages. The storage format may change
(database, DocLang XML).

## Decision
- Each stage is a separate command:
  `ai4evidence stage <s0..s8> --input <workdoc.json> --artifacts <ro dir> --config <yaml> --output <layer.json>`.
  Exit codes: `0` success, `2` contract violation, `3` processing error.
- Stages never call each other. An orchestrator runs them from a layout graph.
- One JSON working document per input file, one layer per stage (`source`, `text`, `layout`,
  `classification`, `entities`, `fields_tables`, `personal_data`, `validation`, `standards_mapping`).
  A stage reads everything, writes only its layer, and refers to earlier elements by ID.
- One JSON Schema (draft 2020-12, `additionalProperties: false`) per layer; the runner validates every
  layer before merging and merges nothing on failure.
- All access goes through one `WorkingDocument` interface.

## Consequences
Any stage can be swapped, stubbed or re-run in isolation. Process start-up costs time per stage; acceptable
at the pilot's volume.

## Alternatives considered
- One in-process pipeline — faster, but components cannot be isolated, sandboxed or replaced independently.
