# SPDX-License-Identifier: EUPL-1.2
"""Train the document-type classifier on the dev split and write it with its SHA-256.

Usage: train_classifier.py [--set fixtures/generated] [--out src/ai4evidence/resources/doc-type-classifier.json]

Training documents: every core and realism-layout document of the dev split (label = its type) and every
unrelated document of the dev split (label = the "other" class). The realism layouts follow the label
wording and structure of issued certificates, so the model does not only learn the original synthetic layouts.
The test split is never read. The digest is written into config/stages/classification.yaml (`model.sha256`).
"""

import argparse
import collections
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "tools"))

import yaml  # noqa: E402

import textcache  # noqa: E402
from ai4evidence.classify import OTHER, dumps, features_text, sha256, train  # noqa: E402

CLASSIFICATION_CFG = REPO / "config" / "stages" / "classification.yaml"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", default=str(REPO / "fixtures" / "generated"))
    ap.add_argument("--out", default=str(REPO / "src" / "ai4evidence" / "resources" / "doc-type-classifier.json"))
    a = ap.parse_args()
    set_dir = Path(a.set)
    types = list(yaml.safe_load((REPO / "config" / "document_types.yaml").read_text(encoding="utf-8"))["types"])
    rows = []
    for r in textcache.manifest(set_dir):
        if r.get("split") != "dev":
            continue
        if r["file"].startswith(("core/", "realism/")) and r["doc_type"] in types:
            rows.append((r["file"], r["doc_type"]))
        elif r["file"].startswith("unrelated/"):
            rows.append((r["file"], OTHER))
    rows.sort()
    cfg = yaml.safe_load(CLASSIFICATION_CFG.read_text(encoding="utf-8"))
    wds = textcache.map_parallel(lambda r: textcache.text_workdoc(set_dir / r[0]), rows)
    texts, labels = [], []
    for (_, label), wd in zip(rows, wds, strict=True):
        if wd is None:
            continue
        texts.append(
            features_text(
                wd["layers"]["text"],
                bottom_margin=float(cfg.get("bottom_margin_pt", 50)),
                drop_patterns=cfg.get("drop_lines_matching", []),
            )
        )
        labels.append(label)
    model = train(texts, labels)
    model["training"] = {
        "split": "dev",
        "documents": len(texts),
        "per_class": dict(sorted(collections.Counter(labels).items())),
    }
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(dumps(model))
    digest = sha256(out)
    CLASSIFICATION_CFG.write_text(
        re.sub(r'(?m)^(  sha256: )"[0-9a-f]*"', rf'\g<1>"{digest}"', CLASSIFICATION_CFG.read_text(encoding="utf-8")),
        encoding="utf-8",
    )
    print(f"trained on {len(texts)} documents: {model['training']['per_class']}")
    print(f"{out.relative_to(REPO)} sha256:{digest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
