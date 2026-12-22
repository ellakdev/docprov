# SPDX-License-Identifier: EUPL-1.2
"""Where the bundled schemas and configuration live."""

import os
from pathlib import Path


def root() -> Path:
    """Project root: `AI4E_HOME` if set, else the source tree this package sits in."""
    env = os.environ.get("AI4E_HOME")
    return Path(env) if env else Path(__file__).resolve().parents[2]


def package_file(relative: Path) -> Path | None:
    """A source-tree path (`src/ai4evidence/...`) as a file of the installed package, if it is there.

    A release image installs the package without its source tree, so files the configuration names by
    their place in the repository are found inside the package instead.
    """
    if relative.parts[:2] != ("src", "ai4evidence"):
        return None
    candidate = Path(__file__).resolve().parent.joinpath(*relative.parts[2:])
    return candidate if candidate.is_file() else None


def schemas_dir() -> Path:
    return root() / "schemas"


def config_dir() -> Path:
    return root() / "config"


def layer_schema(name: str) -> Path:
    return schemas_dir() / "layers" / f"{name}.schema.json"
