<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# ADR-0009: Mandatory provenance, confidence and thresholds

- Status: Accepted
- Date: 2026-12-18
- Deciders: Paris Kasidiaris

## Context
The client must be able to check every value against the page. Models are imperfect; silently dropping
uncertain values hides errors.

## Decision
- Every element (document type, field, table, cell, entity, personal-data mark) carries `provenance`:
  stage, component and ≥ 1 region {page, bbox, optional text span}, optional `derived_from`.
- Any element without provenance or with empty regions rejects the whole output: outcome `rejected`,
  HTTP 422, rule `PROV-001`, listing every violation. No partial output is returned.
- Confidence is 0–1 and comparable only within one element kind. Thresholds live in
  `config/thresholds.yaml` (per document type, entity type and scheme, field and document type, tables,
  personal-data category); a missing threshold uses a default and is noted in the output.
- Status is `accepted` or `below_threshold`. Elements are never dropped for low confidence. Below-threshold
  inputs propagate to derived elements and make dependent rules `inconclusive`.
- Placeholder thresholds (e.g. 0.80) until evaluation sets them.

## Consequences
Every component must produce boxes; components that cannot are excluded (ADR-0007). Human review can be
driven by `below_threshold`.

## Alternatives considered
- Best-effort provenance — unverifiable output for a public-sector evidence process.
