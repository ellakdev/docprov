<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# ADR-0016: Separate the intake interface, the job queue and stage orchestration (Π1 E14)

- Status: Proposed
- Date: 2026-12-22
- Deciders: Paris Kasidiaris

## Context
Π1 (E14) leaves open whether intake, queueing and orchestration form one layer, and proposes keeping
them apart. Π2 ships only a command line: `ai4evidence run` processes one file end to end and
`ai4evidence stage` runs one stage ([ADR-0004](0004-stage-commands-and-working-document.md)). The job
states (`queued`, `running`, `complete`, `rejected`, `failed`) already exist in the orchestrator.

## Decision
Proposed, as an interim assumption for Π3: three separate parts. A thin interface accepts a document and
returns its result or problem report; a job queue holds accepted documents; the orchestrator takes one
job at a time and runs the stage graph exactly as `ai4evidence run` does today. The command line stays
the reference way to run the pipeline, and the interface calls the same orchestrator.

## Consequences
- Pros: the exposed surface is only the thin interface; intake and processing scale independently; the
  pipeline can be placed under another framework or queue without changing any stage.
- Cons: more moving parts to deploy and monitor than a single process; job state must be persisted
  outside the orchestrator.
- Revisit when the interface (Π1 E4) and the hosting infrastructure are fixed.

## Alternatives considered
- One service that accepts, queues and processes: simplest to deploy, but couples exposure and scaling
  to the heaviest stage.
- Command line only: enough for Π2 and for batch use, not for integration with other systems.
