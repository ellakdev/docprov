<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# ADR-0006: Licences and dependency policy

- Status: Accepted
- Date: 2026-12-18
- Deciders: Paris Kasidiaris

## Context
Open-source software for a Greek public body, to be handed over and reused by the public sector.

## Decision
- Code EUPL-1.2. Data, templates and documentation CC-BY-4.0. REUSE-compliant; SPDX header on every
  file, `REUSE.toml` for files that cannot carry one.
- Allowed: permissive licences, weak copyleft used unmodified (python-stdnum LGPL-2.1+).
- Not allowed: AGPL (PyMuPDF, Ghostscript), non-commercial (any NC) code or model weights, proprietary
  models, unknown licences. Model weights are checked separately from the code that loads them.
- A licence check over the installed environment and an SPDX SBOM are part of CI and of each release.
- Commits carry a DCO `Signed-off-by` by a person before they reach the shared remote.

## Consequences
Some convenient tools are excluded (PyMuPDF, Greek spaCy models, Presidio's default Greek models).
Exceptions need an ADR and an allow-list entry.

## Alternatives considered
- Apache-2.0 for code — EUPL is the expected licence for EU public-sector software.
