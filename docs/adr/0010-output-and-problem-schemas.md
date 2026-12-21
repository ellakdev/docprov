<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# ADR-0010: Output schema 0.2.0 and problem schema 0.1.0, written by us until the client's arrive

- Status: Accepted
- Date: 2026-12-18
- Deciders: Paris Kasidiaris

## Context
ΕΕΛΛΑΚ drafted output schema `0.2.0-draft`; we have not received the JSON. Π2 cannot wait.

## Decision
- Write `schemas/ai4evidence-output.schema.0.2.0.json` and `schemas/ai4evidence-problem.schema.0.1.0.json`
  (draft 2020-12) from Π1 and the agreed rules, with examples.
- Problem reports follow RFC 9457: `rejected` (violations, HTTP 422) or `failed` (reason code:
  FILE-CORRUPT, FILE-ENCRYPTED, FILE-UNSUPPORTED-TYPE, FILE-TOO-LARGE, FILE-PAGE-LIMIT, STAGE-ERROR).
  Messages in Greek and English, never containing document text.
- `additionalProperties: false` everywhere; no file name property anywhere.
- When the client's schemas arrive, diff, align, and record differences in a superseding ADR.

## Consequences
Possible rework when the client's draft differs; kept small by sharing field names with the layers.

## Alternatives considered
- Wait for the client — blocks Π2.
