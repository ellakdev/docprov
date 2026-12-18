# SPDX-License-Identifier: EUPL-1.2
"""Loading and applying the bundled JSON Schemas."""

import json
from functools import cache
from pathlib import Path
from typing import Any

import jsonschema

from ai4evidence import paths


@cache
def _validator(path: str) -> jsonschema.Draft202012Validator:
    schema = json.loads(Path(path).read_text(encoding="utf-8"))
    return jsonschema.Draft202012Validator(schema, format_checker=jsonschema.FormatChecker())


def validator(path: Path) -> jsonschema.Draft202012Validator:
    return _validator(str(path))


def errors(path: Path, instance: Any) -> list[jsonschema.ValidationError]:
    return sorted(validator(path).iter_errors(instance), key=lambda e: list(e.absolute_path))


def validate_layer(name: str, content: Any) -> list[jsonschema.ValidationError]:
    return errors(paths.layer_schema(name), content)


def validate_file(name: str, instance: Any) -> list[jsonschema.ValidationError]:
    """Errors of `instance` against a top-level schema in `schemas/` (e.g. the output schema)."""
    return errors(paths.schemas_dir() / name, instance)
