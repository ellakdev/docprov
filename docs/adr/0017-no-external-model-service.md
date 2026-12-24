<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# ADR-0017: No external model service (Π1 E15)

- Status: Proposed
- Date: 2026-12-22
- Deciders: Paris Kasidiaris

## Context
Π1 (E15) considers an external model service as an alternative, disabled by default and limited to
sources without personal data. Supporting documents contain personal data, and
[ADR-0014](0014-no-network-pinned-models.md) already keeps every run offline with pinned local models.

## Decision
Proposed: no stage calls an external model service. All models run locally, pinned in `models.lock`, and
the release image runs with `--network none`. Enabling an external service would need its own record, a
documented legal basis and transfer logging, as Π1 describes.

## Consequences
- Pros: no document or value leaves the machine; results are reproducible; no dependency on a third
  party's availability, pricing or model changes.
- Cons: only models that run on CPU within the image are available, which limits quality on hard
  layouts compared with large hosted models.
- Revisit if a capability cannot reach its target with local models and a legal basis exists.

## Alternatives considered
- External service for documents without personal data only: needs reliable classification of every
  source before sending, and a second local check; more risk than benefit at this stage.
- External service behind a configuration switch, off by default: keeps the option open but adds code
  paths that must be secured and tested.
