# SPDX-License-Identifier: EUPL-1.2
"""Output 0.2.0 and problem 0.1.0 schemas: examples pass, broken documents fail, and both agree with the
reference schemas of Π1 Annex A.

`tests/fixtures/reference-schemas/` holds the reference schemas and examples as received from ΕΕΛΛΑΚ, except
that the title and description of the output schema say "Π1" without a version number."""

import copy
import json
from pathlib import Path

import jsonschema
import pytest

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "schemas" / "ai4evidence-output.schema.0.2.0.json"
PROB = REPO / "schemas" / "ai4evidence-problem.schema.0.1.0.json"
EX = REPO / "schemas" / "examples"
REF = REPO / "tests" / "fixtures" / "reference-schemas"
REF_OUT = REF / "ai4evidence-output.schema.0.2.0-draft.json"
REF_PROB = REF / "ai4evidence-problem.schema.0.1.0-draft.json"

# Optional fields the output adds to the reference schema, by object (ADR-0020)
ADDED = {
    "document": {"input_media_type"},
    "processing": {"job_id", "reference_date"},
    "provenance": {"basis"},
}


def errors(schema_path, doc):
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    return list(jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker()).iter_errors(doc))


def example(name):
    return json.loads((EX / name).read_text(encoding="utf-8"))


def test_examples_valid():
    assert not errors(OUT, example("output-complete.json"))
    assert not errors(PROB, example("problem-rejected.json"))
    assert not errors(PROB, example("problem-failed.json"))


def _break(d, path, fn):
    obj = d
    for key in path[:-1]:
        obj = obj[key]
    fn(obj, path[-1])


@pytest.mark.parametrize(
    "path,fn",
    [
        (["fields", 0, "provenance"], lambda o, k: o.pop(k)),
        (["entities", 0, "provenance", "regions"], lambda o, k: o.__setitem__(k, [])),
        (["entities", 4, "scheme"], lambda o, k: o.pop(k)),
        (["entities", 1, "confidence"], lambda o, k: o.pop(k)),
        (["fields", 0, "status"], lambda o, k: o.pop(k)),
        (["fields", 0, "standard_mapping", "mappings"], lambda o, k: o.__setitem__(k, [])),
        (["fields", 2, "standard_mapping", "reason"], lambda o, k: o.pop(k)),
        (["document", "file_name"], lambda o, k: o.__setitem__(k, "x.pdf")),
        (["tables", 0, "cells", 0, "file_name"], lambda o, k: o.__setitem__(k, "x.pdf")),
        (["processing", "status"], lambda o, k: o.__setitem__(k, "rejected")),
        (["processing", "stage_runs", 0, "outcome"], lambda o, k: o.__setitem__(k, "skipped")),
        (["entities", 0, "provenance", "regions", 0, "bbox"], lambda o, k: o.__setitem__(k, [1, 2, 3])),
    ],
)
def test_broken_output_rejected(path, fn):
    doc = copy.deepcopy(example("output-complete.json"))
    _break(doc, path, fn)
    assert errors(OUT, doc)


def test_rejected_problem_needs_violations_and_422():
    doc = example("problem-rejected.json")
    bad = copy.deepcopy(doc)
    bad.pop("violations")
    assert errors(PROB, bad)
    bad = copy.deepcopy(doc)
    bad["status"] = 500
    assert errors(PROB, bad)


def test_failed_problem_needs_known_reason_code():
    bad = copy.deepcopy(example("problem-failed.json"))
    bad["failure"]["reason_code"] = "SOMETHING-ELSE"
    assert errors(PROB, bad)


def reference_differences(doc):
    """What the reference schema reports for a document: (location, message), as ΕΕΛΛΑΚ's checker does. Added
    properties are reported one by one."""
    schema = json.loads((REF_OUT if "document_type" in doc else REF_PROB).read_text(encoding="utf-8"))
    found = set()
    for e in jsonschema.Draft202012Validator(schema).iter_errors(doc):
        path = [("[]" if isinstance(p, int) else f".{p}") for p in e.absolute_path]
        where = "provenance" if path[-1:] == [".provenance"] else "".join(path).lstrip(".")
        if e.validator == "additionalProperties":
            found |= {(where, f"added: {name}") for name in e.instance if name not in e.schema["properties"]}
        else:
            found.add((where, e.message))
    return found


VERSION_DIFFERENCE = ("schema_version", "'0.2.0-draft' was expected")
DECLARED = {(where, f"added: {name}") for where, names in ADDED.items() for name in names}


def test_output_differs_from_the_reference_only_as_declared():
    found = reference_differences(example("output-complete.json"))
    assert VERSION_DIFFERENCE in found
    assert found - {VERSION_DIFFERENCE} <= DECLARED


def test_output_without_the_added_fields_differs_only_in_version():
    doc = example("output-complete.json")

    def strip(node, where):
        if isinstance(node, list):
            for item in node:
                strip(item, f"{where}[]")
        elif isinstance(node, dict):
            for name in ADDED.get("provenance" if where.endswith("provenance") else where, ()):
                node.pop(name, None)
            for key, value in node.items():
                strip(value, f"{where}.{key}".lstrip("."))

    strip(doc, "")
    assert reference_differences(doc) == {VERSION_DIFFERENCE}


@pytest.mark.parametrize("name", ["problem-rejected.json", "problem-failed.json"])
def test_problem_reports_match_the_reference(name):
    assert reference_differences(example(name)) == set()


@pytest.mark.parametrize("name", ["example-A-accepted.json", "example-B-below-threshold.json"])
def test_reference_outputs_are_valid(name):
    doc = json.loads((REF / name).read_text(encoding="utf-8"))
    doc["schema_version"] = "0.2.0"
    assert not errors(OUT, doc)


@pytest.mark.parametrize("name", ["example-C-rejection-report.json", "example-F-failure-report.json"])
def test_reference_problem_reports_are_valid(name):
    assert not errors(PROB, json.loads((REF / name).read_text(encoding="utf-8")))


def _properties(schema, node, where="", seen=()):
    """(location, property) for every property a schema allows, following $ref."""
    while "$ref" in node:
        name = node["$ref"].rsplit("/", 1)[-1]
        if name in seen:
            return
        seen = (*seen, name)
        node = schema["$defs"][name]
    for key, value in node.get("properties", {}).items():
        yield where, key
        yield from _properties(
            schema, value, "provenance" if key == "provenance" else f"{where}.{key}".lstrip("."), seen
        )
    if isinstance(node.get("items"), dict):
        yield from _properties(schema, node["items"], f"{where}[]", seen)


@pytest.mark.parametrize(("ours", "reference", "added"), [(OUT, REF_OUT, ADDED), (PROB, REF_PROB, {})])
def test_schema_properties_are_the_reference_ones_plus_the_declared(ours, reference, added):
    a, b = (json.loads(p.read_text(encoding="utf-8")) for p in (ours, reference))
    mine, theirs = set(_properties(a, a)), set(_properties(b, b))
    declared = {(where, name) for where, names in added.items() for name in names}
    assert mine - theirs == declared
    assert theirs <= mine
