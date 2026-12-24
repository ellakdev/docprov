# SPDX-License-Identifier: EUPL-1.2
"""Fetch the candidate-only models at pinned revisions. Runs in the candidate environment (Python 3.14).

Usage: python fetch_candidates.py <eval-models dir> <product models dir> <system tessdata dir>

- Hugging Face models (GLiNER multi, GLiNER multi PII, their mDeBERTa backbone, multilingual-e5-small) into
  the shared Hugging Face cache, by revision.
- Docling RapidOCR (ONNX Runtime) models into <eval-models>/docling/RapidOcr; the Docling layout and table
  models are linked from the product model store (same pinned files).
- <eval-models>/tessdata: tessdata_best ell/eng from the product store, plus the system `configs` and `osd`
  files that Docling's Tesseract CLI engine needs.
"""

from __future__ import annotations

import sys
from pathlib import Path

HF = [
    ("urchade/gliner_multi-v2.1", "443d26d654e0324125a96bebd8e796c14ff2efe6"),
    ("urchade/gliner_multi_pii-v1", "1fcf13e85f4eef5394e1fcd406cf2ca9ea82351d"),
    ("microsoft/mdeberta-v3-base", "main"),
    ("intfloat/multilingual-e5-small", "614241f622f53c4eeff9890bdc4f31cfecc418b3"),
]


def link(dst: Path, src: Path) -> None:
    if dst.is_symlink() or dst.exists():
        return
    dst.symlink_to(src)


def main(eval_models: Path, product_models: Path, sys_tessdata: Path) -> int:
    from huggingface_hub import snapshot_download

    for repo, rev in HF:
        snapshot_download(repo, revision=rev)
        print(f"ok {repo}@{rev[:12]}")
    d = eval_models / "docling"
    d.mkdir(parents=True, exist_ok=True)
    for name in ("docling-project--docling-layout-heron", "docling-project--docling-models"):
        link(d / name, product_models / "docling" / name)
    from docling.utils.model_downloader import download_models

    download_models(
        output_dir=d,
        with_layout=False,
        with_tableformer=False,
        with_form_field_classifier=False,
        with_code_formula=False,
        with_picture_classifier=False,
        with_easyocr=False,
        with_rapidocr=True,
        rapidocr_models=["onnxruntime:iso:el"],
    )
    print("ok docling rapidocr")
    t = eval_models / "tessdata"
    t.mkdir(parents=True, exist_ok=True)
    for lang in ("ell", "eng"):
        link(t / f"{lang}.traineddata", product_models / "tessdata" / f"{lang}.traineddata")
    link(t / "configs", sys_tessdata / "configs")
    link(t / "osd.traineddata", sys_tessdata / "osd.traineddata")
    print("ok tessdata")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])))
