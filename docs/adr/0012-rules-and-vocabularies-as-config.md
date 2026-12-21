<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# ADR-0012: Business rules and vocabulary mapping as versioned configuration

- Status: Accepted
- Date: 2026-12-18
- Deciders: Paris Kasidiaris

## Context
Document types, rules and EU vocabulary mappings will change (final type list, OOTS version, DPO
categories) without code changes.

## Decision
- Document types: `config/document_types.yaml` plus `unknown`; one field template per type in `config/templates/`.
- Rules: `config/rules.yaml`, validated against its JSON Schema before any run; closed set of checks
  (required, pattern, check_digit, date_order, date_within, equals); unknown check types refused. Results:
  pass, fail, inconclusive, not_applicable, error. Reference date comes with the submission, default run date.
  Starting rules: R-AFM-CHECKDIGIT, R-CERT-VALID-ON-REFDATE, R-REQUIRED-FIELDS.
- Mapping: `config/mapping.yaml` to SEMIC Core vocabularies (versions recorded), SKOS match types, statuses
  mapped / no_match / not_applicable / pending with a reason; provenance of mappings in SSSOM TSV.
  Document type stays `pending` until the OOTS version is fixed.
- The SHA-256 of the full config is recorded in every output.

## Consequences
New rules and mappings are reviewable diffs of YAML. Rule logic beyond the closed set needs an ADR.

## Alternatives considered
- Rules in code — every policy change becomes a release.
