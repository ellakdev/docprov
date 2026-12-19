# SPDX-License-Identifier: EUPL-1.2
"""Λ2 · Text extraction (Σ1): candidate components on the test split.

Reference: the text layer of the document's digital twin (the generator draws every character, so the digital
PDF's text layer is exact by construction; a scanned document is compared with its digital twin). Documents
without a twin (photos and images in the edge set) are timed but not scored.

Metrics per document (pages concatenated, because glossAPI returns one Markdown file per document):
CER and WER (order-sensitive, Levenshtein over characters and words), word F1 (order-free multiset match of
case-folded words) and seconds per page on CPU. Corpus-level CER/WER are micro-averaged (total edits / total
reference length).
"""

from __future__ import annotations

import contextlib
import json
import multiprocessing
import os
import re
import shutil
import subprocess
import tempfile
import time
import unicodedata
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

from tools.evalcmp import common as C

CAP = "L2"
NAME = "l2_text"
EVAL_PY = Path(os.environ.get("AI4E_EVAL_PY", Path.home() / ".cache" / "ai4evidence" / "eval-venv" / "bin" / "python"))
EVAL_MODELS = Path(os.environ.get("AI4E_EVAL_MODELS", Path.home() / ".cache" / "ai4evidence" / "eval-models"))
RAPIDOCR_REVISION = "v3.10.0"  # ModelScope tag the RapidOCR models are fetched from

_MD = re.compile(r"<!--.*?-->|[#*`|>]|^\s*-{3,}\s*$|^\s*[-+]\s+", flags=re.M | re.S)


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    text = _MD.sub(" ", text)
    return " ".join(text.split())


def words(text: str) -> list[str]:
    return [w for w in (re.sub(r"[^\w]", "", t.casefold()) for t in text.split()) if w]


def scores(hyp: str, ref: str) -> dict[str, float]:
    h, r = normalize(hyp), normalize(ref)
    hw, rw = h.split(), r.split()
    ch = C.levenshtein(h, r)
    wd = C.levenshtein(hw, rw)
    a, b = Counter(words(h)), Counter(words(r))
    common = sum((a & b).values())
    p = common / sum(a.values()) if a else 0.0
    rc = common / sum(b.values()) if b else 0.0
    f1 = 2 * p * rc / (p + rc) if p + rc else 0.0
    return {"char_edits": ch, "ref_chars": len(r), "word_edits": wd, "ref_words": len(rw), "word_f1": f1}


# -- reference --------------------------------------------------------------------------------------------
def pdf_pages_text(path: Path) -> list[str]:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(str(path))
    out = []
    for i in range(len(pdf)):
        tp = pdf[i].get_textpage()
        out.append(tp.get_text_range())
    return out


