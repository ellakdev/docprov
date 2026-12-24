<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# ADR-0007: PDF and OCR stack

- Status: Accepted
- Date: 2026-12-18
- Deciders: Paris Kasidiaris

## Context
Inputs are Greek and English supporting documents: digital PDFs, scans, photos, often mixed in one file.
Every extracted value must point to page coordinates. No external OCR or AI APIs are allowed.

## Decision
- Intake: detect format from bytes; wrap JPEG/PNG/TIFF into a one-page PDF (Pillow, img2pdf); open PDFs
  with pypdfium2.
- Text: per page, use the embedded text layer if its quality signals pass, otherwise OCR that page.
- OCR: Tesseract 5, `ell+eng`, `tessdata_best` models pinned by commit and SHA-256; render at 300 DPI;
  convert pixel boxes to PDF points once, in Σ1.
- Tables and layout: Docling (MIT; weights CDLA-Permissive-2.0 / Apache-2.0), cells linked to words.
- Greek text quality: glossAPI score, plus character-share signals.
- Not used: PyMuPDF (AGPL), vision-language OCR models (no word positions).

## Consequences
CPU OCR is slow on scans (seconds per page). If Docling cannot be installed or loaded, fall back to
pypdfium2 words plus Tesseract and defer tables, with an ADR.

## Alternatives considered
- PyMuPDF — AGPL.
- VLM OCR (e.g. GraniteDocling) — no reliable word boxes, heavy on CPU.
