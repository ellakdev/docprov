<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# The working document

Stages share data through one JSON **working document** per input file. It lives only for the length of a
run, in the job's temporary directory, and is deleted with it. A stage reads the whole document, writes
only its own **layer**, and refers to elements of earlier layers by ID
([ADR-0004](../adr/0004-stage-commands-and-working-document.md)).

## Structure

```json
{
  "document_id": "<uuid>",
  "job_id": "<uuid>",
  "submission": { "reference_date": "2026-12-17", "client_reference": null },
  "processing": { "arrangement": "sequential", "config_digest": "sha256:…", "started_at": "…", "stage_runs": [ … ] },
  "layers": {
    "source": {…}, "text": {…}, "layout": {…}, "classification": {…}, "entities": {…},
    "fields_tables": {…}, "personal_data": {…}, "validation": {…}, "standards_mapping": {…}
  }
}
```

| Key | Written by | Content |
|---|---|---|
| `document_id`, `job_id` | orchestrator, at creation | UUIDs, carried into the output or problem report |
| `submission` | orchestrator, at creation | `reference_date` (default: the run date) and `client_reference` |
| `processing` | orchestrator | arrangement, configuration digest, start time and the `stage_runs` so far; read by `assembly` |
| `layers.<name>` | one stage each, through the runner | the layer content, validated against `schemas/layers/<name>.schema.json` |

The top-level keys have no schema of their own: only `WorkingDocument` (`src/ai4evidence/workdoc.py`)
creates them, and only the layers are written by stage code.

### Access

`WorkingDocument` is the only code that reads or writes the file, so the storage can change (a database,
another serialisation such as DocLang) without touching the stages:

| Method | Use |
|---|---|
| `WorkingDocument.new(path, reference_date=…, client_reference=…)` | create with new IDs and save |
| `WorkingDocument.load(path)` | read; refuses a file without `layers` or `document_id` |
| `.document_id`, `.job_id`, `.submission` | identifiers and submission data |
| `.layer(name)` | a layer's content, or `None` |
| `.merge_layer(name, content)` | set a layer (only the nine known names) |
| `.save()` | write atomically (temporary file, then rename) |

Stages do not call `merge_layer` themselves. They return their layer, the stage command writes it to
`--output`, and the runner validates it and merges it into the working document. A stage process
therefore never modifies the working document it reads.

## Layers

| Layer | Written by | Holds | Read by |
|---|---|---|---|
| `source` | `intake` | digest, media types, size, encryption flag, page sizes and rotation | `text`, `assembly` |
| `text` | `text` | per page: text source, quality signals, language, NFC text, words, lines, blocks | `classification`, `entities`, `fields`, `personal_data`, `assembly` |
| `layout` | `text` | tables with cell boxes and the IDs of the words in each cell | `fields` |
| `classification` | `classification` | type code, confidence, status, alternatives, pages, provenance | `fields`, `rules`, `mapping`, `assembly` |
| `entities` | `entities` | entities with type, scheme, text, normalised value, confidence, status, provenance | `fields`, `personal_data`, `mapping`, `assembly` |
| `fields_tables` | `fields` | the template's fields and the tables, in output form | `personal_data`, `rules`, `mapping`, `assembly` |
| `personal_data` | `personal_data` | marks: category, special-category flag, targets, confidence, status, provenance | `assembly` |
| `validation` | `rules` | the reference date and one result per rule | `assembly` |
| `standards_mapping` | `mapping` | the document type's mapping and one entry per field and entity | `assembly` |

