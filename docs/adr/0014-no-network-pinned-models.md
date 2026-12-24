<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# ADR-0014: No network at run time; models pinned and fetched at build time

- Status: Accepted
- Date: 2026-12-18
- Deciders: Paris Kasidiaris

## Context
Documents must never leave the machine, and results must be reproducible.

## Decision
- Stages run with network disabled: `--network none` in the release container; in development, OS
  isolation (`unshare -rn`) where available, otherwise an in-process guard that makes socket connects fail.
- Model weights (Tesseract, Docling, NER, classifier) are downloaded only at build time, pinned by revision
  and SHA-256 in `models.lock` (with code licence and weights licence), and shipped in the artifacts
  directory, read-only.
- Outputs record pipeline version, component versions, image digest and model revisions.
- The same input and config give byte-identical output apart from timestamps and job IDs.

## Consequences
Model updates are explicit, reviewable changes. Builds need network; runs never do.

## Alternatives considered
- Lazy model downloads — non-reproducible and leak usage to third parties.
