# SPDX-License-Identifier: EUPL-1.2
"""The committed schemas are what tools/build_schemas.py generates, and validate their examples."""

import json
import subprocess
import sys
from pathlib import Path

import jsonschema
import pytest

REPO = Path(__file__).resolve().parents[1]
LAYERS = sorted(p.name.split(".")[0] for p in (REPO / "schemas" / "layers").glob("*.schema.json"))


def test_schemas_are_up_to_date():
    r = subprocess.run(
        [sys.executable, str(REPO / "tools" / "build_schemas.py"), "--check"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r.returncode == 0, r.stdout


@pytest.mark.parametrize("name", LAYERS)
def test_layer_example_valid(name):
    schema = json.loads((REPO / "schemas" / "layers" / f"{name}.schema.json").read_text(encoding="utf-8"))
    example = json.loads((REPO / "schemas" / "layers" / "examples" / f"{name}.json").read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker()).validate(example)
