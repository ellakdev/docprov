# SPDX-License-Identifier: EUPL-1.2
"""What every stage command shares: argument handling, input checks, exit codes, logging.

A stage module defines:
    STAGE      stage name (a key of MODULES) or "stub"
    REQUIRES   layers that must be present (and valid) in the working document
    COMPONENT  component name recorded in provenance and in the output
    run(ctx) -> dict   the content written to --output
    check_config(config, path)   optional: raise ContractError before the working document is read

Exit codes: 0 success; 2 the input breaks the contract; 3 processing error.
Raise ContractError for 2 and StageFailure for a 3 that still writes an output (e.g. intake failures).
"""

import argparse
import importlib
import json
import os
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from ai4evidence import netguard
from ai4evidence.logs import isolate_output, log
from ai4evidence.workdoc import WorkingDocument

STAGE_MODULES = {
    "intake": "ai4evidence.stages.intake",
    "text": "ai4evidence.stages.text",
    "classification": "ai4evidence.stages.classification",
    "entities": "ai4evidence.stages.entities",
    "fields": "ai4evidence.stages.fields",
    "personal_data": "ai4evidence.stages.personal_data",
    "rules": "ai4evidence.stages.rules",
    "mapping": "ai4evidence.stages.mapping",
    "assembly": "ai4evidence.stages.assembly",
    "stub": "ai4evidence.stages.stub",
}
STAGE_LAYERS: dict[str, tuple[str, ...]] = {
    "intake": ("source",),
    "text": ("text", "layout"),
    "classification": ("classification",),
    "entities": ("entities",),
    "fields": ("fields_tables",),
    "personal_data": ("personal_data",),
    "rules": ("validation",),
    "mapping": ("standards_mapping",),
    "assembly": (),
}

# Stage codes in the output and the problem report: S0 (intake) to S8 (assembly)
STAGE_CODES = {name: f"S{i}" for i, name in enumerate(STAGE_LAYERS)}


class ContractError(Exception):
    """The input breaks the stage contract (exit 2)."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class StageFailure(Exception):
    """A processing failure that still writes an output, e.g. a reason code (exit 3)."""

    def __init__(self, code: str, output: dict[str, Any]):
        super().__init__(code)
        self.code = code
        self.output = output


@dataclass
class Context:
    stage: str
    wd: WorkingDocument
    artifacts: Path
    config: dict[str, Any]
    config_path: Path | None
    output: Path
    args: list[str] = field(default_factory=list)

    def layer(self, name: str) -> Any:
        return self.wd.layer(name)

    def input_file(self) -> Path:
        return self.artifacts / "input"


def load_config(path: str | None) -> tuple[dict[str, Any], Path | None]:
    if not path:
        return {}, None
    p = Path(path)
    if not p.exists():
        raise ContractError("CONFIG-MISSING")
    data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        raise ContractError("CONFIG-INVALID")
    return data, p


def check_layers(wd: WorkingDocument, required: tuple[str, ...]) -> None:
    from ai4evidence.schemas import validate_layer

    for name in required:
        content = wd.layer(name)
        if content is None:
            raise ContractError("LAYER-MISSING")
        if validate_layer(name, content):
            raise ContractError("LAYER-INVALID")


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def resolve_run(stage: str, module: Any) -> Callable[[Context], dict[str, Any]]:
    """The stage's run function, or a test double when test hooks are enabled."""
    hook = os.environ.get(f"AI4E_STAGE_OVERRIDE_{stage.upper()}")
    if hook and os.environ.get("AI4E_TEST_HOOKS") == "1":
        mod_name, _, attr = hook.partition(":")
        return getattr(importlib.import_module(mod_name), attr or "stage")
    return module.run


def main(stage: str, argv: list[str]) -> int:
    netguard.install()
    if os.environ.get("AI4E_DEBUG") != "1":
        isolate_output()
    parser = argparse.ArgumentParser(prog=f"ai4evidence stage {stage}", add_help=False)
    parser.add_argument("--input", required=True)
    parser.add_argument("--artifacts", required=True)
    parser.add_argument("--config")
    parser.add_argument("--output", required=True)
    ns, rest = parser.parse_known_args(argv)
    t0 = time.monotonic()
    doc_id = None
    try:
        module = importlib.import_module(STAGE_MODULES[stage])
        config, cfg_path = load_config(ns.config)
        checker = getattr(module, "check_config", None)
        if checker is not None:  # refuse a bad configuration before the document is read
            checker(config, cfg_path)
        try:
            wd = WorkingDocument.load(ns.input)
        except OSError, ValueError:
            raise ContractError("WORKDOC-INVALID") from None
        doc_id = wd.document_id
        log("stage_start", stage=stage, document_id=doc_id, job_id=wd.job_id)
        artifacts = Path(ns.artifacts)
        if not artifacts.is_dir():
            raise ContractError("ARTIFACTS-MISSING")
        check_layers(wd, tuple(getattr(module, "REQUIRES", ())))
        ctx = Context(stage, wd, artifacts, config, cfg_path, Path(ns.output), rest)
        result = resolve_run(stage, module)(ctx)
        write_json(Path(ns.output), result)
    except ContractError as exc:
        log(
            "stage_end",
            stage=stage,
            document_id=doc_id,
            exit_code=2,
            code=exc.code,
            duration_ms=int((time.monotonic() - t0) * 1000),
        )
        return 2
    except StageFailure as exc:
        write_json(Path(ns.output), exc.output)
        log(
            "stage_end",
            stage=stage,
            document_id=doc_id,
            exit_code=3,
            code=exc.code,
            duration_ms=int((time.monotonic() - t0) * 1000),
        )
        return 3
    except Exception as exc:  # noqa: BLE001 - never print messages: they may carry document text
        log(
            "stage_end",
            stage=stage,
            document_id=doc_id,
            exit_code=3,
            code="STAGE-ERROR",
            exception=type(exc).__name__,
            duration_ms=int((time.monotonic() - t0) * 1000),
        )
        if os.environ.get("AI4E_DEBUG") == "1":
            raise
        return 3
    log("stage_end", stage=stage, document_id=doc_id, exit_code=0, duration_ms=int((time.monotonic() - t0) * 1000))
    return 0
