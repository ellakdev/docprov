<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# The pipeline

AI4Evidence runs nine **stages** over one shared **working document**. Each stage is a separate
command, run in its own process. It reads the layers it needs and writes exactly one layer, or two in
the case of `text`. An **orchestrator** runs the stages in the order given by a **layout** graph and
turns the final state into `result.json` or `problem.json`.

- Stages never call each other. They communicate only through the working document, and refer to
  earlier elements by ID ([ADR-0004](../adr/0004-stage-commands-and-working-document.md)).
- Every layer is validated against its JSON Schema before it is merged. A stage that writes an invalid
  layer changes nothing.
- Every element a stage produces carries its provenance: stage, component and page regions.

## Stages at a glance

| Order | Stage | Reads | Writes | Component (as recorded) | Main libraries |
|---|---|---|---|---|---|
| 1 | `intake` | the received file | `source` | `intake` | pypdfium2, Pillow, img2pdf |
| 2 | `text` | `source`, the file | `text`, `layout` | `pdfium` or `pdfium+tesseract`; tables: `docling` | pypdfium2, Tesseract 5, OpenCV, glossAPI, Docling |
| 3 | `classification` | `text` | `classification` | `tfidf-logreg` | scikit-learn (inference with NumPy) |
| 4 | `entities` | `text` | `entities` | `rules` (`rules-label`, `rules-header`, `rules-quoted` per entity) | python-stdnum |
| 5 | `fields` | `text`, `layout`, `classification`, `entities` | `fields_tables` | `template`; tables: `docling-<version>` | — |
| 6 | `personal_data` | `text`, `entities`, `fields_tables` | `personal_data` | `personal-data` (`person-context`, `entity-type`, `presidio-patterns` per mark) | Presidio analyzer (pattern recognisers only) |
| 7 | `rules` | `classification`, `fields_tables` | `validation` | `rules` | python-stdnum, jsonschema |
| 8 | `mapping` | `classification`, `entities`, `fields_tables` | `standards_mapping` | `mapping-table` | — |
| 9 | `assembly` | all nine layers | the output, or a rejection | `assembly` | jsonschema |

"Reads" is the stage's `REQUIRES` tuple: the runner refuses to start a stage whose required layers are
missing or invalid. Stages may read the received file (`<artifacts>/input`) as well.

The code, the configuration, the working document and the logs use the names above. The output and the
problem report use the codes `S0` to `S8` (Σ0 to Σ8 in design documents), which the assembly stage and the
problem report fill in (`STAGE_CODES` in `src/ai4evidence/stagekit.py`). The mapping is `intake` = Σ0, `text` = Σ1, `classification` = Σ2,
`entities` = Σ3, `fields` = Σ4, `personal_data` = Σ5, `rules` = Σ6, `mapping` = Σ7, `assembly` = Σ8.

## The sequential layout

The only arrangement in this version is **sequential**, defined in `config/pipeline.yaml`:

```mermaid
flowchart LR
    intake --> text --> classification --> entities --> fields --> personal_data
    personal_data --> rules
    personal_data --> mapping
    rules --> assembly
    mapping --> assembly
```

`rules` and `mapping` both depend only on `personal_data` and do not depend on each other, but the
orchestrator runs one stage at a time, so they run one after the other in file order (`rules`, then
`mapping`). Running them in parallel is possible later without changing either stage.

The output records it as `processing.arrangement: "D1"`. The schema also accepts `D2` (gated) and `D3`
(routed) for the later arrangements (stages skipped or escalated by a gate). `processing.stage_runs` already
records an `outcome` per stage for that purpose; in this version every outcome is `executed`.

### Layout check

Before any document is touched, `orchestrator.load_layout` checks the layout:

1. every stage id is known (a key of `stagekit.STAGE_MODULES`, not `stub`) and appears once;
2. every `after` entry names a stage in the layout;
3. there is no cycle (stages are ordered topologically, keeping file order among stages that are ready
   at the same time);
4. every stage finds each of its `REQUIRES` layers produced by a stage that precedes it on **every**
   path (only ancestors in the graph count).

`REQUIRES` is read from each stage module's source with `ast`, so the check imports no heavy
dependencies. A layout that fails any check makes `ai4evidence run` exit with code **6**
(`CONFIG-INVALID` in the log) without processing the file. An invalid `--reference-date` also exits 6
(`REFERENCE-DATE-INVALID`).

## A run, step by step

