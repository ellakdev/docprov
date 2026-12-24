# SPDX-License-Identifier: EUPL-1.2
"""Run one stage in a subprocess, validate the layer it writes, merge it into the working document.

The child starts with the network guard installed before any stage code is imported. A layer that
fails its schema is rejected with exit code 2 and nothing is merged.
"""

import json
import os
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ai4evidence import paths
from ai4evidence.logs import log
from ai4evidence.schemas import validate_layer
from ai4evidence.stagekit import STAGE_LAYERS
from ai4evidence.workdoc import WorkingDocument

BOOTSTRAP = (
    "import sys; import ai4evidence.netguard as g; g.install(); "
    "from ai4evidence.cli import main; sys.exit(main(sys.argv[1:]))"
)
DEFAULT_TIMEOUT = 1800


class IsolationUnavailable(RuntimeError):
    pass


@dataclass
class StageResult:
    stage: str
    exit_code: int
    stderr: str
    duration_s: float
    output: Any = None
    merged: list[str] = field(default_factory=list)


def _child_env() -> dict[str, str]:
    env = dict(os.environ)
    src = str(paths.root() / "src")
    env["PYTHONPATH"] = src + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    env.setdefault("AI4E_HOME", str(paths.root()))
    env["CUDA_VISIBLE_DEVICES"] = ""
    env.setdefault("HF_HUB_OFFLINE", "1")
    env.setdefault("TRANSFORMERS_OFFLINE", "1")
    env.setdefault("OMP_THREAD_LIMIT", "1")
    return env


def isolation_check() -> None:
    """Refuse to start when AI4E_FORBID_NETWORK=1 and the guard does not block a connection."""
    probe = (
        "import socket, sys; import ai4evidence.netguard as g; g.install()\n"
        "s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)\n"
        "try:\n    s.connect(('192.0.2.1', 9))\nexcept g.NetworkBlocked:\n    sys.exit(0)\n"
        "except OSError:\n    sys.exit(1)\nsys.exit(1)\n"
    )
    r = subprocess.run([sys.executable, "-c", probe], env=_child_env(), capture_output=True, timeout=60)
    if r.returncode != 0:
        raise IsolationUnavailable("network isolation is not in place")


def layers_for(stage: str, stage_args: list[str]) -> tuple[str, ...]:
    if stage == "stub":
        if "--layer" in stage_args:
            return (stage_args[stage_args.index("--layer") + 1],)
        return ()
    return STAGE_LAYERS[stage]


def run_stage(
    stage: str,
    workdoc: str | Path,
    artifacts: str | Path,
    config: str | Path | None,
    stage_args: list[str] | tuple[str, ...] = (),
    timeout: float | None = None,
) -> StageResult:
    stage_args = list(stage_args)
    if os.environ.get("AI4E_FORBID_NETWORK") == "1":
        isolation_check()
    wd_path = Path(workdoc)
    with tempfile.TemporaryDirectory(prefix="ai4e-stage-") as tmp:
        out = Path(tmp) / "layer.json"
        cmd = [sys.executable, "-c", BOOTSTRAP, "stage", stage, "--input", str(wd_path), "--artifacts", str(artifacts)]
        if config is not None:
            cmd += ["--config", str(config)]
        cmd += ["--output", str(out), *stage_args]
        t0 = time.monotonic()
        try:
            proc = subprocess.run(
                cmd, capture_output=True, text=True, env=_child_env(), timeout=timeout or DEFAULT_TIMEOUT
            )
            code, stderr = proc.returncode, proc.stderr
        except subprocess.TimeoutExpired as exc:
            code = 3
            stderr = exc.stderr.decode() if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        duration = time.monotonic() - t0
        output = None
        if out.exists():
            try:
                output = json.loads(out.read_text(encoding="utf-8"))
            except ValueError:
                output = None
                code = 2 if code == 0 else code
    result = StageResult(stage, code, stderr, duration, output)
    if code != 0:
        return result
    names = layers_for(stage, stage_args)
    if not names:
        return result
    contents = {names[0]: output} if len(names) == 1 else (output if isinstance(output, dict) else {})
    for name in names:
        if name not in contents or validate_layer(name, contents[name]):
            log("layer_rejected", stage=stage, layer=name, code="LAYER-INVALID")
            result.exit_code = 2
            return result
    wd = WorkingDocument.load(wd_path)
    for name in names:
        wd.merge_layer(name, contents[name])
    wd.save()
    result.merged = list(names)
    return result
