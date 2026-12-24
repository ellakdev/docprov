<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# ADR-0018: Working document as one JSON file with a layer per stage, behind one interface (Π1 E16)

- Status: Proposed
- Date: 2026-12-22
- Deciders: Paris Kasidiaris

## Context
Π1 (E16, §3.4) leaves the physical form of the working document open and asks for the options to be
compared on provenance, ease of human review, extensibility and data protection. Π2 starts from Π1's
interim assumption: one JSON file per document with one layer per stage
([ADR-0004](0004-stage-commands-and-working-document.md)), accessed only through `WorkingDocument`.

## Decision
Proposed, as an interim assumption: keep one JSON file per document, one layer per stage, every layer
validated against its own schema before it is merged, and all access through `WorkingDocument`. The
format can change later without touching the stages.

| Option | Provenance | Human review | Extensibility | Data protection |
|---|---|---|---|---|
| One JSON file, layer per stage (current) | element IDs and regions in every layer | one readable file | new layer = new schema | one file to protect and delete |
| Several linked files (linked data) | explicit links between files | spread over files | very flexible | many files to track and delete |
| Database, stages exchange references | queryable history | needs a viewer | schema migrations | access control, but data outlives the job unless purged |
| Existing standard (for example DocLang XML) | covers text, layout, fields, entities | tools may exist | bound to the standard's model | as for one file |
| Modular files composed into one document | per-module | assembled view needed | modules added freely | as for several files |

## Consequences
- Pros: simple to inspect, diff and delete; each layer has a schema; stages stay isolated.
- Cons: the whole file is rewritten after each stage; large documents give large files; no concurrent
  writers.
- Revisit in Π3 with layouts Δ2 and Δ3 and the human-review interface, which may favour a database or
  DocLang.

## Alternatives considered
The other four rows of the table above; none is needed for Δ1, and each adds infrastructure or a
dependency before its benefit is measured.
