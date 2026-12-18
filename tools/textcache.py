# SPDX-License-Identifier: EUPL-1.2
"""Run the intake and text stages on a set of files once and cache the working documents (training and evaluation).

The text stage runs with table detection off (`tables.enabled: false`): tables do not change the words, and Docling
is ~95% of its time. Cached documents therefore have an empty `layout` layer.
The cache key is the input's SHA-256 plus the intake and text configurations and code, so any change recomputes.
Cache directory: `build/cache/workdocs/` (git-ignored).
"""

import hashlib
import json
import os
import shutil
import tempfile
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import yaml

REPO = Path(__file__).resolve().parents[1]
CACHE = REPO / "build" / "cache" / "workdocs"
REF_DATE = "2026-12-17"


CODE = [
    "src/ai4evidence/document.py",
    "src/ai4evidence/stages/intake.py",
    "src/ai4evidence/stages/text.py",
    "src/ai4evidence/text",
]


def text_config() -> bytes:
    cfg = yaml.safe_load((REPO / "config" / "stages" / "text.yaml").read_text(encoding="utf-8"))
    cfg.setdefault("tables", {})["enabled"] = False
    return yaml.safe_dump(cfg, allow_unicode=True, sort_keys=True).encode("utf-8")


def _key(src: Path) -> str:
    """Input bytes + intake/text configuration + intake/text code: any change recomputes."""
    h = hashlib.sha256(src.read_bytes())
    h.update((REPO / "config" / "stages" / "intake.yaml").read_bytes())
    h.update(text_config())
    for rel in CODE:
        p = REPO / rel
        for f in sorted(p.rglob("*.py")) if p.is_dir() else [p]:
            h.update(f.read_bytes())
    return h.hexdigest()


def manifest(set_dir: Path) -> list[dict[str, Any]]:
    data = json.loads((set_dir / "manifest.json").read_text(encoding="utf-8"))
    return list(data["documents"])


def run_upto(
    src: Path, stages: list[str], work: Path, reference_date: str = REF_DATE, configs: dict[str, Path] | None = None
) -> tuple[Path, Path, dict]:
    """Run `stages` in order on `src` in `work`; returns (workdoc path, artifacts dir, exit codes)."""
    from ai4evidence import runner, workdoc

    artifacts = work / "artifacts"
    artifacts.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, artifacts / "input")
    wd = work / "workdoc.json"
    if not wd.exists():
        workdoc.WorkingDocument.new(wd, reference_date=reference_date)
    codes = {}
    for s in stages:
        cfg = (configs or {}).get(s, REPO / "config" / "stages" / f"{s}.yaml")
        res = runner.run_stage(s, wd, artifacts, cfg)
        codes[s] = res.exit_code
        if res.exit_code != 0:
            break
    return wd, artifacts, codes


def text_workdoc(src: Path) -> dict[str, Any] | None:
    """Working document after the intake and text stages for `src` (cached), or None if a stage failed."""
    CACHE.mkdir(parents=True, exist_ok=True)
    cached = CACHE / f"{_key(src)}.json"
    if cached.exists():
        data: dict[str, Any] = json.loads(cached.read_text(encoding="utf-8"))
        return data
    with tempfile.TemporaryDirectory() as tmp:
        stages_dir = Path(tmp) / "config" / "stages"
        stages_dir.mkdir(parents=True)
        text_cfg = stages_dir / "text.yaml"
        text_cfg.write_bytes(text_config())
        wd, _, codes = run_upto(src, ["intake", "text"], Path(tmp), configs={"text": text_cfg})
        if any(c != 0 for c in codes.values()):
            return None
        data = json.loads(wd.read_text(encoding="utf-8"))
    cached.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


def map_parallel(fn: Callable[[Any], Any], items: list[Any], workers: int | None = None) -> list[Any]:
    with ThreadPoolExecutor(max_workers=workers or os.cpu_count() or 2) as ex:
        return list(ex.map(fn, items))
