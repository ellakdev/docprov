<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# ADR-0011: Mark personal data, never redact; no values in logs

- Status: Accepted
- Date: 2026-12-18
- Deciders: Paris Kasidiaris

## Context
Supporting documents contain personal data (declarants, representatives). Downstream systems decide what to
do with it; the pipeline must make it visible without spreading it.

## Decision
- Σ5 marks personal data: category, GDPR Art. 9 flag, target element IDs, provenance. Never a copy of the value.
- Interim categories (until GRNET's DPO confirms): name, national_identifier, tax_identifier,
  social_security_number, contact, address, financial_account, date_of_birth, health.
- Every PERSON entity and every person-scheme identifier (natural person's AFM, AMKA, ADT, IBAN) is marked.
  A company's AFM is not personal data. Low-confidence marks stay marks. Σ5 is never skipped.
- Own recognisers in a Presidio-style framework (MIT); no default Greek models (non-commercial).
- Logs carry IDs, timings and error codes only, never document text or values, in every stage.

## Consequences
Redaction and pseudonymisation remain the consumer's job (out of scope).

## Alternatives considered
- Redact in the pipeline — destroys evidence the case handler needs.
