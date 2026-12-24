<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# ADR-0015: Local-first history, one conventional commit per deliverable

- Status: Accepted
- Date: 2026-12-18
- Deciders: Paris Kasidiaris

## Context
Every change must be reviewed by a person before it reaches a shared remote, and the history must read as
the delivery list.

## Decision
- Work happens in local branches. A person reviews, signs off and pushes.
- Each deliverable is exactly one commit with a one-line Conventional Commits message, no body:
  `build(repo): …`, `test(fixtures): …`, `feat(runner): …`, `feat(schemas): …`, `feat(stages): …`,
  `feat(pipeline): …`, `build(release): …`. Follow-ups are new commits, not amendments.
- DCO: commits are signed off by a person (`git rebase --signoff`) before the first push; CI rejects
  commits without `Signed-off-by`.
- Product tests live in `tests/` and are committed.

## Consequences
`git log --oneline` maps to the parts of the Π2 software.

## Alternatives considered
- Granular commits — harder to review against deliverables.
