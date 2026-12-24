<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# Architecture decision records

Each file records one decision: its context, the decision, its consequences and the alternatives that
were considered ([ADR-0001](0001-record-architecture-decisions.md)). New records use
[`0000-template.md`](0000-template.md), take the next free number and start as `Proposed`; a person
marks them `Accepted` or supersedes them. An accepted record is not rewritten: a later decision
supersedes it.

## Index

| ADR | Decision | Status |
|---|---|---|
| [0001](0001-record-architecture-decisions.md) | Record architecture decisions | Accepted |
| [0002](0002-linux-containers-cpu-only.md) | Build, test and run in Linux x86_64 containers, CPU only | Accepted |
| [0003](0003-python-315.md) | Python 3.15, uv, PyTorch CPU index | Accepted |
| [0004](0004-stage-commands-and-working-document.md) | Isolated stage commands over a shared working document | Accepted |
| [0005](0005-sequential-layout-first.md) | Sequential layout (D1) first | Accepted |
| [0006](0006-licensing-and-dependency-policy.md) | Licences and dependency policy | Accepted |
| [0007](0007-pdf-and-ocr-stack.md) | PDF and OCR stack | Accepted |
| [0008](0008-coordinates-text-and-ids.md) | Coordinates, text normalisation and identifiers | Accepted |
| [0009](0009-provenance-and-confidence.md) | Mandatory provenance, confidence and thresholds | Accepted |
| [0010](0010-output-and-problem-schemas.md) | Output schema 0.2.0 and problem schema 0.1.0 | Accepted |
| [0011](0011-personal-data-marking.md) | Mark personal data, never redact; no values in logs | Accepted |
| [0012](0012-rules-and-vocabularies-as-config.md) | Business rules and vocabulary mapping as versioned configuration | Accepted |
| [0013](0013-test-data.md) | Synthetic test data in the repository; real documents outside it | Accepted |
| [0014](0014-no-network-pinned-models.md) | No network at run time; models pinned and fetched at build time | Accepted |
| [0015](0015-git-workflow.md) | Local-first history, one conventional commit per deliverable | Accepted |

Further decisions taken while implementing these (for example on the classifier, the templates, the
rules semantics and the release image) are recorded as `Proposed` and are under review; they will be
added here once accepted.

## Where the implementation differs from the accepted text

The records above were accepted before the implementation. The code follows their decisions, but some of
the details they name changed during implementation. Until superseding records are accepted, the
architecture documentation describes the code, and these differences apply:

| ADR | The record says | The code at this version |
|---|---|---|
| [0004](0004-stage-commands-and-working-document.md) | `ai4evidence stage <s0..s8> …` | Stages are addressed by name: `intake`, `text`, `classification`, `entities`, `fields`, `personal_data`, `rules`, `mapping`, `assembly`; the output records them as `S0` to `S8` (see [pipeline.md](../architecture/pipeline.md)) |
| [0005](0005-sequential-layout-first.md) | Layout in `config/layouts/D1.yaml`; output records `arrangement: D1` | Layout in `config/pipeline.yaml`; output records `arrangement: D1` (`D2` and `D3` are reserved) |
| [0009](0009-provenance-and-confidence.md) | Placeholder thresholds such as 0.80 | Provisional per-kind thresholds between 0.35 and 0.8 in `config/thresholds.yaml` (see [confidence-and-provenance.md](../architecture/confidence-and-provenance.md#thresholds)) |
| [0010](0010-output-and-problem-schemas.md) | Schemas written before the reference schemas arrived | Aligned with the reference schemas, with declared optional fields ([ADR-0020](0020-output-aligned-with-reference-schemas.md), proposed) |
| [0014](0014-no-network-pinned-models.md) | OS isolation (`unshare -rn`) in development where available; an NER model among the pinned models | Only the in-process network guard in development, `--network none` in the release image. There is no NER model; the classifier is a committed JSON model checked by SHA-256 rather than an entry in `models.lock` |
| [0014](0014-no-network-pinned-models.md) | Byte-identical output apart from timestamps and job IDs | Also apart from `document_id`, which is a new UUID per run |

## Repository and contribution rules

[ADR-0015](0015-git-workflow.md) records how work was organised before it reached a shared repository.
The repository designated by ΕΕΛΛΑΚ, as the project's open source steward, and its contribution rules
take precedence over it: code review, automated checks, a Developer Certificate of Origin sign-off on
every contribution and SPDX identifiers on every file. ΕΕΛΛΑΚ approves merges, releases and
architectural changes, and code deliverables are submitted as tags in that repository.

The published copies of these records have had wording about the internal build process removed;
the decisions are unchanged.
