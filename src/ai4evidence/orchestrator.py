# SPDX-License-Identifier: EUPL-1.2
"""`ai4evidence run`: run the stage graph of a layout on one file and write `result.json` or
`problem.json`.

The layout (`<config>/pipeline.yaml`) is checked before any document is touched: every stage must be
known and find each input layer produced by a stage that precedes it on every path; otherwise exit 6.
Job states: queued → running → complete | rejected | failed. Exit codes: 0 complete, 4 rejected,
5 failed, 6 configuration error.
"""

import ast
import datetime as dt
import hashlib
import importlib.util
import json
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import yaml

from ai4evidence import paths, problem, provenance, runner
from ai4evidence.logs import log
from ai4evidence.stagekit import STAGE_LAYERS, STAGE_MODULES
from ai4evidence.thresholds import Thresholds
from ai4evidence.workdoc import WorkingDocument

EXIT = {"complete": 0, "rejected": 4, "failed": 5}
EXIT_CONFIG = 6


class LayoutError(Exception):
    pass


def _requires(stage: str) -> tuple[str, ...]:
    """A stage module's REQUIRES, read from its source (no import of heavy dependencies)."""
    spec = importlib.util.find_spec(STAGE_MODULES[stage])
    if spec is None or spec.origin is None:
        raise LayoutError("stage module missing")
    tree = ast.parse(Path(spec.origin).read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign):
            targets, value = node.targets, node.value
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets, value = [node.target], node.value
        else:
            continue
        if any(isinstance(t, ast.Name) and t.id == "REQUIRES" for t in targets):
            if isinstance(value, ast.Name) and value.id == "LAYERS":
                from ai4evidence.workdoc import LAYERS

                return LAYERS
            return tuple(ast.literal_eval(value))
    return ()


