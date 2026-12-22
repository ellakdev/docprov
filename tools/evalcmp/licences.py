# SPDX-License-Identifier: EUPL-1.2
"""Licences of every component a candidate uses (code and weights separately, SPDX) and the Annex Β.9 exclusions.

Code licences of Python packages installed in the product environment are cross-checked against their
package metadata (`observed`); components that live only in the candidate environment or outside Python
carry the licence stated by their upstream source, recorded in `source`.
"""

from __future__ import annotations

import importlib.metadata as md
from pathlib import Path
from typing import Any

from tools.evalcmp import common as C

CAP = "licences"
NAME = "licences"

# (id, component, capability, code SPDX, weights SPDX or "none", package for metadata check, source)
COMPONENTS: list[tuple[str, str, str, str, str, str, str]] = [
    ("glossapi", "glossAPI", "L2", "EUPL-1.2", "none", "glossapi", "package metadata"),
    ("docling", "Docling and docling-core", "L2 L3", "MIT", "none", "docling", "package metadata"),
    (
        "docling-layout-heron",
        "Docling layout (heron) weights",
        "L2 L3",
        "MIT",
        "Apache-2.0",
        "",
        "model card, docling-project/docling-layout-heron",
    ),
    (
        "docling-tableformer",
        "Docling TableFormer weights",
        "L3",
        "MIT",
        "CDLA-Permissive-2.0",
        "",
        "model card, ds4sd/docling-models",
    ),
    ("pypdfium2", "pypdfium2 (PDFium)", "L2", "Apache-2.0 OR BSD-3-Clause", "none", "pypdfium2", "package metadata"),
    ("tesseract", "Tesseract 5 and pytesseract", "L2", "Apache-2.0", "none", "pytesseract", "upstream LICENSE"),
    ("tessdata-best", "tessdata_best ell, eng", "L2", "Apache-2.0", "Apache-2.0", "", "tesseract-ocr/tessdata_best"),
    (
        "tessdata-fast",
        "tessdata_fast ell, eng (distribution packages)",
        "L2",
        "Apache-2.0",
        "Apache-2.0",
        "",
        "tesseract-ocr/tessdata_fast",
    ),
    (
        "rapidocr",
        "RapidOCR with ONNX Runtime",
        "L2",
        "Apache-2.0",
        "Apache-2.0",
        "rapidocr",
        "package metadata; PP-OCR models Apache-2.0 (PaddleOCR)",
    ),
    ("onnxruntime", "ONNX Runtime", "L2", "MIT", "none", "", "upstream LICENSE"),
    (
        "scikit-learn",
        "scikit-learn (TF-IDF, logistic regression)",
        "L1",
        "BSD-3-Clause",
        "none",
        "scikit-learn",
        "package metadata",
    ),
    (
        "multilingual-e5-small",
        "intfloat/multilingual-e5-small",
        "L1",
        "Apache-2.0",
        "MIT",
        "",
        "model card; code via transformers",
    ),
    ("xlm-roberta-base", "FacebookAI/xlm-roberta-base", "L1", "Apache-2.0", "MIT", "", "model card"),
    (
        "transformers",
        "Hugging Face transformers",
        "L1 L3 L4 L6",
        "Apache-2.0",
        "none",
        "transformers",
        "package metadata",
    ),
    ("torch", "PyTorch (CPU)", "L1 L3 L4 L6", "BSD-3-Clause", "none", "", "upstream LICENSE"),
    ("gliner", "GLiNER library", "L3 L4 L6", "Apache-2.0", "none", "", "upstream LICENSE"),
    ("gliner-multi-v2.1", "urchade/gliner_multi-v2.1", "L3 L4", "Apache-2.0", "Apache-2.0", "", "model card"),
    ("gliner-multi-pii-v1", "urchade/gliner_multi_pii-v1", "L6", "Apache-2.0", "Apache-2.0", "", "model card"),
    (
        "python-stdnum",
        "python-stdnum (check digits)",
        "L4 L5",
        "LGPL-2.1-or-later",
        "none",
        "python-stdnum",
        "package metadata",
    ),
    (
        "presidio",
        "Presidio analyzer (own recognisers only)",
        "L6",
        "MIT",
        "none",
        "presidio-analyzer",
        "package metadata",
    ),
    ("jsonschema", "jsonschema", "L5 L7", "MIT", "none", "jsonschema", "package metadata"),
    ("ai4evidence", "AI4Evidence stages, rules, templates", "L1-L8", "EUPL-1.2", "none", "", "this repository"),
    ("semic-core-business", "SEMIC Core Business Vocabulary 2.2.0", "L8", "CC-BY-4.0", "none", "", "vocabulary files"),
    ("mapping-table", "Project mapping table (SSSOM)", "L8", "CC-BY-4.0", "none", "", "config/mapping.sssom.tsv"),
]

EXCLUDED: list[dict[str, str]] = [
    {
        "component": "Greek language-processing models under CC BY-NC-SA (incl. the framework's default Greek models)",
        "licence": "CC-BY-NC-SA-3.0",
        "reason": "Non-commercial: not usable by public administration (Β.9).",
    },
    {
        "component": "Extraction model weights under CC BY-NC-SA",
        "licence": "CC-BY-NC-SA-4.0",
        "reason": "Non-commercial (Β.9).",
    },
    {
        "component": "Greek legal named-entity dataset",
        "licence": "CC-BY-NC-SA-4.0",
        "reason": "Non-commercial: cannot train shipped models on it (Β.9).",
    },
    {
        "component": "Greek pre-trained language model without a declared licence",
        "licence": "NOASSERTION",
        "reason": "No declared licence; pending clarification (Β.9).",
    },
    {
        "component": "PDF reading library under network copyleft",
        "licence": "AGPL-3.0-only",
        "reason": "Network copyleft where a permissively licensed equivalent (pypdfium2) exists (Β.9).",
    },
    {
        "component": "Vision-language OCR models (glossAPI's VLM path)",
        "licence": "NOASSERTION",
        "reason": "Block-level coordinates only, cannot support Λ7; the existing path adds a network-copyleft "
        "component (Β.1).",
    },
]


def observed(pkg: str) -> str | None:
    if not pkg:
        return None
    try:
        m = md.metadata(pkg)
    except md.PackageNotFoundError:
        return None
    return str(m.get("License-Expression") or (m.get("License") or "").strip() or "")[:80] or None


def run(out_dir: Path, quick: bool = False) -> dict[str, Any]:
    comps = []
    for cid, name, caps, code, weights, pkg, src in COMPONENTS:
        comps.append(
            {
                "id": cid,
                "component": name,
                "capabilities": caps.split(),
                "licences": {"code": code, "weights": weights},
                "observed": observed(pkg),
                "source": src,
            }
        )
    return {
        "capability": CAP,
        "title": "Licences",
        "meta": C.meta("test", quick=quick),
        "components": comps,
        "excluded": EXCLUDED,
        "rules": [
            "No non-commercial (NC) licence for code, weights or training data.",
            "No network copyleft (AGPL) where a permissive equivalent exists.",
            "No component without a declared licence.",
            "Weak copyleft (LGPL) used only as an unmodified dependency.",
        ],
    }