def twin(row: dict[str, Any], by_id: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
    if C.text_source(row) == "digital":
        return row
    rid = str(row["id"])
    for suffix in ("_scanned", "_image"):
        if rid.endswith(suffix):
            t = by_id.get(rid[: -len(suffix)] + "_digital")
            if t:
                return t
    return None


# -- candidates -------------------------------------------------------------------------------------------
def _cache(cand: str, src: Path) -> Path:
    d = C.CACHE / "l2" / cand
    d.mkdir(parents=True, exist_ok=True)
    return d / f"{C.sha256_file(src)}.json"


def _cached(cand: str, src: Path, fn) -> dict[str, Any]:
    p = _cache(cand, src)
    if p.exists():
        data: dict[str, Any] = json.loads(p.read_text(encoding="utf-8"))
        return data
    data = fn(src)
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


def _per_doc(job: tuple[str, str]) -> dict[str, Any]:
    """Worker-process entry: run one per-document candidate on one file (cached)."""
    cid, file = job
    fns = {
        "embedded": embedded,
        "tesseract-best": tesseract(True),
        "tesseract-fast": tesseract(False),
        "hybrid-s1": hybrid,
    }
    return _cached(cid, C.SET_DIR / file, fns[cid])


def _lines(words_: list) -> str:
    from ai4evidence.text.geometry import group_lines

    return "\n".join(" ".join(w.text for w in ln.words) for ln in group_lines(words_))


def embedded(src: Path) -> dict[str, Any]:
    from ai4evidence.document import open_input, page_geometry
    from ai4evidence.text import embedded as emb

    t0 = time.monotonic()
    opened = open_input(src.read_bytes())
    pages = []
    for i in range(len(opened.pdf)):
        page = opened.pdf[i]
        _w, _h, rot = page_geometry(page)
        pages.append(_lines(emb.words(page, rot)))
    return {"pages": pages, "seconds": time.monotonic() - t0}


def tesseract(best: bool):
    def fn(src: Path) -> dict[str, Any]:
        from ai4evidence import models
        from ai4evidence.document import open_input
        from ai4evidence.text import ocr

        tess = models.path("tessdata_best", None) if best else None
        t0 = time.monotonic()
        opened = open_input(src.read_bytes())
        pages = []
        for i in range(len(opened.pdf)):
            ws = ocr.ocr_page(opened.pdf[i], dpi=300, langs="ell+eng", psm=3, oem=1, tessdata=tess, rules=True)
            pages.append(_lines(ws))
        return {"pages": pages, "seconds": time.monotonic() - t0}

    return fn


def hybrid(src: Path) -> dict[str, Any]:
    base = C.timed_text(src)
    if not base or base["codes"].get("text") != 0:
        return {"pages": [], "seconds": sum((base or {}).get("seconds", {}).values()), "error": "stage failed"}
    pages = base["workdoc"]["layers"]["text"]["pages"]
    srcs = Counter(p["text_source"] for p in pages)
    return {
        "pages": [p["text"] for p in pages],
        "seconds": base["seconds"].get("text", 0.0),
        "text_sources": dict(srcs),
    }


def glossapi_batch(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """glossAPI as-is: `Corpus.extract(phase1_backend="safe")` on CPU, one Markdown file per document."""
    import logging

    from glossapi.corpus import Corpus

    todo = [r for r in rows if not _cache("glossapi-safe", C.SET_DIR / r["file"]).exists()]
    if todo:
        with tempfile.TemporaryDirectory(prefix="evalcmp-gl-") as tmp:
            inp, out = Path(tmp) / "in", Path(tmp) / "out"
            inp.mkdir()
            names = {}
            for i, r in enumerate(todo):
                src = C.SET_DIR / r["file"]
                if src.suffix.lower() != ".pdf":
                    continue
                stem = f"doc{i:04d}"  # flat names: some ids contain "/"
                shutil.copyfile(src, inp / f"{stem}.pdf")
                names[stem] = src
            with contextlib.chdir(tmp):  # glossAPI writes conversion.log into the working directory
                corpus = Corpus(inp, out, log_level=logging.ERROR)
                t0 = time.monotonic()
                corpus.extract(
                    input_format="pdf", accel_type="CPU", phase1_backend="safe", export_doc_json=False, num_threads=1
                )
                total = time.monotonic() - t0
            logging.getLogger().setLevel(logging.WARNING)  # glossAPI lowers the root logger to DEBUG
            n_pages = sum(_n_pages(s) for s in names.values()) or 1
            for rid, src in names.items():
                md = out / "markdown" / f"{rid}.md"
                text = md.read_text(encoding="utf-8") if md.exists() else ""
                rec = {"pages": [text], "seconds": total * _n_pages(src) / n_pages, "batch_seconds": total}
                if not md.exists():
                    rec["error"] = "no markdown output"
                _cache("glossapi-safe", src).write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
    res = {}
    for r in rows:
        src = C.SET_DIR / r["file"]
        p = _cache("glossapi-safe", src)
        if p.exists():
            res[r["id"]] = json.loads(p.read_text(encoding="utf-8"))
        else:
            res[r["id"]] = {"pages": [], "seconds": 0.0, "error": "input format not accepted (images)"}
    return res


def _n_pages(src: Path) -> int:
    from ai4evidence.document import open_input

    return len(open_input(src.read_bytes()).pdf)


def readable(src: Path) -> bool:
    """False for inputs Σ0 rejects (corrupt or encrypted files): they test intake, not text extraction."""
    try:
        return _n_pages(src) > 0
    except Exception:  # noqa: BLE001 - any failure to open is a rejection
        return False


def _needs_run(p: Path) -> bool:
    """Not cached yet, or cached with an error (errors are retried on the next run)."""
    return not p.exists() or "error" in json.loads(p.read_text(encoding="utf-8"))


def docling_batch(engine: str, rows: list[dict[str, Any]], workers: int = 2) -> dict[str, dict[str, Any]]:
    todo = [r for r in rows if _needs_run(_cache(engine, C.SET_DIR / r["file"]))]
    if todo:
        if not EVAL_PY.exists():
            raise RuntimeError(f"candidate environment missing ({EVAL_PY}); run make eval-env")
        tess = EVAL_MODELS / "tessdata"
        parts = [todo[i::workers] for i in range(workers)]
        with tempfile.TemporaryDirectory(prefix="evalcmp-ocr-") as tmp:
            procs = []
            for k, part in enumerate(parts):
                if not part:
                    continue
                req = Path(tmp) / f"req{k}.json"
                resp = Path(tmp) / f"resp{k}.jsonl"
                docs = [{"id": r["id"], "path": str(C.SET_DIR / r["file"])} for r in part]
                req.write_text(json.dumps({"docs": docs, "models": str(EVAL_MODELS), "tessdata": str(tess)}))
                env = {**os.environ, "OMP_NUM_THREADS": "2", "HF_HUB_OFFLINE": "1"}
                env.pop("PYTHONPATH", None)
                log = (Path(tmp) / f"log{k}.txt").open("w")
                procs.append(
                    (
                        subprocess.Popen(
                            [str(EVAL_PY), str(Path(__file__).with_name("ocr_worker.py")), engine, str(req), str(resp)],
                            stdout=log,
                            stderr=log,
                            env=env,
                        ),
                        resp,
                        part,
                    )
                )
            for proc, resp, part in procs:
                proc.wait()
                by = {}
                if resp.exists():
                    for line in resp.read_text(encoding="utf-8").splitlines():
                        rec = json.loads(line)
                        by[rec["id"]] = rec
                for r in part:
                    rec = by.get(r["id"], {"pages": [], "seconds": 0.0, "error": f"worker exit {proc.returncode}"})
                    out = {"pages": [p["text"] for p in rec.get("pages", [])], "seconds": rec.get("seconds", 0.0)}
                    if rec.get("error"):
                        out["error"] = rec["error"].split(":")[0]
                    _cache(engine, C.SET_DIR / r["file"]).write_text(json.dumps(out, ensure_ascii=False), "utf-8")
    return {r["id"]: json.loads(_cache(engine, C.SET_DIR / r["file"]).read_text(encoding="utf-8")) for r in rows}


CANDIDATES = [
    (
        "glossapi-safe",
        "glossAPI as-is (extract, safe PyPDFium backend)",
        "baseline",
        "EUPL-1.2 AND MIT AND (Apache-2.0 OR BSD-3-Clause)",
        "none",
        "Digital PDFs only: no OCR in the default install (its OCR plug-in is the excluded vision-language "
        "route); no word coordinates; images not accepted.",
    ),
    (
        "embedded",
        "Embedded text layer (pypdfium2)",
        "alternative",
        "Apache-2.0 OR BSD-3-Clause",
        "none",
        "Digital PDFs only; word coordinates.",
    ),
    (
        "tesseract-best",
        "Tesseract 5 with tessdata_best ell+eng (every page OCR)",
        "alternative",
        "Apache-2.0",
        "Apache-2.0",
        "Any page image; word coordinates and confidences.",
    ),
    (
        "tesseract-fast",
        "Tesseract 5 with the distribution's fast ell+eng models",
        "alternative",
        "Apache-2.0",
        "Apache-2.0",
        "Any page image; word coordinates and confidences.",
    ),
    (
        "hybrid-s1",
        "Shipped Σ1: text layer when its quality passes, else Tesseract best",
        "shipped",
        "EUPL-1.2 AND Apache-2.0 AND (Apache-2.0 OR BSD-3-Clause)",
        "Apache-2.0",
        "Digital, scanned and image input; word coordinates; per-page quality signals (glossAPI score).",
    ),
    (
        "docling-rapidocr",
        "Docling 2.159 with RapidOCR (PP-OCRv5 Greek, ONNX Runtime)",
        "alternative",
        "MIT AND Apache-2.0",
        "Apache-2.0",
        "Digital and scanned PDFs; text items with boxes (not words); Greek recogniser only (one language per run).",
    ),
    (
        "docling-tesseract",
        "Docling 2.159 with Tesseract CLI (tessdata_best ell+eng)",
        "alternative",
        "MIT AND Apache-2.0",
        "Apache-2.0",
        "Digital and scanned PDFs; text items with boxes (not words); needs a workaround for empty OSD output.",
    ),
]


def run(out_dir: Path, quick: bool = False) -> dict[str, Any]:
    all_rows = C.split_rows("test", quick=quick)
    rows = [r for r in all_rows if readable(C.SET_DIR / r["file"])]
    unreadable = len(all_rows) - len(rows)
    by_id = {r["id"]: r for r in C.manifest_rows()}
    refs: dict[str, str | None] = {}
    for r in rows:
        t = twin(r, by_id)
        refs[r["id"]] = "\n".join(pdf_pages_text(C.SET_DIR / t["file"])) if t else None
    pages = {r["id"]: _n_pages(C.SET_DIR / r["file"]) for r in rows}
    outputs: dict[str, dict[str, dict[str, Any]]] = {}
    C.log(f"Λ2: {len(rows)} documents")
    outputs["glossapi-safe"] = glossapi_batch(rows)
    for cid in ("embedded", "tesseract-best", "tesseract-fast", "hybrid-s1"):
        C.log(f"Λ2: {cid}")
        # one process per worker: PDFium is not thread-safe; spawn avoids forking a process that loaded torch
        with ProcessPoolExecutor(max_workers=4, mp_context=multiprocessing.get_context("spawn")) as ex:
            res = list(ex.map(_per_doc, [(cid, r["file"]) for r in rows]))
        outputs[cid] = {r["id"]: x for r, x in zip(rows, res, strict=True)}
    for eng in ("docling-rapidocr", "docling-tesseract"):
        C.log(f"Λ2: {eng}")
        try:
            outputs[eng] = docling_batch(eng, rows)
        except RuntimeError as exc:
            outputs[eng] = {"__error__": {"error": str(exc)}}

    cands, metrics = [], []
    per_doc: dict[str, list[dict[str, Any]]] = {}
    for cid, name, role, code_lic, w_lic, cov in CANDIDATES:
        outs = outputs.get(cid, {})
        if "__error__" in outs:
            cands.append(
                C.candidate(
                    cid,
                    name,
                    role,
                    code_lic,
                    w_lic,
                    status="not_measured",
                    reason=outs["__error__"]["error"],
                    coverage=cov,
                )
            )
            continue
        items = []
        errors = Counter()
        for r in rows:
            o = outs.get(r["id"], {})
            if o.get("error"):
                errors[o["error"]] += 1
            st = C.stratum(r, layout="all")
            item = {"stratum": st, "seconds": float(o.get("seconds") or 0.0), "pages": pages[r["id"]], "id": r["id"]}
            ref = refs[r["id"]]
            if ref is not None:
                item.update(scores("\n".join(o.get("pages", [])), ref))
            items.append(item)
        per_doc[cid] = items
        metrics += C.rows_by_strata(cid, items, _compute, skip_keys=("layout",))
        c = C.candidate(cid, name, role, code_lic, w_lic, coverage=cov, selected=(cid == "hybrid-s1"))
        if errors:
            c["errors"] = dict(errors)
        cands.append(c)

    def at(cid: str, metric: str, ts: str) -> Any:
        for m in metrics:
            if (
                m["candidate"] == cid
                and m["metric"] == metric
                and m["stratum"]["text_source"] == ts
                and all(v == "all" for k, v in m["stratum"].items() if k != "text_source")
            ):
                return m["value"]
        return None

    scan = {c[0]: at(c[0], "cer", "scanned") for c in CANDIDATES}
    ocr_best = min((v, k) for k, v in scan.items() if v is not None and k not in ("glossapi-safe", "embedded"))
    sp = {c[0]: C.overall(metrics, c[0], "seconds_per_page") for c in CANDIDATES}
    sel = {
        "selected": "hybrid-s1",
        "justification": (
            f"On scanned pages, the stratum that separates the candidates, the shipped hybrid has CER "
            f"{C.pct(scan.get('hybrid-s1'))} (Tesseract 5 tessdata_best {C.pct(scan.get('tesseract-best'))}, fast "
            f"models {C.pct(scan.get('tesseract-fast'))}, Docling with RapidOCR {C.pct(scan.get('docling-rapidocr'))}, "
            f"Docling with Tesseract {C.pct(scan.get('docling-tesseract'))}; lowest: `{ocr_best[1]}`), while "
            f"glossAPI as-is returns no text for scans (CER {C.pct(scan.get('glossapi-safe'))}) and does not accept "
            "images. On digital pages it keeps the exact text layer. It is the only candidate that returns word "
            "coordinates and confidences for every page, which Λ7 and the field confidences need; Docling returns "
            "item-level boxes. Its time per page "
            f"({sp.get('hybrid-s1') or 0:.1f} s against {sp.get('tesseract-best') or 0:.1f} s for Tesseract alone) "
            "includes table detection, which the other candidates do not run; it is the cost to reduce in Π3."
        ),
    }
    return {
        "capability": CAP,
        "title": "Λ2 Text extraction",
        "unit": "document (pages concatenated)",
        "excluded_unreadable": unreadable,
        "reference": "Text layer of the digital twin (pypdfium2), exact by construction. On digital pages the "
        "reference is that same text layer, so candidates that read it (glossAPI, embedded) score near zero there by "
        "construction; the scanned stratum is the comparison that matters. Documents without a twin (images) are "
        "timed but not scored.",
        "meta": C.meta(
            "test",
            {
                "candidate-env": {"version": "python 3.14, tools/evalcmp/requirements-candidates.txt"},
                "model:rapidocr-el-PP-OCRv5": {"revision": RAPIDOCR_REVISION, "source": "ModelScope RapidAI/RapidOCR"},
            },
            quick=quick,
        ),
        "candidates": cands,
        "metrics": metrics,
        "strata_not_applicable": {
            "layout": "Σ1 runs first in every layout (Π1.1 §3.8); its output does not depend on the layout."
        },
        "not_measured_metrics": [
            {
                "metric": "seconds_per_page_gpu",
                "reason": "No GPU in the evaluation environment (CPU only, ADR-0002); GPU timings were not measured.",
            }
        ],
        "selection": sel,
    }


def _compute(items: list[dict[str, Any]]) -> dict[str, tuple[Any, int]]:
    scored = [i for i in items if "char_edits" in i]
    ce = sum(i["char_edits"] for i in scored)
    rc = sum(i["ref_chars"] for i in scored)
    we = sum(i["word_edits"] for i in scored)
    rw = sum(i["ref_words"] for i in scored)
    pages = sum(i["pages"] for i in items)
    secs = sum(i["seconds"] for i in items)
    return {
        "cer": (C.ratio(ce, rc), len(scored)),
        "wer": (C.ratio(we, rw), len(scored)),
        "word_f1": (round(sum(i["word_f1"] for i in scored) / len(scored), 4) if scored else None, len(scored)),
        "seconds_per_page": (round(secs / pages, 3) if pages else None, pages),
    }
