<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# ADR-0005: Sequential layout (D1) first

- Status: Accepted
- Date: 2026-12-18
- Deciders: Paris Kasidiaris

## Context
Π1 describes three arrangements: sequential (D1), gated (D2) and routed (D3). Π2 must deliver a working,
reproducible pipeline.

## Decision
Build and deliver D1: s0 → s1 → s2 → s3 → s4 → s5 → (s6, s7) → s8, as a config graph
(`config/layouts/D1.yaml`). The orchestrator checks before any processing that every stage finds its input
layers on every path, and refuses to start otherwise. Output records `arrangement: D1`.

## Consequences
D2 and D3 are later config graphs over the same stages, not new code paths.

## Alternatives considered
- All three now — triples the test surface before one path works.
