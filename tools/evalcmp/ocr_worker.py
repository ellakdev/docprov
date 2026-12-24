# SPDX-License-Identifier: EUPL-1.2
"""Docling text extraction with an OCR engine, for the Λ2 comparison. Runs in the candidate environment
(`make eval-env`), never in the product environment, and imports nothing from ai4evidence.

Usage: python ocr_worker.py <engine> <request.json> <response.jsonl>
  engine: docling-rapidocr | docling-tesseract
  request: {"docs": [{"id", "path"}], "models": "<model store>", "tessdata": "<dir or null>"}
  response: one JSON line per document {"id", "pages": [{"page", "text"}], "seconds", "error"?}
"""

import json
import os
import sys
import time
from pathlib import Path


def converter(engine: str, models: Path, tessdata: str | None):
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions, RapidOcrOptions, TesseractCliOcrOptions
    from docling.document_converter import DocumentConverter, ImageFormatOption, PdfFormatOption

    if engine == "docling-tesseract":
        # Docling 2.159.1 runs Tesseract OSD on each OCR rectangle; on a small rectangle OSD prints nothing and
        # pandas raises EmptyDataError, which Docling does not catch, so the whole document fails. Treat empty
        # OSD output as "orientation 0, script unknown" (recorded as a coverage finding in the report).
        import pandas as pd
        from docling.models.stages.ocr import tesseract_ocr_cli_model as tcm

        original = tcm.TesseractOcrCliModel._perform_osd

        def safe_osd(self, ifilename):
            try:
                return original(self, ifilename)
            except pd.errors.EmptyDataError:
                return pd.DataFrame({"key": ["Orientation in degrees"], "value": ["0"]})

        tcm.TesseractOcrCliModel._perform_osd = safe_osd
    if engine == "docling-rapidocr":
        ocr = RapidOcrOptions(lang=["iso:el"], backend="onnxruntime")
    elif engine == "docling-tesseract":
        ocr = TesseractCliOcrOptions(lang=["ell", "eng"], path=tessdata)
    else:
        raise SystemExit(f"unknown engine {engine}")
    opts = PdfPipelineOptions(artifacts_path=str(models / "docling"), do_ocr=True, do_table_structure=False)
    opts.ocr_options = ocr
    return DocumentConverter(
        format_options={
            InputFormat.PDF: PdfFormatOption(pipeline_options=opts),
            InputFormat.IMAGE: ImageFormatOption(pipeline_options=opts),  # same pinned models, offline
        }
    )


def page_texts(doc, n_pages: int) -> list[dict]:
    out = []
    for p in range(1, n_pages + 1):
        parts = []
        for item, _level in doc.iterate_items(page_no=p):
            t = getattr(item, "text", None)
            if t:
                parts.append(t)
        out.append({"page": p, "text": "\n".join(parts)})
    return out


def main() -> int:
    engine, req_path, resp_path = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
    req = json.loads(req_path.read_text(encoding="utf-8"))
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    conv = converter(engine, Path(req["models"]), req.get("tessdata"))
    with resp_path.open("w", encoding="utf-8") as out:
        for d in req["docs"]:
            t0 = time.monotonic()
            try:
                res = conv.convert(d["path"])
                doc = res.document
                rec = {"id": d["id"], "pages": page_texts(doc, len(doc.pages)), "seconds": time.monotonic() - t0}
            except Exception as exc:  # noqa: BLE001 - recorded per document
                rec = {
                    "id": d["id"],
                    "pages": [],
                    "seconds": time.monotonic() - t0,
                    "error": f"{type(exc).__name__}: {str(exc)[:400]}",
                }
            out.write(json.dumps(rec, ensure_ascii=False) + "\n")
            out.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
