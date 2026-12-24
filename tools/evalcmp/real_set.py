# SPDX-License-Identifier: EUPL-1.2
"""Level-3 stand-in: the private set of real documents, counts and scores only.

Runs only when `AI4E_PRIVATE_SET` points at the private set (one folder per expected document type, `other`
for documents expected as `unknown`). All outputs, working documents and caches go under
`AI4E_PRIVATE_RUNS/<yyyymmdd-hhmm>/` (default: `runs/` beside the private set), never into the repository.
The returned summary holds codes and numbers only: no file name, no value, no text.

Λ1 alternatives (embeddings + logistic regression, fine-tuned e5-small) classify the same Σ1 text the shipped
classifier sees; they are trained on the synthetic dev split exactly as in `l1_classification`.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from tools.evalcmp import common as C
from tools.evalcmp import l1_classification as L1

CAP = "real_set"
NAME = "real_set"
SUFFIXES = {".pdf", ".jpg", ".jpeg", ".png", ".tif", ".tiff"}


def _files(root: Path) -> list[tuple[str, Path]]:
    out = []
    for d in sorted(p for p in root.iterdir() if p.is_dir()):
        for f in sorted(d.rglob("*")):  # the expected type is the top-level folder; files may be nested
            if f.is_file() and f.suffix.lower() in SUFFIXES:
                out.append((d.name, f))
    return out


def _text_layer(src: Path, work: Path) -> dict[str, Any] | None:
    from ai4evidence import runner, workdoc

    artifacts = work / "artifacts"
    artifacts.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, artifacts / "input")
    wd = work / "workdoc.json"
    workdoc.WorkingDocument.new(wd, reference_date=C.REF_DATE)
    for s in ("intake", "text"):
        if runner.run_stage(s, wd, artifacts, C.REPO / "config" / "stages" / f"{s}.yaml").exit_code != 0:
            return None
    layer: dict[str, Any] = json.loads(wd.read_text(encoding="utf-8"))["layers"]["text"]
    return layer


def _one(item: tuple[str, Path], run_dir: Path, idx: int) -> dict[str, Any]:
    folder, src = item
    out = run_dir / folder / f"doc-{idx:03d}"
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.monotonic()
    with open(out / "stderr.log", "wb") as err:
        rc = subprocess.run(
            ["ai4evidence", "run", str(src), "--out", str(out)], stdout=subprocess.DEVNULL, stderr=err, check=False
        ).returncode
    secs = time.monotonic() - t0
    text = _text_layer(src, out / "work")
    res = json.loads((out / "result.json").read_text("utf-8")) if (out / "result.json").exists() else None
    prob = json.loads((out / "problem.json").read_text("utf-8")) if (out / "problem.json").exists() else None
    return {
        "folder": folder,
        "rc": rc,
        "seconds": secs,
        "result": res,
        "problem": prob,
        "features": L1.features(text) if text else "",
        "pages": (text or {}).get("pages", []),
    }


def _code(s: Any) -> str:
    return str(s or "none").strip().lower().replace(" ", "_")


def summarise(docs: list[dict[str, Any]], alt: dict[str, list[tuple[str, float, str | None]]]) -> dict[str, Any]:
    by: dict[str, dict[str, Any]] = defaultdict(lambda: defaultdict(int))
    cls: dict[str, dict[str, dict[str, int]]] = defaultdict(lambda: defaultdict(lambda: defaultdict(int)))
    problems: Counter[str] = Counter()
    validation: dict[str, Counter[str]] = defaultdict(Counter)
    for i, d in enumerate(docs):
        t = d["folder"]
        expected = "unknown" if t == "other" else t
        b = by[t]
        b["files"] += 1
        b["pages"] += len(d["pages"])
        b["pages_ocr"] += sum(p.get("text_source") == "ocr" for p in d["pages"])
        b["pages_embedded"] += sum(p.get("text_source") == "embedded" for p in d["pages"])
        b["seconds_total"] += round(d["seconds"], 1)
        r, p = d["result"], d["problem"]
        if p is not None:
            b["problem"] += 1
            problems[_code(p.get("code"))] += 1
        if r is None:
            b["no_output"] += int(p is None)
            continue
        b["completed"] += 1
        dt = r.get("document_type") or {}
        preds = {"tfidf-logreg": (dt.get("code", "unknown"), dt.get("status"))}
        for cid, ps in alt.items():
            preds[cid] = (ps[i][0], ps[i][2])
        for cid, (code, status) in preds.items():
            c = cls[cid][t]
            c["n"] += 1
            c["correct"] += int(code == expected)
            c["accepted"] += int(status == "accepted")
            c["accepted_correct"] += int(status == "accepted" and code == expected)
            c["unknown"] += int(code == "unknown")
        fields = r.get("fields") or []
        b["fields_returned"] += sum(f.get("value") not in (None, "") for f in fields)
        b["fields_accepted"] += sum(f.get("status") == "accepted" for f in fields)
        b["required_missing"] += sum(bool(f.get("required")) and f.get("value") in (None, "") for f in fields)
        b["entities"] += len(r.get("entities") or [])
        b["personal_data_marks"] += len(r.get("personal_data") or [])
        els = [*fields, *(r.get("entities") or []), *(r.get("personal_data") or [])]
        b["elements_without_region"] += sum(
            not ((e.get("provenance") or {}).get("regions")) for e in els if e.get("value", "x") not in (None, "")
        )
        for v in r.get("validation") or []:
            validation[_code(v.get("rule_id"))][_code(v.get("result"))] += 1
    return {
        "per_type": {t: dict(sorted(v.items())) for t, v in sorted(by.items())},
        "classification": {cid: {t: dict(v) for t, v in sorted(m.items())} for cid, m in sorted(cls.items())},
        "problems": dict(sorted(problems.items())),
        "validation": {k: dict(sorted(v.items())) for k, v in sorted(validation.items())},
    }


def run(out_dir: Path, quick: bool = False) -> dict[str, Any]:
    base = {
        "capability": CAP,
        "title": "real_set",
        "meta": C.meta("test", quick=quick),
        "level": "real",
    }
    root = os.environ.get("AI4E_PRIVATE_SET")
    if not root or not Path(root).is_dir():
        return {**base, "status": "not_run", "reason": "private_set_not_configured", "classification": {}}
    root_p = Path(root).resolve()
    runs = Path(os.environ.get("AI4E_PRIVATE_RUNS") or root_p.parent / "runs").resolve()
    if C.REPO.resolve() in runs.parents and "agents" not in runs.parts:
        raise RuntimeError("private runs directory must not be inside the repository")
    run_dir = runs / time.strftime("%Y%m%d-%H%M")
    files = _files(root_p)
    if quick:
        seen: set[str] = set()
        files = [f for f in files if not (f[0] in seen or seen.add(f[0]))]  # type: ignore[func-returns-value]
    C.log(f"real set: {len(files)} files → private runs folder")
    docs = C.map_parallel(lambda a: _one(a[1], run_dir, a[0]), list(enumerate(files)), workers=3)
    alt: dict[str, list[tuple[str, float, str | None]]] = {}
    for model in L1.trained_candidates():
        ranked = model.predict([d["features"] for d in docs])
        alt[model.id] = [
            L1.decide(rk) if d["features"].strip() else ("unknown", 0.0, None)
            for rk, d in zip(ranked, docs, strict=True)
        ]
    summary = summarise(docs, alt)
    (run_dir / "summary-counts.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    meta = base["meta"]
    meta["dataset"] = {"set": "private-real", "files": len(files), "split": "none", "quick": quick}
    return {**base, "status": "run", "documents": len(files), **summary}
