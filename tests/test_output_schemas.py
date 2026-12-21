# SPDX-License-Identifier: EUPL-1.2
"""Output 0.2.0 and problem 0.1.0 schemas: examples pass, broken documents fail."""

import copy
import json
from pathlib import Path

import jsonschema
import pytest

REPO = Path(__file__).resolve().parents[1]
OUT = REPO / "schemas" / "ai4evidence-output.schema.0.2.0.json"
PROB = REPO / "schemas" / "ai4evidence-problem.schema.0.1.0.json"
EX = REPO / "schemas" / "examples"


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
