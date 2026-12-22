<!-- SPDX-License-Identifier: CC-BY-4.0 -->
# Extending AI4Evidence

This page lists the usual extensions, the files each one touches and the checks that must pass. Most
extensions are configuration only ([configuration.md](configuration.md)); adding a kind of rule check, a
recogniser or a stage is a code change.

All work follows [CONTRIBUTING.md](../../CONTRIBUTING.md): one-line Conventional Commit messages, DCO
sign-off, SPDX headers on every new file, synthetic test data only
([ADR-0013](../adr/0013-test-data.md)).

## Tests that must pass

| Command | When | What it checks |
|---|---|---|
| `make check` | Always | Lint, REUSE, generated schemas up to date, mypy, licences, commit messages, no real identifiers, unit and pipeline tests (`tests/`) |
| `make fixtures` | After changing the synthetic generator | The synthetic set builds, boxes and identifiers verify, sources and lock match |
| `make train-classifier` | After adding a document type or changing classifier inputs | Retrains the classifier on the dev split and records its SHA-256 |
| `make eval` | After changing classification, entities, fields or templates | Classification accuracy and per-field exact match on the test split (`reports/eval.json`) |
| `make cases` | After any change to behaviour | The four reference cases against `fixtures/reference/expected/`, and the test split end to end |
| `make verify-host` | Before a release (Docker host) | Image builds, runs offline, reproduces from a fresh clone |

`make fixtures`, `make train-classifier`, `make eval` and `make cases` read the synthetic set from
`FIXTURES_OUT` (see [../INSTALL.md](../INSTALL.md)).

## Add a document type

1. **Synthetic documents.** Add a generator for the type in `fixtures/generator/ai4e_fixtures/`
   (`templates.py` renders the document, `build.py` registers the type and its expected values), then
   run `make fixtures-lock` and review the manifest diff. The classifier and the evaluation can only
   learn and measure what the synthetic set contains.
2. **Type.** Add the code, a bilingual label and the template path to `config/document_types.yaml`.
3. **Template.** Write `config/templates/<code>.yaml` (next section).
4. **Classifier.** Run `make train-classifier`. It trains on every type in `document_types.yaml`
   plus the catch-all `_other` class (unrelated documents), writes
   `src/ai4evidence/resources/doc-type-classifier.json` and updates `model.sha256` in
   `config/stages/classification.yaml`.
5. **Thresholds, rules, mapping.** Add the type to `applies_to` of the rules that concern it, and, if
   needed, a per-type threshold or a mapping entry.