```mermaid
sequenceDiagram
    autonumber
    participant C as ai4evidence run
    participant O as Orchestrator
    participant R as Runner
    participant S as Stage process
    participant W as Working document
    C->>O: file, --out, --reference-date, --client-reference, --config
    O->>O: check layout (exit 6 on error)
    O->>W: create in a temporary job directory; copy file to artifacts/input
    O->>W: processing: arrangement, config digest, started_at
    loop each stage in layout order
        O->>R: run_stage(stage, workdoc, artifacts, config/stages/<stage>.yaml)
        R->>S: subprocess with the network guard installed first
        S->>W: read required layers (validated)
        S-->>R: layer JSON in a temporary file, exit code
        R->>R: validate the layer against its schema
        R->>W: merge and save (only if exit 0 and valid)
        R-->>O: exit code and output
        O->>W: stage_runs += {stage, executed}
    end
    O->>C: write result.json or problem.json; delete the job directory
```

1. **Job set-up.** The orchestrator creates a temporary directory holding `artifacts/input` (a copy of
   the file, under that fixed name) and `workdoc.json`. The working document gets a new `document_id`
   and `job_id` (UUIDs), the submission (`reference_date`, default today; `client_reference`) and a
   `processing` block with the arrangement, the SHA-256 digest of the whole configuration directory and
   the start time. Any `result.json` or `problem.json` already in `--out` is removed first.
2. **Stages.** For each stage, the runner starts
   `python -c <bootstrap> stage <name> --input workdoc.json --artifacts <dir> --config <config>/stages/<name>.yaml --output <tmp>/layer.json`.
   The bootstrap installs the network guard before any stage code is imported.
3. **Assembly.** The last stage returns either `{"outcome": "complete", "result": …}` or
   `{"outcome": "rejected", "problem": …}`. The orchestrator writes the matching file and, for a
   complete run, logs `THRESHOLD-DEFAULT` for each kind of element with no section in `thresholds.yaml`.
4. **Clean-up.** The job directory (copy of the file and working document) is deleted. Durations go to
   the log only, so two runs of the same input with the same configuration give the same output apart
   from IDs and timestamps.

Job states, logged as `job_state` events: `queued` → `running` → `complete` | `rejected` | `failed`.

| Exit code of `ai4evidence run` | Meaning | File written |
|---|---|---|
| 0 | complete | `result.json` |
| 4 | rejected (an element has no page region) | `problem.json` |
| 5 | failed (unreadable input or a stage error) | `problem.json` |
| 6 | configuration error (layout or reference date); nothing processed | none |

## The stage contract

Every stage command follows the same contract, implemented once in `stagekit.py`:

```
ai4evidence stage <name> --input <workdoc.json> --artifacts <dir> [--config <stage.yaml>] --output <layer.json>
```

| Exit code | Meaning | Output file |
|---|---|---|
| 0 | success | the layer (or, for `text`, `{"text": …, "layout": …}`) |
| 2 | the input breaks the contract (missing or invalid layer, bad configuration) | none |
| 3 | processing error | none, except intake failures, which write `{"failure": {reason_code, document_id, digest}}` |

Contract codes (exit 2), as logged: `CONFIG-MISSING`, `CONFIG-INVALID`, `WORKDOC-INVALID`,
`ARTIFACTS-MISSING`, `LAYER-MISSING`, `LAYER-INVALID`, and per stage `RULES-MISSING`, `RULES-INVALID`
(rules) and `MAPPING-INVALID` (mapping). A stage that defines `check_config` refuses a bad
configuration before it reads the working document. Any other exception is exit 3 with code
`STAGE-ERROR`. Only the exception's class name is logged, never its message, which could contain
document text.