def load_layout(path: Path) -> tuple[str, list[str]]:
    """(arrangement, stages in execution order); raises LayoutError."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as exc:
        raise LayoutError("layout unreadable") from exc
    nodes = data.get("stages") or []
    after: dict[str, list[str]] = {}
    for n in nodes:
        sid = n.get("id")
        if sid not in STAGE_MODULES or sid == "stub" or sid in after:
            raise LayoutError(f"unknown or repeated stage {sid!r}")
        after[sid] = list(n.get("after") or [])
    for sid, deps in after.items():
        if any(d not in after for d in deps):
            raise LayoutError(f"stage {sid} depends on an unknown stage")
    order: list[str] = []
    pending = dict(after)
    while pending:
        ready = [s for s, deps in pending.items() if all(d in order for d in deps)]
        if not ready:
            raise LayoutError("cycle in layout")
        for s in ready:  # file order among ready stages
            order.append(s)
            del pending[s]

    ancestors: dict[str, set[str]] = {}
    for s in order:
        anc: set[str] = set()
        for d in after[s]:
            anc |= {d, *ancestors[d]}
        ancestors[s] = anc
    for s in order:
        produced = {layer for a in ancestors[s] for layer in STAGE_LAYERS.get(a, ())}
        missing = [layer for layer in _requires(s) if layer not in produced]
        if missing:
            raise LayoutError(f"stage {s} misses input layers {missing}")
    return str(data.get("arrangement", "sequential")), order


def config_digest(cfg_dir: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(q for q in cfg_dir.rglob("*") if q.is_file()):
        h.update(p.relative_to(cfg_dir).as_posix().encode("utf-8") + b"\0")
        h.update(hashlib.sha256(p.read_bytes()).digest())
    return f"sha256:{h.hexdigest()}"


def _write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    tmp.replace(path)


def run(
    file: str,
    out: str,
    *,
    client_reference: str | None = None,
    reference_date: str | None = None,
    config: str | None = None,
) -> int:
    cfg_dir = Path(config) if config else paths.config_dir()
    try:
        arrangement, order = load_layout(cfg_dir / "pipeline.yaml")
    except LayoutError as exc:
        log("job_refused", code="CONFIG-INVALID", exit_code=EXIT_CONFIG)
        print(f"configuration error: {exc}", flush=True, file=sys.stderr)
        return EXIT_CONFIG
    if reference_date:
        try:
            dt.date.fromisoformat(reference_date)
        except ValueError:
            log("job_refused", code="REFERENCE-DATE-INVALID", exit_code=EXIT_CONFIG)
            return EXIT_CONFIG
    out_dir = Path(out)
    out_dir.mkdir(parents=True, exist_ok=True)
    for name in ("result.json", "problem.json"):
        (out_dir / name).unlink(missing_ok=True)

    with tempfile.TemporaryDirectory(prefix="ai4e-job-") as tmp:
        work = Path(tmp)
        artifacts = work / "artifacts"
        artifacts.mkdir()
        shutil.copyfile(file, artifacts / "input")
        wd_path = work / "workdoc.json"
        wd = WorkingDocument.new(
            wd_path, reference_date=reference_date or dt.date.today().isoformat(), client_reference=client_reference
        )
        cfg_digest = config_digest(cfg_dir)
        ids: dict[str, Any] = {
            "document_id": wd.document_id,
            "job_id": wd.job_id,
            "client_reference": client_reference,
            "config_digest": cfg_digest,
        }
        log("job_state", job_id=wd.job_id, document_id=wd.document_id, status="queued")
        wd.data["processing"] = {
            "arrangement": arrangement,
            "config_digest": cfg_digest,
            "started_at": problem.now(),
            "stage_runs": [],
        }
        wd.save()
        log("job_state", job_id=wd.job_id, status="running")
        state, doc = "failed", None
        for stage in order:
            t0 = time.monotonic()
            res = runner.run_stage(stage, wd_path, artifacts, cfg_dir / "stages" / f"{stage}.yaml")
            wd = WorkingDocument.load(wd_path)
            src = wd.layer("source")
            if src:
                ids["digest"] = src["digest"]
            # durations go to the log only: the output stays identical between runs of the same input
            log("stage_run", stage=stage, exit_code=res.exit_code, duration_ms=int((time.monotonic() - t0) * 1000))
            if res.exit_code == 0 and stage != "assembly":
                wd.data["processing"]["stage_runs"].append({"stage": stage, "outcome": "executed"})
                wd.save()
                continue
            if stage == "assembly" and res.exit_code == 0 and isinstance(res.output, dict):
                if res.output.get("outcome") == "complete":
                    state, doc = "complete", res.output["result"]
                    for section in Thresholds.load(cfg_dir).missing():
                        log("threshold_default", job_id=wd.job_id, code="THRESHOLD-DEFAULT", layer=section)
                elif res.output.get("outcome") == "rejected":
                    state, doc = "rejected", res.output["problem"]
                else:
                    doc = problem.failed(ids, stage, "STAGE-ERROR")
                break
            # a stage did not finish cleanly
            out_data = res.output if isinstance(res.output, dict) else {}
            if stage == "intake" and "failure" in out_data:
                ids.setdefault("digest", out_data["failure"].get("digest"))
                doc = problem.failed(ids, stage, out_data["failure"].get("reason_code", "STAGE-ERROR"))
                break
            if res.exit_code == 2 and out_data:
                meta = out_data.get("meta") or {}
                versions = {stage: (meta.get("component", "unknown"), meta.get("version", "unknown"))}
                bad = provenance.violations(_as_output(stage, out_data), stage, versions)
                if bad:
                    state, doc = "rejected", problem.rejected(ids, bad)
                    break
            doc = problem.failed(ids, stage, "STAGE-ERROR")
            break
        if doc is None:
            doc = problem.failed(ids, order[-1] if order else "intake", "STAGE-ERROR")
    _write(out_dir / ("result.json" if state == "complete" else "problem.json"), doc)
    log("job_state", job_id=ids["job_id"], status=state, exit_code=EXIT[state])
    return EXIT[state]


def _as_output(stage: str, layer: dict[str, Any]) -> dict[str, Any]:
    """A stage layer in the output's shape, so violation paths match the output (e.g. /fields/3)."""
    if stage == "fields":
        return {"fields": layer.get("fields") or [], "tables": layer.get("tables") or []}
    if stage == "entities":
        return {"entities": layer.get("entities") or []}
    if stage == "personal_data":
        return {"personal_data": layer.get("marks") or []}
    if stage == "classification":
        return {"document_type": layer}
    return {}