6. **Checks.** `make eval` (the new type's accuracy and fields), `make cases`, `make check`.

## Add or change a field template

Edit `config/templates/<type>.yaml` (keys in [configuration.md](configuration.md#field-templates)). Raise
the template `version`: it is recorded in the output. For each field:

- give Greek and English `labels` as printed on the document;
- name an `entity` type (and scheme) when the value is an identifier, date, amount, person,
  organisation or place, so the value is linked to an entity and inherits its check-digit result;
- set `required` if the field must be present; `R-REQUIRED-FIELDS` checks it;
- if the field is personal data in a person context, add its name to `person_fields` in
  `config/personal_data.yaml`;
- if it should map to a vocabulary term, add a mapping (below).

Then run `make eval` and `make cases`. A new field that should appear in the evaluation also needs its
expected value from the synthetic generator.

## Add a rule

If the existing checks suffice (`required`, `pattern`, `check_digit`, `date_order`, `date_within`,
`equals`), add the rule to `config/rules.yaml`; it is validated against `schemas/rules.schema.json` at
the start of the rules stage. Give it a new `rule_id`, a `version`, a `kind`, `applies_to`, `inputs`,
`severity` and a bilingual `message` that does not contain any value.

A new kind of check is a code change:

1. add the check to the closed set in `src/ai4evidence/stages/rules.py`;
2. add its parameters to `schemas/rules.schema.json` (maintained by hand);
3. add unit tests in `tests/test_pd_rules_mapping.py` for pass, fail and inconclusive.

## Add a vocabulary mapping

1. If the vocabulary is new, add it to `config/vocabularies.yaml` with its version, namespace, source
   and licence. Use a version you have checked against the published release; otherwise leave mappings
   to it `pending`.
2. Add the entry to `config/mapping.yaml` under `fields` (by field name, `[]` for repeating groups),
   `entities` (by type) or `document_types`, with a SKOS `match_type` and a new `mapping_ref`.
3. Add a row with the same `mapping_id` to `config/mapping.sssom.tsv`: subject, predicate, object,
   justification, author, date and a comment that explains the choice.
4. `make check` runs `test_sssom_rows_match_mapping_refs` and the mapping status tests.

To record that no term fits, use `status: no_match` with a `reason`, rather than leaving the default.

## Add an entity recogniser or identifier scheme

Entity recognisers are code in `src/ai4evidence/stages/entities.py` with their labels and tiers in
`config/stages/entities.yaml`. A new identifier scheme also needs:

- the scheme in `SCHEMES` in `tools/build_schemas.py`, then `python tools/build_schemas.py` to
  regenerate the schemas (see [Changing a schema](#changing-a-schema));
- a check-digit function if the scheme has one (python-stdnum where available);
- a label list under `context_labels`;
- synthetic documents that contain it, and unit tests.

## Add a stage

The stage contract is described in [pipeline.md](pipeline.md#the-stage-contract) and the layers in
[working-document.md](working-document.md). To add a stage:

1. Write `src/ai4evidence/stages/<name>.py` with `STAGE`, `REQUIRES` (input layers), `COMPONENT` and
   `run(ctx) -> dict`, and optionally `check_config(config, path)`. Use `stagekit.Context` to read layers
   and configuration; raise `ContractError` for contract errors (exit 2).
2. Register it in `STAGE_MODULES` and `STAGE_LAYERS` (`src/ai4evidence/stagekit.py`) and in `STAGES`
   (`src/ai4evidence/cli.py`).
3. If it writes a new layer: add the layer name to `LAYERS` in `src/ai4evidence/workdoc.py`, define its
   schema in `tools/build_schemas.py` and regenerate.
4. Add `config/stages/<name>.yaml` and an entry in `config/pipeline.yaml` with `after:` listing the
   stages whose layers it reads. The orchestrator refuses a layout in which a stage runs before its
   inputs exist.
5. If its elements reach the output, extend the assembly stage and the output schema, and make sure
   every element carries provenance: PROV-001 rejects the document otherwise.
6. Add unit tests with hand-made working documents (`tests/fixtures/workdocs/`) and run
   `ai4evidence stage <name>` by hand (see [working-document.md](working-document.md#running-one-stage-by-hand)).

The stage must also be added to `STAGES` in `tools/build_schemas.py`, which gives it a code (`S0` to `S8`
today) in the output and problem schemas. That is a schema change.

To replace a component inside an existing stage (for example a different OCR engine), keep the stage's
layer schema and contract; record the new component name and model revisions in the stage's `meta` so
they appear in `processing.components`.

## Changing a schema

All JSON schemas in `schemas/` except `rules.schema.json` are generated by `tools/build_schemas.py`
from one set of shared definitions:

```sh
python tools/build_schemas.py           # write the schemas
python tools/build_schemas.py --check   # what make lint runs: fail if a committed schema differs
```

- Never edit a generated schema by hand; `make lint` fails if the file differs from the generator.
- A change to the output or problem schema changes the contract with consumers. Raise the version
  (`OUTPUT_VERSION`, `PROBLEM_VERSION`), which renames the file and its `$id`, update
  `schemas/examples/` and add the change to [output-schema.md](output-schema.md#changes-from-the-earlier-drafts).
- `tests/test_schemas_built.py` and `tests/test_output_schemas.py` check that the schemas are current
  and that the examples validate.
