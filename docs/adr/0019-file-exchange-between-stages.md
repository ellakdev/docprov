<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# ADR-0019: Stages exchange files in a per-job folder on one host, deleted at the end of the run (Π1 E17)

- Status: Proposed
- Date: 2026-12-22
- Deciders: Paris Kasidiaris

## Context
Π1 (E17) leaves open how stages exchange data, with an interim assumption: stages run in the same
environment without network and exchange files in a folder per job, encryption at rest follows the
infrastructure's policy, and deletion is per `document_id`. Π2 implements that: `ai4evidence run` creates
a temporary job folder with a copy of the input (passed to the stages as their artifacts folder) and the
working document; each stage runs as a separate process and writes its layer to its own temporary file.

## Decision
Proposed, as an interim assumption: keep the per-job folder on one host, with no network
([ADR-0014](0014-no-network-pinned-models.md)). The folder, the copy of the input and the working
document are deleted when the run ends; only `result.json` or `problem.json` is kept. Encryption at rest
is left to the host (encrypted volume), to be aligned with the infrastructure's security policy, and
retention beyond the run follows Π1 E9 once its period is set.

## Consequences
- Pros: nothing crosses a network; no source document or working document outlives the run; simple to
  audit.
- Cons: all stages must run on the same host; no application-level encryption, so protection at rest
  depends on the host; a failed run cannot be inspected afterwards.
- Revisit with the queue and orchestration of [ADR-0016](0016-interface-queue-and-orchestration.md) and
  the infrastructure's security policy.

## Alternatives considered
- Passing the whole document between services over the network: needed only across hosts; adds
  transport encryption and exposure.
- Passing a link to a shared store (object storage or database): scales across hosts, but documents then
  live outside the job and need explicit purging.
- Application-level encryption of the job folder: protects against other processes on the host, at the
  cost of key management; to be decided with the infrastructure's policy.
