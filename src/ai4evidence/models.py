# SPDX-License-Identifier: EUPL-1.2
"""Locating pinned model files. Stages never download: they read files listed in models.lock."""

import os
from functools import cache
from pathlib import Path
from typing import Any

import yaml

from ai4evidence import paths


def default_store() -> Path:
    env = os.environ.get("AI4E_MODELS")
    if env:
        return Path(env)
    base = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    return base / "ai4evidence" / "models"


def store(artifacts: Path | None = None) -> Path:
    """`<artifacts>/models` when the orchestrator provides it, else the default store."""
    if artifacts is not None and (artifacts / "models").is_dir():
        return artifacts / "models"
    return default_store()


@cache
def lock() -> dict[str, Any]:
    p = paths.root() / "models.lock"
    if not p.exists():
        return {"models": []}
    data: dict[str, Any] = yaml.safe_load(p.read_text(encoding="utf-8")) or {"models": []}
    return data


def entry(name: str) -> dict[str, Any]:
    for m in lock()["models"]:
        if m["name"] == name:
            return dict(m)
    raise KeyError(name)


def revision(name: str) -> str:
    m = entry(name)
    return f"{m['revision']}"


def path(name: str, artifacts: Path | None = None) -> Path:
    """Directory holding the files of model `name`."""
    m = entry(name)
    return store(artifacts) / m["dir"]
