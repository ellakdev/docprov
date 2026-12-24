# SPDX-License-Identifier: EUPL-1.2
"""GLiNER zero-shot spans on the shipped Σ1 page text, mapped to word boxes (for Λ3, Λ4, Λ6).

Runs `zeroshot_worker.py` in the candidate environment; results are cached per model, label set and document.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from tools.evalcmp import common as C
from tools.evalcmp.l2_text import EVAL_PY

GLINER_MULTI = ("urchade/gliner_multi-v2.1", "443d26d654e0324125a96bebd8e796c14ff2efe6")
GLINER_PII = ("urchade/gliner_multi_pii-v1", "1fcf13e85f4eef5394e1fcd406cf2ca9ea82351d")


def _key(model: tuple[str, str], labels: list[str], threshold: float, src: Path) -> Path:
    h = hashlib.sha256(json.dumps([model, labels, threshold]).encode())
    d = C.CACHE / "zeroshot" / h.hexdigest()[:16]
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{C.sha256_file(src)}.json"


def text_layer(src: Path) -> dict[str, Any]:
    layer: dict[str, Any] = C.pipeline(src)["layers"].get("text") or {"pages": []}
    return layer


def spans(
    model: tuple[str, str], labels: list[str], rows: list[dict[str, Any]], threshold: float = 0.3, workers: int = 2
) -> dict[str, list[dict[str, Any]]]:
    """{row id: [{page, start, end, label, score, text, bbox}]}."""
    todo = [r for r in rows if not _key(model, labels, threshold, C.SET_DIR / r["file"]).exists()]
    if todo:
        if not EVAL_PY.exists():
            raise RuntimeError(f"candidate environment missing ({EVAL_PY}); run make eval-env")
        parts = [todo[i::workers] for i in range(workers)]
        with tempfile.TemporaryDirectory(prefix="evalcmp-zs-") as tmp:
            procs = []
            for k, part in enumerate(parts):
                if not part:
                    continue
                docs = []
                for r in part:
                    pages = text_layer(C.SET_DIR / r["file"]).get("pages", [])
                    docs.append({"id": r["id"], "pages": [{"page": p["page"], "text": p["text"]} for p in pages]})
                req, resp = Path(tmp) / f"req{k}.json", Path(tmp) / f"resp{k}.jsonl"
                req.write_text(
                    json.dumps(
                        {
                            "model": model[0],
                            "revision": model[1],
                            "labels": labels,
                            "threshold": threshold,
                            "threads": max(1, 4 // workers),
                            "docs": docs,
                        },
                        ensure_ascii=False,
                    ),
                    encoding="utf-8",
                )
                env = {**os.environ, "HF_HUB_OFFLINE": os.environ.get("HF_HUB_OFFLINE", "0")}
                env.pop("PYTHONPATH", None)
                log = (Path(tmp) / f"log{k}.txt").open("w")
                procs.append(
                    (
                        subprocess.Popen(
                            [str(EVAL_PY), str(Path(__file__).with_name("zeroshot_worker.py")), str(req), str(resp)],
                            stdout=log,
                            stderr=log,
                            env=env,
                        ),
                        resp,
                        part,
                        k,
                    )
                )
            for proc, resp, part, k in procs:
                proc.wait()
                if proc.returncode != 0:
                    tail = (Path(tmp) / f"log{k}.txt").read_text(errors="replace")[-1500:]
                    raise RuntimeError(f"zero-shot worker failed ({model[0]}): {tail}")
                by = {json.loads(x)["id"]: json.loads(x) for x in resp.read_text(encoding="utf-8").splitlines()}
                for r in part:
                    rec = by[r["id"]]
                    _key(model, labels, threshold, C.SET_DIR / r["file"]).write_text(json.dumps(rec), encoding="utf-8")
    out: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        rec = json.loads(_key(model, labels, threshold, C.SET_DIR / r["file"]).read_text(encoding="utf-8"))
        pages = {p["page"]: p for p in text_layer(C.SET_DIR / r["file"]).get("pages", [])}
        res = []
        for s in rec["spans"]:
            pg = pages.get(s["page"])
            if not pg:
                continue
            ws = [w for w in pg["words"] if w["span"]["start"] < s["end"] and w["span"]["end"] > s["start"]]
            if not ws:
                continue
            box = [
                min(w["bbox"][0] for w in ws),
                min(w["bbox"][1] for w in ws),
                max(w["bbox"][2] for w in ws),
                max(w["bbox"][3] for w in ws),
            ]
            res.append({**s, "text": pg["text"][s["start"] : s["end"]], "bbox": box})
        out[r["id"]] = res
    return out


def seconds(model: tuple[str, str], labels: list[str], rows: list[dict[str, Any]], threshold: float = 0.3) -> float:
    total = 0.0
    for r in rows:
        p = _key(model, labels, threshold, C.SET_DIR / r["file"])
        if p.exists():
            total += float(json.loads(p.read_text(encoding="utf-8")).get("seconds", 0.0))
    return total
