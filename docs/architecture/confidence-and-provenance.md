<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# Confidence and provenance

AI4Evidence does not decide whether a supporting document is acceptable. It produces data that a person
or a downstream system can check, and it says how far each piece of that data can be trusted
(confidence) and exactly where on the page it came from (provenance). This page explains how both are
computed at this version, how confidence becomes a `status`, how statuses propagate, how missing
provenance leads to rejection, and how a person is pointed to what needs review.

See [output-schema.md](output-schema.md) for the fields themselves and
[ADR-0009](../adr/0009-provenance-and-confidence.md) and
[ADR-0010](../adr/0010-output-and-problem-schemas.md) for the decisions.

## Confidence

A confidence is a number in [0, 1] attached to one element. It is **not** a calibrated probability:
each stage computes it differently, so a confidence can only be compared with the threshold for the
same kind of element (`config/thresholds.yaml` says so in its header). Calibration on a labelled set is
future work (see [assumptions-and-open-questions.md](assumptions-and-open-questions.md#known-gaps)).

### Per stage

| Stage | Element | How confidence is computed |
|---|---|---|
| `text` | word (working document only) | OCR words: Tesseract's word confidence, scaled to [0, 1]. Embedded-text words: none. The page records the mean OCR confidence. Text confidence is not an output element; it feeds the stages below |
| `classification` | `document_type` | The classifier's probability for the chosen class. For `unknown`: the probability of the catch-all `_other` class if that class won, otherwise 1 − the best probability |
| `entities` | entity | A fixed tier per kind of evidence (table below), reduced by the lowest OCR confidence of the entity's words: tier × (1 − w + w × ocr), with w = `ocr_weight` |
| `fields` | field | See [Fields](#fields) below |
| `fields` | table, cell | None at this version |
| `personal_data` | mark | The confidence of the field or entity marked, or the Presidio recogniser's score for free-text marks |
| `rules`, `mapping` | — | No confidence: rule results are `pass`/`fail`/`inconclusive`/…, mappings come from a curated table |

### Entities

The tiers are in `config/stages/entities.yaml`:

| Tier | Value | Used when |
|---|---|---|
| `check_digit_context` | 0.98 | Check digit passes and a scheme label precedes the value |
| `check_digit` | 0.9 | Check digit passes, no label |
| `pattern_context` | 0.75 | Scheme without a check digit (ADT, GEMI, ADA), label precedes |
| `check_digit_failed` | 0.4 | Check digit fails (emitted only with a label) |
| `date` | 0.95 | A date |
| `date_repaired` | 0.6 | A numeric date with one separator lost to OCR |
| `amount` | 0.9 | A monetary amount |
| `label_anchored` | 0.85 | Value to the right of a known label (person, organisation, place, number) |
| `header` | 0.75 | Issuing organisation line in the page header |
| `quoted` | 0.7 | «…» organisation name in running text |

`ocr_weight` is 0.5 in the shipped configuration (the code default, if the key is missing, is 0.3). On an
embedded-text page there is no OCR confidence and the tier is used unchanged. When two entities of the
same type overlap, the one with the higher confidence is kept.

An identifier whose check digit fails is still emitted, with tier 0.4. The `IDENTIFIER` threshold
(0.35) is set below that tier on purpose: a cleanly printed identifier with a wrong check digit is
`accepted` as *read*, so the validation rule can report it as *invalid* (`fail`). An OCR misread of the
same value drops below 0.35 and becomes `below_threshold`, so the rule is `inconclusive` instead.

### Fields

A field value is found in one of three ways (`src/ai4evidence/stages/fields.py`):

| How | Confidence |
|---|---|
| Next to its label, matched to an entity on the same line | max(entity confidence × label score, reading confidence) |
| Next to its label, no entity | reading confidence = 0.8 × label score × (0.7 + 0.3 × lowest word OCR confidence); the OCR factor is left out on embedded-text pages |
| No label found, best entity of the right type used (`fallback: entity` or `near: header`) | entity confidence × 0.9 |

The label score is 1.0 for an exact label match and the fuzzy similarity (at least 0.88) otherwise. A
date or amount that cannot be parsed gets confidence 0.3. A field that is not found has no confidence.

The entity's tier says whether a value is *valid* (for example a failed check digit); the reading
confidence says whether it was *read* correctly. A field takes the higher of the two, because judging
validity is the rules stage's job.

## Thresholds

`config/thresholds.yaml` has one section per kind of element. The values are provisional until they
are set by evaluation on a labelled set.

| Section | Key | Value | Lookup |
|---|---|---|---|
| `document_type` | `unknown_below` | 0.45 | Below this, or if `_other` wins, the type is `unknown` |
| `document_type` | `default` | 0.7 | `per_type.<code>`, else `default` |
| `entities` | `default` | 0.6 | `per_type.<TYPE>.<SCHEME>`, else `per_type.<TYPE>.default`, else `default` |
| `entities` | `per_type` | `IDENTIFIER` 0.35, `DOCUMENT_NUMBER` 0.6, `DATE` 0.8, `MONETARY_AMOUNT` 0.7, `PERSON`/`ORGANIZATION`/`LOCATION` 0.6 | |
| `fields` | `default` | 0.6 | `per_field.<document_type>.<name>`, else `per_field.<name>`, else `default` |
| `tables` | `default` | 0.6 | Applies to tables and cells that carry a confidence (none at this version) |
| `personal_data` | `default` | 0.5 | `per_category.<category>`, else `default` |

`status` is `accepted` when confidence ≥ threshold and `below_threshold` otherwise
(`src/ai4evidence/thresholds.py`).

If a section is missing from the file, the code default for that section is used and the output gets a
`THRESHOLD-DEFAULT` warning in `processing.warnings`, so a result produced with built-in defaults is
visible as such.

The personal-data stage also has its own `mark_threshold` (0.5, `config/stages/personal_data.yaml`) for
the status it writes in its layer. The assembly stage recomputes every status from
`config/thresholds.yaml`, so the output follows the thresholds file.

## Propagation

The assembly stage recomputes all statuses together (`_rescore` in
`src/ai4evidence/stages/assembly.py`), so that doubt flows from an element to the elements built on it:

```mermaid
flowchart LR
  DT["document_type\nunknown or below_threshold"] -->|all fields| F["field\nbelow_threshold"]
  E["entity\nbelow_threshold"] -->|fields that refer to it| F
  F -->|rules that read it| R["validation result\ninconclusive"]
```

1. **Document type.** If the type is `unknown` or `below_threshold`, every field with a value is
   `below_threshold`: the template may be the wrong one.
2. **Entities.** A field whose `entity_refs` include a `below_threshold` entity is `below_threshold`.
3. **Fields.** Otherwise a field's own confidence is compared with its threshold.
4. **Rules.** A validity or consistency rule with a `below_threshold` input is `inconclusive`; a
   completeness rule is `inconclusive` if all inputs are present but one is below threshold. The fields
   stage applies steps 1–3 with the same thresholds when it writes its layer, so the rules stage sees
   the same statuses that the output shows.
5. A field with `value: null` has no confidence and no status.

Propagation never raises a status: an `accepted` element can become `below_threshold`, never the
reverse.

## Provenance

Every document type, field, table, cell, entity and personal-data mark carries `provenance`:

- `stage` and `component`: what produced the element (for example `entities` / `rules-header`).
- `regions`: at least one `{page, bbox}` in PDF points, top-left origin, optionally with a `text_span`
  (code-point offsets in the page text).
- `derived_from`: element IDs the element was built from (a field from an entity, a mark from a field).
- `basis`: `extracted`, `derived` or `searched`.

Provenance is what makes the output checkable: a reviewer can open the page, draw the box and compare.
It is also what makes rejection possible: an element without a location cannot be checked, so it is not
returned.

### Provenance rule PROV-001

PROV-001 (`src/ai4evidence/provenance.py`): every element listed above has a `provenance` object with
at least one region, and every region's `bbox` has four numbers with positive width and height
(`x1 > x0` and `y1 > y0`).

It is checked in two places:

```mermaid
flowchart TD
  S["stage writes its layer"] --> V{"layer valid\nagainst its schema?"}
  V -- yes --> M["merged into the working document"]
  V -- "no (exit 2)" --> P{"PROV-001 violations\nin the layer?"}
  P -- yes --> REJ["rejected\nproblem.json, exit 4"]
  P -- no --> FAIL["failed: STAGE-ERROR\nproblem.json, exit 5"]
  M --> A["assembly builds the output"]
  A --> Q{"PROV-001 violations\nin the output?"}
  Q -- yes --> REJ
  Q -- no --> OK["complete\nresult.json, exit 0"]
```

1. **Assembly** checks the assembled output before writing it. Any violation turns the run into a
   rejection.
2. **Orchestrator.** The layer schemas already require regions, so a component that drops positions
   usually makes its own layer invalid (contract exit code 2) before assembly runs. The orchestrator
   then reshapes that layer as output (`_as_output`) and applies PROV-001 to it, so the violation is
   reported as a rejection naming the stage and component, not as a generic stage error. Paths in the
   report match output paths (for example `/fields/4`).

A rejection writes a problem report with `outcome: rejected`, HTTP status 422, type
`urn:ai4evidence:problem:provenance-missing`, and one violation per element: rule, stage, component and
version, element type, ID and bilingual label, JSON pointer, and a bilingual message. It never contains
document text. Reference case C (`fixtures/reference/`) exercises this path with a test hook that drops
positions from the fields stage.

A rejected document produces **no** partial output. This is deliberate
([ADR-0009](../adr/0009-provenance-and-confidence.md)): untraceable data must not reach a decision.

## Human review

There is no review interface at this version. The output tells a reviewer where to look:

| Signal | Meaning | What a reviewer does |
|---|---|---|
| `document_type.code: unknown` or `status: below_threshold` | The type, and therefore the template, may be wrong | Confirm the type; treat all fields as unconfirmed |
| `status: below_threshold` on a field, entity or mark | The value may be misread | Compare the value with the page region |
| `value: null`, `basis: searched` | A template field was not found on the searched pages | Look for it on the page; it may be absent or unreadable |
| Validation `inconclusive` | A rule could not be decided on confident data | Decide the rule by hand |
| Validation `fail` | A rule failed on confident data | Check the evidence; this is the case the rule exists for |
| `processing.warnings` `THRESHOLD-DEFAULT` | Built-in thresholds were used | Check the deployment's configuration |
| `problem.json` with `outcome: rejected` | Output withheld for missing provenance | Report to operators; the document can be re-submitted after a fix |

A review queue, the routing of low-confidence documents to a stronger model ("escalated" stage runs) and
the recording of reviewer corrections are not implemented (see
[assumptions-and-open-questions.md](assumptions-and-open-questions.md#known-gaps)).
