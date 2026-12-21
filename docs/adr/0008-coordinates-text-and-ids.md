<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# ADR-0008: Coordinates, text normalisation and identifiers

- Status: Accepted
- Date: 2026-12-18
- Deciders: Paris Kasidiaris

## Context
Provenance must be comparable across stages and components (embedded text, OCR, tables).

## Decision
- Boxes: PDF points, origin top-left of the page, `[x0, y0, x1, y1]`, pages numbered from 1.
- Text: Unicode NFC everywhere. Character offsets count code points in the normalised page text.
- Normalised values: dates ISO 8601; amounts decimal + ISO 4217; identifiers without separators.
- IDs: `document_id` and `job_id` are UUIDs; element IDs are short stable strings unique within a run.
- No file names stored anywhere; the received file is kept as `<artifacts>/input`.

## Consequences
One conversion point (Σ1) from pixels to points; every later stage works in one system.

## Alternatives considered
- Pixel coordinates — depend on render DPI; break across components.
