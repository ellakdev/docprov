# SPDX-License-Identifier: EUPL-1.2
"""Text and layout stage → layers `text` and `layout`.

Per page: the embedded text layer when its quality signals pass, otherwise OCR (Tesseract 5, ell+eng,
pinned tessdata_best, rendered at 300 DPI). Boxes are converted to PDF points from the top-left here,
once. Tables come from Docling and are linked to the same words.
"""

from typing import Any

from ai4evidence import __version__, models
from ai4evidence.document import open_input, page_geometry
from ai4evidence.logs import log
from ai4evidence.stagekit import Context
from ai4evidence.text import embedded, ocr, quality, tables
from ai4evidence.text.geometry import Word, group_blocks, group_lines, rnd, union

STAGE = "text"
REQUIRES = ("source",)
COMPONENT = "text-layout"


def _limits(cfg: dict[str, Any], lang: str | None) -> dict[str, Any]:
    q = cfg.get("quality", {}) or {}
    merged = dict(q.get("default", {}) or {})
    if lang and isinstance(q.get(lang), dict):
        merged.update(q[lang])
    return merged


def _build_page(
    page_no: int, width: float, height: float, words: list[Word], source: str, sig: dict[str, Any], lang: str | None
) -> dict[str, Any]:
    lines = group_lines(words)
    blocks = group_blocks(lines)
    text_parts: list[str] = []
    pos = 0
    out_words: list[dict[str, Any]] = []
    out_lines: list[dict[str, Any]] = []
    line_block: dict[int, str] = {}
    for bi, idxs in enumerate(blocks, start=1):
        for li in idxs:
            line_block[li] = f"b{page_no}-{bi}"
    k = 0
    for li, ln in enumerate(lines):
        line_id = f"l{page_no}-{li + 1}"
        ids = []
        for wi, w in enumerate(ln.words):
            if wi:
                text_parts.append(" ")
                pos += 1
            k += 1
            wid = f"w{page_no}-{k}"
            start, end = pos, pos + len(w.text)
            text_parts.append(w.text)
            pos = end
            out_words.append(
                {
                    "id": wid,
                    "text": w.text,
                    "bbox": rnd(w.box),
                    "confidence": w.confidence,
                    "span": {"start": start, "end": end},
                    "line": line_id,
                }
            )
            ids.append(wid)
        text_parts.append("\n")
        pos += 1
        out_lines.append({"id": line_id, "bbox": rnd(ln.box), "word_ids": ids, "block": line_block[li]})
    out_blocks = []
    for bi, idxs in enumerate(blocks, start=1):
        out_blocks.append(
            {
                "id": f"b{page_no}-{bi}",
                "bbox": rnd(union([lines[i].box for i in idxs])),
                "line_ids": [f"l{page_no}-{i + 1}" for i in idxs],
            }
        )
    confs = [w.confidence for w in words if w.confidence is not None]
    return {
        "page": page_no,
        "width": round(width, 2),
        "height": round(height, 2),
        "text_source": source,
        "ocr_confidence": round(sum(confs) / len(confs), 4) if source == "ocr" and confs else None,
        "quality": sig,
        "language": lang,
        "text": "".join(text_parts),
        "words": out_words,
        "lines": out_lines,
        "blocks": out_blocks,
    }


def run(ctx: Context) -> dict[str, Any]:
    cfg = ctx.config
    ocr_cfg = cfg.get("ocr", {}) or {}
    dpi = int(ocr_cfg.get("dpi", 300))
    langs = str(ocr_cfg.get("languages", "ell+eng"))
    psm, oem = int(ocr_cfg.get("psm", 3)), int(ocr_cfg.get("oem", 1))
    remove_rules = bool(ocr_cfg.get("remove_rules", True))
    tessdata = models.path("tessdata_best", ctx.artifacts)
    tessdata_dir = tessdata if (tessdata / "ell.traineddata").exists() else None
    opened = open_input(ctx.input_file().read_bytes())
    pages = []
    used_ocr = False
    for i in range(len(opened.pdf)):
        page = opened.pdf[i]
        width, height, rot = page_geometry(page)
        emb_words = embedded.words(page, rot)
        emb_text = " ".join(w.text for w in emb_words)
        sig = quality.signals(emb_text, width, height)
        lang = quality.language(sig)
        if quality.passes(sig, _limits(cfg, lang)):
            pages.append(_build_page(i + 1, width, height, emb_words, "embedded", sig, lang))
            continue
        words = ocr.ocr_page(page, dpi=dpi, langs=langs, psm=psm, oem=oem, tessdata=tessdata_dir, rules=remove_rules)
        used_ocr = True
        ocr_sig = quality.signals(" ".join(w.text for w in words), width, height)
        ocr_sig["embedded_chars"] = sig["chars"]
        pages.append(_build_page(i + 1, width, height, words, "ocr", ocr_sig, quality.language(ocr_sig)))
        log("page_ocr", stage=STAGE, document_id=ctx.wd.document_id, page=i + 1, words=len(words))

    table_cfg = cfg.get("tables", {}) or {}
    layout_tables: list[dict[str, Any]] = []
    revisions: dict[str, str] = {}
    if table_cfg.get("enabled", True):
        docling_dir = models.store(ctx.artifacts) / "docling"
        try:
            found = tables.find_tables(opened.pdf_bytes, docling_dir, str(table_cfg.get("mode", "fast")))
            revisions["docling_layout_heron"] = models.revision("docling_layout_heron")
            revisions["docling_tableformer"] = models.revision("docling_tableformer")
        except Exception as exc:  # noqa: BLE001 - tables are optional; text must still come through
            log(
                "tables_unavailable",
                stage=STAGE,
                document_id=ctx.wd.document_id,
                code="TABLES-UNAVAILABLE",
                exception=type(exc).__name__,
            )
            found = []
        by_page = {p["page"]: p for p in pages}
        for ti, t in enumerate(found, start=1):
            pg = by_page.get(t["page"])
            if pg is None:
                continue
            cells = []
            for c in t["cells"]:
                ws = tables.words_in_box(pg["words"], c["bbox"])
                cells.append(
                    {
                        **c,
                        "bbox": rnd(c["bbox"]),
                        "text": " ".join(w["text"] for w in ws),
                        "word_ids": [w["id"] for w in ws],
                    }
                )
            layout_tables.append(
                {
                    "id": f"t{ti}",
                    "page": t["page"],
                    "bbox": rnd(t["bbox"]),
                    "row_count": t["row_count"],
                    "column_count": t["column_count"],
                    "cells": cells,
                    "component": f"docling-{tables.docling_version()}",
                }
            )
    if used_ocr and tessdata_dir is not None:
        revisions["tessdata_best"] = models.revision("tessdata_best")
    component = "pdfium+tesseract" if used_ocr else "pdfium"
    meta: dict[str, Any] = {"stage": STAGE, "component": component, "version": __version__}
    if used_ocr:
        meta["version"] = f"{__version__}+tesseract-{ocr.tesseract_version()}"
    if revisions:
        meta["model_revisions"] = revisions
    return {
        "text": {"pages": pages, "meta": meta},
        "layout": {
            "tables": layout_tables,
            "meta": {
                "stage": STAGE,
                "component": "docling",
                "version": tables.docling_version(),
                **({"model_revisions": revisions} if revisions else {}),
            },
        },
    }
