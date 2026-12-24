# SPDX-License-Identifier: EUPL-1.2
"""Classification stage → layer `classification`.

One type per file from `config/document_types.yaml`. Words in the bottom margin of each page and lines
matching the configured patterns (synthetic footer, stamps) are dropped before features, so the model
cannot learn them. `unknown` when the best class is the "other" class or below `unknown_below`.
"""

from pathlib import Path
from typing import Any

from ai4evidence import __version__, paths
from ai4evidence.classify import OTHER, Classifier, ModelError, features_text
from ai4evidence.stagekit import Context
from ai4evidence.textview import config_dir, load_yaml
from ai4evidence.thresholds import Thresholds, status

STAGE = "classification"
REQUIRES = ("text",)
COMPONENT = "tfidf-logreg"


def _model_path(cfg: dict[str, Any]) -> Path:
    p = Path(cfg["model"]["path"])
    if p.is_absolute():
        return p
    in_home = paths.root() / p
    if in_home.exists():
        return in_home
    return paths.package_file(p) or in_home


def run(ctx: Context) -> dict[str, Any]:
    cfg = ctx.config
    cdir = config_dir(ctx.config_path)
    types = list((load_yaml(cdir / "document_types.yaml").get("types") or {}).keys())
    th = Thresholds.load(cdir)
    try:
        clf = Classifier.load(_model_path(cfg), cfg["model"].get("sha256"))
    except (ModelError, KeyError, OSError) as exc:
        raise RuntimeError("classifier model unavailable") from exc
    text_layer = ctx.layer("text")
    margin = float(cfg.get("bottom_margin_pt", 50))
    text = features_text(text_layer, bottom_margin=margin, drop_patterns=cfg.get("drop_lines_matching", []))
    used = [p["page"] for p in text_layer["pages"] if p.get("words")]
    regions = [
        {"page": p["page"], "bbox": [0.0, 0.0, round(p["width"], 2), round(p["height"] - margin, 2)]}
        for p in text_layer["pages"]
        if p["page"] in used
    ] or [{"page": 1, "bbox": [0.0, 0.0, 1.0, 1.0]}]
    ranked = [(c, p) for c, p in clf.predict(text) if c in types or c == OTHER] if text.strip() else []
    meta = {
        "stage": STAGE,
        "component": COMPONENT,
        "version": __version__,
        "model_revisions": {"doc-type-classifier": f"sha256:{cfg['model'].get('sha256', 'unknown')}"},
    }
    prov = {"stage": STAGE, "component": COMPONENT, "regions": regions}
    alternatives = [{"code": c, "confidence": round(p, 4)} for c, p in ranked if c != OTHER][:3]
    if not ranked or ranked[0][0] == OTHER or ranked[0][1] < th.unknown_below():
        conf = ranked[0][1] if ranked and ranked[0][0] == OTHER else 1.0 - (ranked[0][1] if ranked else 0.0)
        return {
            "code": "unknown",
            "confidence": round(conf, 4),
            "alternatives": alternatives,
            "pages": used,
            "provenance": prov,
            "meta": meta,
        }
    code, conf = ranked[0]
    return {
        "code": code,
        "confidence": round(conf, 4),
        "status": status(conf, th.document_type(code)),
        "alternatives": alternatives[1:4],
        "pages": used,
        "provenance": prov,
        "meta": meta,
    }
