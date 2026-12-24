<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# ADR-0001: Record architecture decisions

- Status: Accepted
- Date: 2026-12-18
- Deciders: Paris Kasidiaris

## Context
AI4Evidence is built for a public body and will move to the client's repository. Reviewers (LOGIC, ΕΕΛΛΑΚ, GRNET) need the reasons behind choices, not only the code.

## Decision
One ADR per decision, in `docs/adr/`, numbered sequentially, using `0000-template.md`. New decisions start
as `Proposed`; a person marks them `Accepted` or supersedes them. An ADR lands in the same
commit as the change that needs it. ADRs are never edited after acceptance; they are superseded.

## Consequences
The history of choices travels with the code to the client's repository.

## Alternatives considered
- Decisions in the wiki or the deliverable reports — lost when the repository moves.
