# SPDX-License-Identifier: EUPL-1.2
"""Where the bundled schemas and configuration live."""

import os
from pathlib import Path


def root() -> Path:
    """Project root: `AI4E_HOME` if set, else the source tree this package sits in."""
    env = os.environ.get("AI4E_HOME")
    return Path(env) if env else Path(__file__).resolve().parents[2]


def schemas_dir() -> Path:
    return root() / "schemas"


def config_dir() -> Path:
    return root() / "config"


def layer_schema(name: str) -> Path:
    return schemas_dir() / "layers" / f"{name}.schema.json"
