<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# Assumptions and open questions

Version 0.2.0 was built before some inputs from the project partners were available. Where an input was
missing, the build uses an interim assumption so that work could continue. This page lists those
assumptions, the API design that was deferred, and the known gaps and limitations of this version.

Open questions are numbered Ε1–Ε14 as in the requirements deliverable (Π1), and only those that affect
the architecture are listed. **Every assumption below is interim and is to be confirmed in Π3.**

## Interim assumptions

| # | Question | Interim assumption in 0.2.0 | Where it lives | Needed to close it |
|---|---|---|---|---|
| Ε1 | Which document types are in scope | Five types (below) | `config/document_types.yaml`, `config/templates/` | The final list from the client's team and the pilot |
| Ε4 | Interoperability framework and authentication | REST with OpenAPI 3.1 and OAuth 2.0 client credentials, for the API that is not yet built | This page ([REST API](#rest-api-deferred)) | Input from GRNET (ΕΔΥΤΕ) |
| Ε8 | Compute resources and GPU | CPU only; no GPU code path | `Dockerfile`, runner environment | Resource specification from GRNET |
| Ε9 | Retention and deletion | Working files are deleted at the end of each run; the caller owns the output | `src/ai4evidence/orchestrator.py` | Retention period and deletion policy from GRNET |
| Ε10 | Personal-data categories | The preliminary list of nine categories, `health` as special category (GDPR Art. 9) | `config/personal_data.yaml`, output schema enum | Confirmation by GRNET's data protection officer |
| Ε13 | OOTS semantics version | Document types carry `standard_mapping.status: pending` | `config/mapping.yaml`, `config/vocabularies.yaml` | A fixed OOTS evidence-type version |
| Ε14 | Interface and orchestration | Thin interface, job queue and stage orchestration kept separate; only the orchestration exists | This page ([REST API](#rest-api-deferred)) | A decision record on the interface |

<a id="e1-document-types"></a>

### Ε1: document types

Five types are implemented: tax clearance certificate, social security clearance certificate, GEMI
general certificate, certificate of representation, and solemn declaration. Only the tax clearance
template is marked final (`draft: false`); the other four are drafts, checked only against synthetic
layouts. Adding or removing a type is a configuration change plus
classifier retraining ([extending.md](extending.md#add-a-document-type)). *To be confirmed in Π3.*

### Ε4: interoperability and authentication

There is no network interface at this version, so no authentication is implemented. The deferred design
below assumes REST described with OpenAPI 3.1 and OAuth 2.0 client credentials. Nothing in the stages
depends on this choice: the interface only has to deliver a file and collect `result.json` or
`problem.json`. *To be confirmed in Π3.*

### Ε8: compute resources

Everything runs on CPU ([ADR-0002](../adr/0002-linux-containers-cpu-only.md)); stages are started with
`CUDA_VISIBLE_DEVICES=""`. The only timings so far come from the development container (4 CPUs), on the
35 issued documents described under [Measured on issued documents](#measured-on-issued-documents)
(61 pages, 1 to 7 pages each), processed four at a time:

| Measure | Value |
|---|---|
| Wall time for all 35 documents | about 13 minutes (about 23 s per document) |
| Time per document, four running at once | median 74 s (59–204 s) |
| `text` stage (embedded text or OCR, layout and table models) | median 40 s, up to 163 s |
| `personal_data` stage | median 20 s |
| `classification` stage | median 5 s |
| Each other stage | 1–2 s |

Each stage is a new process that imports its libraries and loads its models for every document; that
start-up is likely a large share of these times and has not been measured separately.
Measurements on the target infrastructure are needed before sizing. *To be confirmed in Π3.*

### Ε9: retention and deletion

`ai4evidence run` copies the input into a temporary job directory, which holds the working document and
is deleted when the run ends, whatever the outcome. The only files left are `result.json` or
`problem.json` in the `--out` directory; log lines never contain document text or values. The
input file's name is not stored anywhere. Retention of outputs is the caller's responsibility; there is
no retention setting yet. The requirements proposed deleting source documents and working documents a
configurable number of days after the output is delivered, by `document_id`; that applies to the future
service, not to the command-line tool. *To be confirmed in Π3.*

<a id="e10-personal-data-categories"></a>

### Ε10: personal-data categories

The categories are `name`, `national_identifier`, `tax_identifier`, `social_security_number`,
`contact`, `address`, `financial_account`, `date_of_birth` and `health` (special category). They appear
both in `config/personal_data.yaml` and in the output schema enum, so changing the list is a schema
change. Marks point to elements; values are never copied or redacted
([ADR-0011](../adr/0011-personal-data-marking.md)). *To be confirmed in Π3.*

### Ε13: OOTS version

The document type is not mapped to an OOTS evidence type: `config/vocabularies.yaml` records the OOTS
version as `not fixed`, and every document type gets `standard_mapping.status: pending` with a reason.
Once a version is fixed, the mapping is a configuration change
([extending.md](extending.md#add-a-vocabulary-mapping)). *To be confirmed in Π3.*

<a id="rest-api-deferred"></a>

## REST API (deferred)

### Why it is not in 0.2.0

- The interim build was defined as a runnable pipeline that can be executed in an independent
  environment. A command-line tool in a container meets that, and it keeps the processing core testable
  without a service around it ([ADR-0004](../adr/0004-stage-commands-and-working-document.md)).
- The two inputs the interface depends on were not available: the interface and orchestration decision
  (Ε14) and the interoperability and authentication framework (Ε4).
- Building an API first would have fixed choices (authentication, job model, error format) that those
  inputs should decide.

What was done instead keeps the API cheap to add: the output and problem schemas are already in the
form an HTTP API would return (the problem report is RFC 9457 problem details, with HTTP status codes);
`client_reference` and `job_id` are already carried through; and the orchestrator already has job states
(`queued → running → complete | rejected | failed`) and exit codes that map to them.

### Design (interim, to be confirmed in Π3)

Following the Ε14 assumption, three parts are kept separate:

```mermaid
flowchart LR
  C["Client\n(e-procurement system)"] -->|"HTTPS, OAuth 2.0\nclient credentials"| API["Thin API\nsubmit, status, result"]
  API -->|"job"| Q["Job queue"]
  Q --> W["Worker\n= ai4evidence run"]
  W -->|"result.json / problem.json"| S["Result store\n(retention per Ε9)"]
  API -->|"read"| S
```

| Operation | Request | Response |
|---|---|---|
| Submit | `POST /documents`, the file as body or multipart, optional `client_reference` and `reference_date` | `202 Accepted` with `job_id` and a status URL |
| Status | `GET /jobs/{job_id}` | `queued`, `running`, `complete`, `rejected` or `failed` |
| Result | `GET /jobs/{job_id}/result` | `200` with `application/json` output 0.2.0 when complete; `422` or `500` with `application/problem+json` problem 0.1.0 otherwise |
| Delete | `DELETE /documents/{document_id}` | `204`; removes stored results (Ε9) |

- The API never parses documents; the worker runs the existing pipeline unchanged, one document per job.
- Separating the API from the workers keeps the exposed surface small, lets workers scale on their own,
  and allows the pipeline to be put behind another framework without changing any stage.
- The OpenAPI 3.1 description would reference the existing JSON schemas directly.

## Known gaps

Gaps and limitations of the code at this version, with the files concerned.

### Accuracy and measurement

- **Measured on a small set of issued documents only**, without hand-made labels: field values were
  counted, not checked (see below). The classifier is trained on the synthetic set only.
- **Confidences are not calibrated.** They are tiers and heuristics
  ([confidence-and-provenance.md](confidence-and-provenance.md)), and the thresholds in
  `config/thresholds.yaml` are provisional.
- **Four of five templates are drafts** (`config/templates/*.yaml`, `draft: true`).

### Measured on issued documents

The pipeline was run once, locally, on 35 issued documents (real certificates and declarations, kept
outside the repository; no values from them appear here). The code was the same as this version's
apart from stage names, and the document-type classifier was the same model. Results are counts only:

| Type | Files | Type correct | Type accepted | Fields found / not found | Personal-data marks |
|---|---|---|---|---|---|
| Tax clearance certificate | 6 | 6 | 5 | 26 / 28 | 10 |
| Social security clearance certificate | 3 | 3 | 3 | 3 / 24 | 0 |
| GEMI general certificate | 4 | 4 | 4 | 26 / 22 | 11 |
| Certificate of representation | 4 | 1 (3 → `unknown`) | 0 | 6 / 4 | 12 |
| Solemn declaration | 10 | 10 | 10 | 60 / 90 | 80 |
| Other documents (expected `unknown`) | 8 | 8 | — | — | 15 |

- 32 of 35 document types were right; the three misses went to `unknown`, never to a wrong type.
- No document failed and none was rejected for missing provenance.
- "Fields found" counts template fields with a value; whether each value is correct was not checked,
  because the documents have no hand-made labels yet. Low counts for social security clearance and
  certificates of representation suggest templates that do not yet fit the issued layouts.
- Thirty-five documents is too few for accuracy figures; this is a smoke test, not an evaluation.

### Functionality

- **No statistical named-entity model.** Entities come from rule recognisers
  (`src/ai4evidence/stages/entities.py`): patterns, check digits, labels and page-header heuristics.
  Names that appear without a known label are not found.
- **Free-text personal data** is found by pattern only (e-mail, phone, Greek address) through Presidio
  pattern recognisers (`config/personal_data.yaml`); names in running text are not detected unless they
  are entities or template fields.
- **Tables and cells carry no confidence or status**: the table model's scores are not passed through
  (`src/ai4evidence/text/tables.py`, `build_tables` in `src/ai4evidence/stages/fields.py`).
- **Only the sequential arrangement (`D1`).** `D2` (gated) and `D3` (routed), and the `skipped`/`escalated` stage-run
  outcomes, are reserved in the schema but not implemented (`config/pipeline.yaml`).
- **No human-review interface.** Review is signalled by `below_threshold`, `inconclusive` and
  `value: null` only.
- **Vocabulary mapping covers two fields** (`tax_id`, `legal_name`); Core Person and Core Location
  versions are unverified and OOTS is not fixed (`config/mapping.yaml`, `config/vocabularies.yaml`).
- **`processing.errors` and `stage_runs[].component`** are in the schema but not filled. Stage durations
  are logged only, to keep outputs identical between runs.

### Build and operation

- **No OS-level network isolation in development.** ADR-0014 mentions `unshare -rn`; the code relies
  on the in-process guard (`src/ai4evidence/netguard.py`) and, in the release image, on `docker run
  --network none`.
- **No retention setting** (Ε9).

### Small inconsistencies

- `ocr_weight` for entities defaults to 0.3 in code (`src/ai4evidence/stages/entities.py`) but is 0.5
  in `config/stages/entities.yaml`. The configuration value applies; the code default only matters if
  the key is removed.
- Some accepted ADRs describe the design in terms the code no longer uses (stage numbers instead of
  names, a `D1` layout file instead of `config/pipeline.yaml`); the [ADR index](../adr/README.md)
  lists them.