Inside a stage process, standard output and standard error are redirected to `/dev/null`, so
third-party libraries cannot print document content; only the structured log keeps the original
standard error (see [Logging](#logging)). `AI4E_DEBUG=1` turns this off for local debugging.

The runner adds three rules around the stage:

- **Timeout.** A stage that runs longer than 1,800 seconds is stopped and treated as exit 3.
- **Schema check.** The output must be valid JSON and every layer it writes must validate against
  `schemas/layers/<layer>.schema.json`. Otherwise the result is exit 2 (`LAYER-INVALID` in the log) and
  nothing is merged.
- **Environment.** The child gets `CUDA_VISIBLE_DEVICES=""`, `HF_HUB_OFFLINE=1`,
  `TRANSFORMERS_OFFLINE=1` and `OMP_THREAD_LIMIT=1` (CPU only, offline, deterministic OCR). With
  `AI4E_FORBID_NETWORK=1` (set in the release image) it first runs a probe and refuses to start a stage
  if a test connection is not blocked.

## Failure and rejection paths

```mermaid
flowchart TD
    start([stage finished]) --> ok{exit 0?}
    ok -- yes --> asm{assembly?}
    asm -- no --> next([record executed, next stage])
    asm -- yes --> out{outcome}
    out -- complete --> res([result.json, exit 0])
    out -- rejected --> rej([problem.json: rejected, exit 4])
    ok -- no --> intake{intake failure<br/>with reason code?}
    intake -- yes --> failR([problem.json: failed with that reason, exit 5])
    intake -- no --> two{exit 2 with an output?}
    two -- yes --> prov{output elements<br/>without page regions?}
    prov -- yes --> rej
    prov -- no --> failS([problem.json: failed, STAGE-ERROR, exit 5])
    two -- no --> failS
```

- **Failed** (`outcome: failed`, exit 5). The intake stage reports `FILE-CORRUPT`, `FILE-ENCRYPTED`,
  `FILE-UNSUPPORTED-TYPE`, `FILE-TOO-LARGE` or `FILE-PAGE-LIMIT` (HTTP status 422 in the report). Any
  other stage that does not finish cleanly gives `STAGE-ERROR` (status 500) naming the stage.
- **Rejected** (`outcome: rejected`, exit 4, status 422). The provenance rule `PROV-001` found elements
  without a page region. Two places apply it: the assembly stage, on the assembled output, and the
  orchestrator, on a layer the runner refused (exit 2). The second case matters because a component that
  drops positions writes a layer that fails its schema (empty `regions`), and that should read as
  "rejected, with the elements named", not as a generic failure. Reference case C shows this path.

There is no partial output: a rejected document gets no `result.json`. See
[confidence and provenance](confidence-and-provenance.md#provenance-rule-prov-001).

## The stages

### 1. `intake` → `source`

Code: `stages/intake.py`, `document.py`. Settings: `config/stages/intake.yaml`.

- Hashes the received bytes (SHA-256): the digest identifies the file in the output and in problem
  reports.
- Checks the size limit (`max_bytes`, default 50 MiB) before opening anything.
- Detects the format from the first bytes (a PDF may have up to 1 KiB of leading junk). JPEG, PNG and
  TIFF images are wrapped into a PDF, one page per frame, with img2pdf. An image without a usable
  resolution (none, 72 or 96 DPI) is assumed to be an A4-wide scan, so page sizes in points stay
  realistic. Recognisable formats that are not accepted (ZIP and Office files, GIF, BMP, RTF, XML,
  HTML) give `FILE-UNSUPPORTED-TYPE`; anything else unreadable gives `FILE-CORRUPT`.
- Opens the PDF with pypdfium2. A password-protected PDF gives `FILE-ENCRYPTED`; a PDF that opens but
  carries an `/Encrypt` dictionary is recorded with `encrypted: true`.
- Checks the page limit (`max_pages`, default 100) and records each page's displayed width and height in
  points and its rotation.
- Writes `media_type: application/pdf` (what the later stages read) and `input_media_type` (what was
  received).

It does **not** store the file name, deskew, detect orientation beyond the PDF's rotation flag, remove
passwords or scan for malware.

### 2. `text` → `text` and `layout`

Code: `stages/text.py`, `text/`. Settings: `config/stages/text.yaml`. Decision:
[ADR-0007](../adr/0007-pdf-and-ocr-stack.md).

Per page, the stage chooses between the **embedded text layer** and **OCR**:

1. Reads the embedded words with pypdfium2 (character boxes merged into words, converted to points from
   the top-left of the displayed, rotated page).
2. Computes quality signals on that text: character count, characters per 1,000 square points, the share
   of Greek and Latin letters, digits, and the garbage and mojibake shares. The last two come from
   glossAPI's Rust scorers when installed, and fall back to counting replacement characters.
3. If every limit in `quality` passes, keeping per-language overrides for the page's detected language,
   the page uses its embedded text (`text_source: embedded`).
4. Otherwise the page is rendered at 300 DPI in greyscale, long horizontal and vertical ruling lines are
   painted white (OpenCV), and Tesseract 5 reads it with `ell+eng`, `--oem 1 --psm 3`, using the pinned
   `tessdata_best` models when present (`text_source: ocr`). Word confidences are Tesseract's divided by
   100. Common OCR confusions are fixed per word: the micro sign becomes Greek mu, and in a word that
   mixes Greek and Latin letters, the minority letters are swapped for their look-alikes in the majority
   script when every one of them has a look-alike.

The words are grouped into lines (by the OCR engine's line key, or by vertical overlap) and lines into
blocks. Each page gets its NFC text, built by joining words with spaces and lines with newlines, so that
every word has a character `span` into that text. IDs: words `w<page>-<n>`, lines `l<page>-<n>`, blocks
`b<page>-<n>`. The page language is `el` or `en`, whichever letter share is larger.

**Tables.** Docling (layout model and TableFormer in `fast` mode, with Docling's own OCR off) finds tables
and cell boxes on the PDF. Cell text is not taken from Docling: each cell gets the words of the `text`
layer whose centres fall inside it, so tables point to the same words as everything else. If Docling
fails, the stage logs `TABLES-UNAVAILABLE` and continues with no tables.

`meta.model_revisions` records the Docling model revisions and, when OCR ran with the pinned models, the
`tessdata_best` revision. `meta.version` gains a `+tesseract-<version>` suffix when any page was OCRed.

It does **not** choose OCR per region (the choice is per page), deskew, detect orientation, read
handwriting or recognise checkboxes.

### 3. `classification` → `classification`

Code: `stages/classification.py`, `classify.py`. Settings: `config/stages/classification.yaml`;
types: `config/document_types.yaml`.

- The classifier sees the text of each line above a bottom margin (`bottom_margin_pt`, 50 points), minus
  lines matching `drop_lines_matching` (the synthetic footers and stamps of the test documents), so it
  cannot learn them.
- The model is TF-IDF over character 3- to 5-grams (word-bounded, lower-cased, accents stripped) with
  logistic regression. It is stored as JSON (vocabulary, IDF weights, coefficients), not as a
  pickle, so loading it runs no code. Its SHA-256 is checked against `model.sha256` in the stage settings
  before use.
- Classes are the types of `document_types.yaml` plus `_other`, trained on unrelated synthetic documents
  (`make train-classifier`, `tools/train_classifier.py`).
- The result is `unknown` when there is no text, when the best class is `_other`, or when the best
  probability is below `document_type.unknown_below` (0.45) in `thresholds.yaml`. Otherwise the best type
  is returned with `status: accepted` or `below_threshold` against its threshold (default 0.7).
  For `unknown`, `confidence` is the `_other` probability when `_other` won, otherwise one minus the best
  type's probability.
- Up to three alternative types are listed with their probabilities.
- Provenance: one region per page with words, covering the page above the bottom margin.

One file gets one type; the stage does not split a file holding several documents.

### 4. `entities` → `entities`

Code: `stages/entities.py`, `normalize.py`. Settings: `config/stages/entities.yaml`.

Rule recognisers only; no statistical model is loaded in this version:

| Recogniser | Entity type (scheme) | Confidence tier |
|---|---|---|
| 9-digit number with a valid check digit (python-stdnum) | `IDENTIFIER` (`AFM`) | `check_digit_context` 0.98 if a scheme label precedes it, else `check_digit` 0.9 |
| 11-digit number with a valid check digit | `IDENTIFIER` (`AMKA`) | as above |
| Check digit fails but a scheme label precedes | `IDENTIFIER` (`AFM`, `AMKA`, `IBAN`) | `check_digit_failed` 0.4 |
| IBAN pattern, valid or labelled | `IDENTIFIER` (`IBAN`) | 0.98 valid, 0.4 failed |
| 12-digit number after a GEMI label | `IDENTIFIER` (`GEMI`) | `pattern_context` 0.75 |
| Identity-card pattern after a label | `IDENTIFIER` (`ADT`) | 0.75 |
| Decision number (ΑΔΑ) pattern after a label | `DOCUMENT_NUMBER` (`ADA`) | 0.75 |
| Numeric (`dd/mm/yyyy`) and long-form Greek or English dates | `DATE` | `date` 0.95 |
| Numeric date with one separator lost to OCR (`0702/2027`) | `DATE` | `date_repaired` 0.6 |
| Amount on a line with a currency marker | `MONETARY_AMOUNT` (EUR) | `amount` 0.9 |
| Value to the right of a known label | `PERSON`, `ORGANIZATION`, `LOCATION`, `DOCUMENT_NUMBER` (`PROTOCOL_NUMBER`), `IDENTIFIER` (`ADT`) | `label_anchored` 0.85 |
| Upper-case header line on page 1 with an authority keyword | `ORGANIZATION` | `header` 0.75 |
| «Quoted» name in running text | `ORGANIZATION` | `quoted` 0.7 |

On OCRed text the tier is scaled by the lowest OCR confidence of the entity's words:
`confidence = tier × (1 − w + w × ocr)` with `ocr_weight` w = 0.5, because a misread digit changes a value
silently. Where two recognisers find the same type over overlapping text, the higher confidence wins.

Labels are compared after normalisation (`textview.norm`: accents removed, case folded, only letters and
digits kept), so `Α.Φ.Μ.:`, `ΑΦΜ` and polytonic OCR variants are equal. Labels of six characters or more
also match approximately (similarity ≥ 0.88).

Normalised values: dates in ISO 8601, amounts as a decimal string with `currency: EUR`, identifiers
without separators, names with collapsed spaces. IDs: `e-1`, `e-2`, … in reading order.

It does **not** recognise names or places in running text without a label, resolve co-references, or
link entities to each other.

### 5. `fields` → `fields_tables`

Code: `stages/fields.py`. Templates: `config/templates/<type>.yaml`.

The stage fills the template of the classified type (see [configuration](configuration.md#field-templates)):

- **Label matching.** Each line is assigned to the field whose label starts it, choosing the longest
  matching label among the first six words (exact, or approximate for labels of six characters or more).
  If a field has exact label hits, its approximate hits are ignored.
- **Value.** The value is the rest of that line after the label, with punctuation-only OCR tokens
  dropped. When the template names an entity type, an entity of that type on the same line supplies the
  value and is linked (`entity_refs`, `provenance.derived_from`, `basis: derived`). Otherwise the text is
  normalised by `value_type` (`date` to ISO, `identifier` without separators, `values` lookup for coded
  strings) with `basis: extracted`.
- **Confidence.** Reading confidence = 0.8 × label-match score, scaled by `0.7 + 0.3 × lowest OCR
  confidence` on OCRed text. With a linked entity, the field takes the higher of the entity's confidence
  (times the label score) and the reading confidence. A date or amount that cannot be parsed gets 0.3.
- **Paragraph fields** (`kind: paragraph`) take the paragraph that starts with one of the `starts`
  phrases, up to the next line that starts with a known label.
- **Repeated fields** (a name containing `[]`, such as `representatives[].name`) produce one field per
  label hit: `representatives[0].name`, `representatives[1].name`, and so on.
- **Fallbacks.** A field with `near: header` takes the best header organisation entity, and a field with
  `fallback: entity` takes the best entity of its type anywhere, both with the entity's confidence × 0.9.
- **Not found.** Every template field is written. A field with no value has `value: null`, keeps
  `required`, has no confidence or status, and has provenance with `basis: searched` and one region per
  page (where it was looked for).
- **Type status.** For type `unknown` the stage writes no fields. For a type below its threshold, it
  fills the template and marks every found field `below_threshold`. A field linked to a below-threshold
  entity is also `below_threshold`.

Tables are copied from the `layout` layer with element IDs `t-<n>` and cells `t-<n>-c<row>-<column>`, each
with a region (the cell box) and the component that found it.

It does **not** read values printed below their label, tick boxes, or values split across pages.

### 6. `personal_data` → `personal_data`

Code: `stages/personal_data.py`. Settings: `config/stages/personal_data.yaml`; categories and recognisers:
`config/personal_data.yaml`. Decision: [ADR-0011](../adr/0011-personal-data-marking.md).

The stage **marks**. It never redacts and never copies a value: each mark names a category, whether it is
a special category (GDPR Art. 9), and the IDs of the elements it covers (`targets`). Three sources, in
this order:

1. **Person context.** Fields whose names match a `person_fields` pattern (the declarant's details, a
   representative's name and tax ID) are marked together with the entities they link. This is how a
   natural person's tax ID is marked while a company's is not.
2. **Entities that always belong to a person.** `PERSON` entities and `AMKA`, `ADT` and `IBAN`
   identifiers not already covered.
3. **Free text.** Presidio pattern recognisers built from the `free_text` regular expressions (e-mail,
   Greek mobile and labelled landline numbers, street addresses), skipping text already covered by a mark
   or an entity. No language model is loaded. A hit is linked to the field whose region it overlaps, or
   else to the words it covers.

A mark's confidence is that of the field or entity it marks, or the pattern's score. It gets `accepted`
or `below_threshold` against `mark_threshold` (0.5); a low-confidence mark stays a mark. IDs: `pd-1`,
`pd-2`, ….

### 7. `rules` → `validation`

Code: `stages/rules.py`. Rules: `config/rules.yaml`, validated against `schemas/rules.schema.json`.
Decision: [ADR-0012](../adr/0012-rules-and-vocabularies-as-config.md).

The rules file is validated before the working document is read; an invalid file or an unknown check type
stops the stage with exit 2. Each rule is evaluated against the fields, by name, and the reference date
(from the submission, default the run date):

| Situation | Result |
|---|---|
| The document type is not in `applies_to` | `not_applicable` |
| `completeness` rule or `required` check, an input field has no value | `fail` |
| An input is `below_threshold` | `inconclusive` |
| Other rule kinds, an input has no value | `inconclusive` |
| A date input cannot be parsed | `inconclusive` |
| The check passes or fails | `pass` or `fail` |
| The rule itself raises an error | `error` (the run continues) |

The check types are a closed set: `required`, `pattern`, `check_digit` (`AFM`, `AMKA`, `IBAN`),
`date_order`, `date_within` (days from the reference date) and `equals`. An input named `*required` stands
for every field the template marks as required. A failing rule carries its bilingual message; a message
never contains a value.

### 8. `mapping` → `standards_mapping`

Code: `stages/mapping.py`. Table: `config/mapping.yaml`; vocabularies: `config/vocabularies.yaml`;
mapping records: `config/mapping.sssom.tsv`.

The stage looks up the document type, every field (by name, with `[n]` indexes folded to `[]`) and every
entity (by type), falling back to each section's `default` entry. Each element gets a `standard_mapping`
with status `mapped` (one or more terms with vocabulary, version, term URI, SKOS match type and a
`mapping_ref` into the SSSOM file), or `no_match`, `not_applicable` or `pending`, each with a reason. A
`mapped` entry whose vocabulary is not listed, or a non-mapped entry without a reason, stops the stage
with `MAPPING-INVALID`.

### 9. `assembly` → output

Code: `stages/assembly.py`.

1. Builds the output from the layers without renaming fields: `document` (from `source` and the page
   languages of `text`), `document_type`, `fields`, `tables`, `entities`, `personal_data`, `validation`,
   and each element's `standard_mapping`.
2. Sets every status again from `thresholds.yaml` and propagates `below_threshold`: an `unknown` or
   below-threshold type makes every found field below threshold, and a below-threshold entity makes the
   fields that link it below threshold. Low confidence never removes an element. See
   [confidence and provenance](confidence-and-provenance.md).
3. Fills `processing`: pipeline version, arrangement, configuration digest, job ID, reference date,
   start and end times, one `components` entry per stage (component, version, model revisions and the
   image digest from `AI4E_IMAGE_DIGEST`, or `unknown`) and `stage_runs`.
4. Applies `PROV-001`. Any element without provenance or with an empty or degenerate region gives
   `outcome: rejected` with every violation listed.
5. Converts what the output names differently from the working document (`to_output`): stage codes,
   arrangement `D1`, model revisions as a list, rule messages in Greek. Leaves out `required` and
   `currency`, which only the working document has.
6. Validates the output against `ai4evidence-output.schema.0.2.0.json`. An output that does not validate
   is a stage error (exit 3, `STAGE-ERROR`): the pipeline never writes an invalid `result.json`.

## Logging

All stages and the orchestrator log JSON lines to standard error through `logs.log`. Only a fixed set of
keys is kept (`stage`, `document_id`, `job_id`, `code`, `duration_ms`, `exit_code`, `page`, `words`, …),
and every string value must look like an identifier or a code (letters, digits and `_.:/+-`, at most 80
characters); anything else is replaced by `<redacted>`. Document text and values therefore cannot reach
a log line by accident ([ADR-0011](../adr/0011-personal-data-marking.md)).

## The `stub` stage

`ai4evidence stage stub --layer <name>` writes the example of a layer from `schemas/layers/examples/`.
With `--invalid`, `--open-socket` or `--raise-with-input` it shows how the runner handles an invalid
layer, a network attempt and an exception that carries document text. It exists for tests and cannot be
used in a layout.
