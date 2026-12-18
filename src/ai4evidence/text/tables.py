# SPDX-License-Identifier: EUPL-1.2
"""Table structure with Docling (layout + TableFormer, pinned local weights, no OCR in Docling).

Docling only finds tables and their cell boxes; cell text comes from our own words (embedded or OCR),
linked by box, so every cell points to the same words as the rest of the pipeline.
"""

import logging
import os
import tempfile
from pathlib import Path
from typing import Any

from ai4evidence.text.geometry import Box


def docling_version() -> str:
    try:
        from importlib.metadata import version

        return version("docling")
    except Exception:  # noqa: BLE001
        return "unknown"


def find_tables(pdf_bytes: bytes, docling_dir: Path, mode: str = "fast") -> list[dict[str, Any]]:
    """Tables as [{page, bbox, row_count, column_count, cells: [{row, column, spans, is_header, bbox}]}]."""
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    for name in ("docling", "docling_core", "docling_ibm_models", "transformers", "torch"):
        logging.getLogger(name).setLevel(logging.ERROR)
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions, TableFormerMode, TableStructureOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    opts = PdfPipelineOptions(
        artifacts_path=str(docling_dir),
        do_ocr=False,
        do_table_structure=True,
        table_structure_options=TableStructureOptions(
            mode=TableFormerMode.FAST if mode == "fast" else TableFormerMode.ACCURATE, do_cell_matching=False
        ),
    )
    opts.generate_page_images = False
    opts.generate_picture_images = False
    conv = DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=opts)})
    with tempfile.TemporaryDirectory(prefix="ai4e-tables-") as tmp:
        path = Path(tmp) / "document.pdf"
        path.write_bytes(pdf_bytes)
        result = conv.convert(str(path), raises_on_error=True)
    doc = result.document
    tables = []
    for t in doc.tables:
        if not t.prov:
            continue
        prov = t.prov[0]
        page_no = int(prov.page_no)
        page_h = float(doc.pages[page_no].size.height)
        tb = prov.bbox.to_top_left_origin(page_h)
        cells = []
        for c in t.data.table_cells:
            if c.bbox is None:
                continue
            cb = c.bbox.to_top_left_origin(page_h)
            cells.append(
                {
                    "row": int(c.start_row_offset_idx),
                    "column": int(c.start_col_offset_idx),
                    "row_span": max(1, int(c.row_span)),
                    "column_span": max(1, int(c.col_span)),
                    "is_header": bool(c.column_header or c.row_header),
                    "bbox": [float(cb.l), float(cb.t), float(cb.r), float(cb.b)],
                }
            )
        tables.append(
            {
                "page": page_no,
                "bbox": [float(tb.l), float(tb.t), float(tb.r), float(tb.b)],
                "row_count": int(t.data.num_rows),
                "column_count": int(t.data.num_cols),
                "cells": cells,
            }
        )
    return tables


def words_in_box(words: list[dict[str, Any]], box: Box) -> list[dict[str, Any]]:
    x0, y0, x1, y1 = box
    out = []
    for w in words:
        cx = (w["bbox"][0] + w["bbox"][2]) / 2
        cy = (w["bbox"][1] + w["bbox"][3]) / 2
        if x0 - 1 <= cx <= x1 + 1 and y0 - 1 <= cy <= y1 + 1:
            out.append(w)
    return out