Field names in the layers are the names used in the output ([output schema](output-schema.md)), except for
the few that the assembly stage converts ([pipeline.md](pipeline.md#the-stages)), so the
assembly stage builds the output without renaming anything. The layer schemas and the output schema are
generated from one set of shared definitions by `tools/build_schemas.py`; `make lint` fails if a
committed schema differs from what the tool generates.

The tables below are generated from the layer schemas. A type in backticks, such as `uuid`, `bbox` or
`provenance`, is a shared definition, described under
[shared definitions](output-schema.md#shared-definitions) in the output schema page.

Every layer may carry `meta`, which records who wrote it. The assembly stage copies it into
`processing.components` in the output:

<!-- schema-table: schemas/layers/text.schema.json#/$defs/component_info -->
| Field | Type | Required | Constraints and notes |
|---|---|---|---|
| `stage` | enum: `"intake"`, `"text"`, `"classification"`, `"entities"`, `"fields"`, `"personal_data"`, `"rules"`, `"mapping"`, `"assembly"`, `"stub"` | yes |  |
| `component` | string | yes | minLength 1 |
| `version` | string | yes | minLength 1 |
| `model_revisions` | object | no |  |

No other properties are allowed.
<!-- /schema-table -->

### `source`

<!-- schema-table: schemas/layers/source.schema.json# -->
| Field | Type | Required | Constraints and notes |
|---|---|---|---|
| `document_id` | `uuid` | yes |  |
| `digest` | `digest` | yes |  |
| `media_type` | enum: `"application/pdf"` | yes |  |
| `input_media_type` | enum: `"application/pdf"`, `"image/jpeg"`, `"image/png"`, `"image/tiff"` | no |  |
| `size_bytes` | integer | no | minimum 0 |
| `encrypted` | boolean | no |  |
| `page_count` | integer | yes | minimum 1 |
| `pages` | array of object | yes | minItems 1 |
| `meta` | `component_info` | no |  |

No other properties are allowed.
<!-- /schema-table -->

### `text`

<!-- schema-table: schemas/layers/text.schema.json# -->
| Field | Type | Required | Constraints and notes |
|---|---|---|---|
| `pages` | array of object | yes | minItems 1 |
| `meta` | `component_info` | no |  |

No other properties are allowed.
<!-- /schema-table -->

A page (`pages[]`):

<!-- schema-table: schemas/layers/text.schema.json#/properties/pages/items -->
| Field | Type | Required | Constraints and notes |
|---|---|---|---|
| `page` | integer | yes | minimum 1 |
| `width` | number | yes | exclusiveMinimum 0 |
| `height` | number | yes | exclusiveMinimum 0 |
| `text_source` | enum: `"embedded"`, `"ocr"` | yes |  |
| `ocr_confidence` | number or null | yes | minimum 0; maximum 1 |
| `quality` | object | yes |  |
| `language` | string or null | yes | pattern "^[a-z]{2,3}(-[A-Za-z0-9]+)*$" |
| `rotation` | enum: `0`, `90`, `180`, `270` | no |  |
| `text` | string | no | NFC page text; word spans index into it |
| `words` | array of object | yes |  |
| `lines` | array of object | yes |  |
| `blocks` | array of object | yes |  |

No other properties are allowed.
<!-- /schema-table -->

A word (`pages[].words[]`); `span` is `{start, end}`, the word's code-point offsets in the page `text`:

<!-- schema-table: schemas/layers/text.schema.json#/properties/pages/items/properties/words/items -->
| Field | Type | Required | Constraints and notes |
|---|---|---|---|
| `id` | `element_id` | yes |  |
| `text` | string | yes | minLength 1 |
| `bbox` | `bbox` | yes |  |
| `confidence` | number or null | yes | minimum 0; maximum 1 |
| `span` | object | no |  |
| `line` | `element_id` | no |  |

No other properties are allowed.
<!-- /schema-table -->

A line (`pages[].lines[]`):

<!-- schema-table: schemas/layers/text.schema.json#/properties/pages/items/properties/lines/items -->
| Field | Type | Required | Constraints and notes |
|---|---|---|---|
| `id` | `element_id` | yes |  |
| `bbox` | `bbox` | yes |  |
| `word_ids` | array of `element_id` | yes |  |
| `block` | `element_id` | no |  |

No other properties are allowed.
<!-- /schema-table -->

A block (`pages[].blocks[]`):

<!-- schema-table: schemas/layers/text.schema.json#/properties/pages/items/properties/blocks/items -->
| Field | Type | Required | Constraints and notes |
|---|---|---|---|
| `id` | `element_id` | yes |  |
| `bbox` | `bbox` | yes |  |
| `line_ids` | array of `element_id` | yes |  |

No other properties are allowed.
<!-- /schema-table -->

### `layout`

<!-- schema-table: schemas/layers/layout.schema.json# -->
| Field | Type | Required | Constraints and notes |
|---|---|---|---|
| `tables` | array of object | yes |  |
| `meta` | `component_info` | no |  |

No other properties are allowed.
<!-- /schema-table -->

A table (`tables[]`):

<!-- schema-table: schemas/layers/layout.schema.json#/properties/tables/items -->
| Field | Type | Required | Constraints and notes |
|---|---|---|---|
| `id` | `element_id` | yes |  |
| `page` | integer | yes | minimum 1 |
| `bbox` | `bbox` | yes |  |
| `row_count` | integer | yes | minimum 0 |
| `column_count` | integer | yes | minimum 0 |
| `cells` | array of object | yes |  |
| `component` | string | no |  |

No other properties are allowed.
<!-- /schema-table -->

A cell (`tables[].cells[]`):

<!-- schema-table: schemas/layers/layout.schema.json#/properties/tables/items/properties/cells/items -->
| Field | Type | Required | Constraints and notes |
|---|---|---|---|
| `row` | integer | yes | minimum 0 |
| `column` | integer | yes | minimum 0 |
| `row_span` | integer | yes | minimum 1 |
| `column_span` | integer | yes | minimum 1 |
| `is_header` | boolean | yes |  |
| `bbox` | `bbox` | yes |  |
| `text` | string | yes |  |
| `word_ids` | array of `element_id` | yes |  |

No other properties are allowed.
<!-- /schema-table -->

### `classification`

<!-- schema-table: schemas/layers/classification.schema.json# -->
| Field | Type | Required | Constraints and notes |
|---|---|---|---|
| `code` | string | yes | maxLength 64; pattern "^[a-z][a-z0-9_]*$" |
| `confidence` | `confidence` | yes |  |
| `status` | `status` | no |  |
| `alternatives` | array of object | yes | maxItems 3 |
| `pages` | array of integer | yes | items minimum 1 |
| `provenance` | `provenance` | yes |  |
| `meta` | `component_info` | no |  |

No other properties are allowed.
<!-- /schema-table -->

In the layer, `status` is absent when the code is `unknown`; the assembly stage sets it to
`below_threshold` in the output.

### `entities`

<!-- schema-table: schemas/layers/entities.schema.json# -->
| Field | Type | Required | Constraints and notes |
|---|---|---|---|
| `entities` | array of `entity` | yes |  |
| `meta` | `component_info` | no |  |

No other properties are allowed.
<!-- /schema-table -->

The `entity` items have the same shape as in the output; see [output schema](output-schema.md#entities).

### `fields_tables`

<!-- schema-table: schemas/layers/fields_tables.schema.json# -->
| Field | Type | Required | Constraints and notes |
|---|---|---|---|
| `document_type` | string | yes | maxLength 64; pattern "^[a-z][a-z0-9_]*$" |
| `fields` | array of `field` | yes |  |
| `tables` | array of `table` | yes |  |
| `meta` | `component_info` | no |  |

No other properties are allowed.
<!-- /schema-table -->

`fields` and `tables` items have the output's shape; see [output schema](output-schema.md#fields).

### `personal_data`

<!-- schema-table: schemas/layers/personal_data.schema.json# -->
| Field | Type | Required | Constraints and notes |
|---|---|---|---|
| `marks` | array of `personal_data_mark` | yes |  |
| `meta` | `component_info` | no |  |

No other properties are allowed.
<!-- /schema-table -->

### `validation`

<!-- schema-table: schemas/layers/validation.schema.json# -->
| Field | Type | Required | Constraints and notes |
|---|---|---|---|
| `reference_date` | string | no | format "date" |
| `results` | array of `validation_result` | yes |  |
| `meta` | `component_info` | no |  |

No other properties are allowed.
<!-- /schema-table -->

### `standards_mapping`

<!-- schema-table: schemas/layers/standards_mapping.schema.json# -->
| Field | Type | Required | Constraints and notes |
|---|---|---|---|
| `document_type` | `standard_mapping` | yes |  |
| `elements` | array of object | yes |  |
| `meta` | `component_info` | no |  |

No other properties are allowed.
<!-- /schema-table -->

An element entry (`elements[]`):

<!-- schema-table: schemas/layers/standards_mapping.schema.json#/properties/elements/items -->
| Field | Type | Required | Constraints and notes |
|---|---|---|---|
| `element_ref` | `element_id` | yes |  |
| `name` | string | no |  |
| `standard_mapping` | `standard_mapping` | yes |  |

No other properties are allowed.
<!-- /schema-table -->

Each layer has a minimal valid example in `schemas/layers/examples/<layer>.json`, used by the `stub` stage
and the tests.

## Coordinates, text and identifiers

These conventions hold in every layer and in the output
([ADR-0008](../adr/0008-coordinates-text-and-ids.md)):

- **Boxes** are `[x0, y0, x1, y1]` in PDF points (1/72 inch), origin at the **top-left** of the displayed
  page (after the PDF's rotation), `x0 < x1`, `y0 < y1`, rounded to two decimals. Pages are numbered from 1.
  OCR pixel boxes are converted to points once, in the `text` stage (`72 / dpi`); Docling boxes are
  converted from its bottom-left origin there too.
- **Text** is Unicode NFC. Character offsets (`span`, `text_span`) count code points in the page's `text`
  string of the `text` layer.
- **Normalised values**: dates ISO 8601 (`2026-12-17`), amounts as decimal strings with an ISO 4217
  `currency`, identifiers without separators.
- **IDs**: `document_id` and `job_id` are UUIDs. Element IDs are short strings unique within one output,
  stable for the same input and configuration:

| Element | ID pattern | Example |
|---|---|---|
| word, line, block (text layer only) | `w<page>-<n>`, `l<page>-<n>`, `b<page>-<n>` | `w1-42` |
| layout table (layout layer only) | `t<n>` | `t1` |
| entity | `e-<n>`, in reading order | `e-5` |
| field | `f-<field name>`, non-alphanumerics as `-` | `f-tax-id`, `f-representatives-0-name` |
| table, cell | `t-<n>`, `t-<n>-c<row>-<column>` | `t-1-c0-2` |
| personal-data mark | `pd-<n>` | `pd-1` |

- **No file names.** The received file is stored as `<artifacts>/input` and its name is never recorded.

## Running one stage by hand

Any stage can be run alone over a saved working document, which is how stages are tested and debugged:

```sh
ai4evidence stage entities --input wd.json --artifacts <dir with "input"> \
  --config config/stages/entities.yaml --output entities.json
```

`tests/fixtures/workdocs/` holds working documents and artifacts built from synthetic documents
(`tools/make_workdoc_fixtures.py`) for this purpose.
