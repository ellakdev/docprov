# SPDX-License-Identifier: EUPL-1.2
"""Λ1 · Document classification (Σ2): candidates trained on the development split, scored on the test split.

All candidates see the same input text (Σ1 words with the bottom margin and synthetic-footer lines dropped,
as the shipped stage does) and the same decision rule: `unknown` when the best class is the "other" class or
its score is below `document_type.unknown_below`; otherwise the type, `accepted` when the score reaches the
type threshold and `below_threshold` otherwise.

Candidates:
- tfidf-logreg (shipped): the committed model, read from the pipeline's classification layer.
- e5small-embed-logreg: frozen multilingual-e5-small sentence embeddings + logistic regression.
- e5small-finetune: multilingual-e5-small fine-tuned end to end (CPU, fixed seed).
"""

from __future__ import annotations

import os
import random
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import yaml
from tools.evalcmp import common as C

CAP = "L1"
NAME = "l1_classification"
E5 = "intfloat/multilingual-e5-small"
E5_REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"
MAX_LEN = 256
SEED = 0


def _cfg() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load((C.REPO / "config" / "stages" / "classification.yaml").read_text("utf-8"))
    return data


def types() -> list[str]:
    return list(yaml.safe_load((C.REPO / "config" / "document_types.yaml").read_text("utf-8"))["types"])


def features(text_layer: dict[str, Any]) -> str:
    from ai4evidence.classify import features_text

    cfg = _cfg()
    return features_text(
        text_layer,
        bottom_margin=float(cfg.get("bottom_margin_pt", 50)),
        drop_patterns=cfg.get("drop_lines_matching", []),
    )


def training_rows() -> list[tuple[dict[str, Any], str]]:
    """Exactly the shipped classifier's training rows (tools/train_classifier.py): dev core + realism + unrelated."""
    from ai4evidence.classify import OTHER

    ts = set(types())
    rows = []
    for r in C.manifest_rows():
        if r.get("split") != "dev":
            continue
        if r["file"].startswith(("core/", "realism/")) and r.get("doc_type") in ts:
            rows.append((r, str(r["doc_type"])))
        elif r["file"].startswith("unrelated/"):
            rows.append((r, OTHER))
    return sorted(rows, key=lambda x: x[0]["file"])


def text_of(path: Path) -> str:
    wd = C.textcache.text_workdoc(path)
    return features(wd["layers"]["text"]) if wd else ""


def decide(ranked: list[tuple[str, float]]) -> tuple[str, float, str | None]:
    """The shipped decision rule → (code, confidence, status or None for unknown)."""
    from ai4evidence.classify import OTHER

    th = C.thresholds_config()["document_type"]
    allowed = set(types()) | {OTHER}
    ranked = [(c, p) for c, p in ranked if c in allowed]
    if not ranked or ranked[0][0] == OTHER or ranked[0][1] < float(th["unknown_below"]):
        return "unknown", 0.0, None
    code, conf = ranked[0]
    thr = float((th.get("per_type") or {}).get(code, th["default"]))
    return code, conf, "accepted" if conf >= thr else "below_threshold"


# -- e5 candidates ----------------------------------------------------------------------------------------
def _torch_setup():
    import torch

    torch.manual_seed(SEED)
    random.seed(SEED)
    torch.set_num_threads(min(4, os.cpu_count() or 1))
    return torch


def _tok_model():
    from transformers import AutoModel, AutoTokenizer

    tok = AutoTokenizer.from_pretrained(E5, revision=E5_REVISION)
    model = AutoModel.from_pretrained(E5, revision=E5_REVISION)
    return tok, model


def _embed(tok, model, texts: list[str]):
    torch = _torch_setup()
    model.eval()
    out = []
    with torch.no_grad():
        for i in range(0, len(texts), 16):
            batch = tok(
                ["query: " + t for t in texts[i : i + 16]],
                padding=True,
                truncation=True,
                max_length=MAX_LEN,
                return_tensors="pt",
            )
            h = model(**batch).last_hidden_state
            m = batch["attention_mask"].unsqueeze(-1).float()
            v = (h * m).sum(1) / m.sum(1)
            out.append(torch.nn.functional.normalize(v, dim=-1))
    return torch.cat(out).numpy()


class EmbedLogReg:
    id = "e5small-embed-logreg"

    def __init__(self, texts: list[str], labels: list[str]):
        from sklearn.linear_model import LogisticRegression

        self.tok, self.model = _tok_model()
        x = _embed(self.tok, self.model, texts)
        self.clf = LogisticRegression(C=10.0, max_iter=5000, random_state=SEED).fit(x, labels)

    def predict(self, texts: list[str]) -> list[list[tuple[str, float]]]:
        probs = self.clf.predict_proba(_embed(self.tok, self.model, texts))
        cls = list(self.clf.classes_)
        return [sorted(zip(cls, map(float, p), strict=True), key=lambda x: -x[1]) for p in probs]


class FineTune:
    id = "e5small-finetune"
    EPOCHS = 4

    def __init__(self, texts: list[str], labels: list[str]):
        torch = _torch_setup()
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        self.classes = sorted(set(labels))
        idx = {c: i for i, c in enumerate(self.classes)}
        cache = (
            C.CACHE
            / "l1"
            / f"finetune-{E5_REVISION[:12]}-{C.sha256_file(C.REPO / 'fixtures' / 'manifest.lock.json')[:12]}"
        )
        self.tok = AutoTokenizer.from_pretrained(E5, revision=E5_REVISION)
        if (cache / "config.json").exists():
            self.model = AutoModelForSequenceClassification.from_pretrained(cache)
            return
        self.model = AutoModelForSequenceClassification.from_pretrained(
            E5, revision=E5_REVISION, num_labels=len(self.classes)
        )
        opt = torch.optim.AdamW(self.model.parameters(), lr=5e-5, weight_decay=0.01)
        data = list(zip(texts, [idx[lab] for lab in labels], strict=True))
        self.model.train()
        for epoch in range(self.EPOCHS):
            random.Random(SEED + epoch).shuffle(data)
            for i in range(0, len(data), 8):
                b = data[i : i + 8]
                enc = self.tok(
                    ["query: " + t for t, _ in b],
                    padding=True,
                    truncation=True,
                    max_length=MAX_LEN,
                    return_tensors="pt",
                )
                loss = self.model(**enc, labels=torch.tensor([y for _, y in b])).loss
                loss.backward()
                opt.step()
                opt.zero_grad()
            C.log(f"Λ1 fine-tune epoch {epoch + 1}/{self.EPOCHS} loss {float(loss):.4f}")
        cache.mkdir(parents=True, exist_ok=True)
        self.model.save_pretrained(cache)

    def predict(self, texts: list[str]) -> list[list[tuple[str, float]]]:
        torch = _torch_setup()
        self.model.eval()
        out = []
        with torch.no_grad():
            for i in range(0, len(texts), 16):
                enc = self.tok(
                    ["query: " + t for t in texts[i : i + 16]],
                    padding=True,
                    truncation=True,
                    max_length=MAX_LEN,
                    return_tensors="pt",
                )
                probs = torch.softmax(self.model(**enc).logits, dim=-1).numpy()
                for p in probs:
                    out.append(sorted(zip(self.classes, map(float, p), strict=True), key=lambda x: -x[1]))
        return out


def trained_candidates() -> list[Any]:
    rows = training_rows()
    texts = C.map_parallel(lambda r: text_of(C.SET_DIR / r[0]["file"]), rows, workers=4)
    labels = [lab for _, lab in rows]
    keep = [(t, lab) for t, lab in zip(texts, labels, strict=True) if t.strip()]
    tx, lb = [t for t, _ in keep], [lab for _, lab in keep]
    C.log(f"Λ1: training on {len(tx)} dev documents {dict(Counter(lb))}")
    return [EmbedLogReg(tx, lb), FineTune(tx, lb)]


def shipped_ranked(texts: list[str]) -> list[list[tuple[str, float]]]:
    from ai4evidence.classify import Classifier

    cfg = _cfg()
    clf = Classifier.load(C.REPO / cfg["model"]["path"], cfg["model"]["sha256"])
    return [clf.predict(t) if t.strip() else [] for t in texts]


# -- scoring ----------------------------------------------------------------------------------------------
def score_items(preds: list[tuple[str, float, str | None]], rows: list[dict[str, Any]], layout: str = "d1-sequential"):
    items = []
    for (code, conf, st), r in zip(preds, rows, strict=True):
        items.append(
            {"stratum": C.stratum(r, layout), "want": C.expected_type(r), "got": code, "conf": conf, "status": st}
        )
    return items


def compute(items: list[dict[str, Any]]) -> dict[str, tuple[Any, int]]:
    n = len(items)
    correct = sum(i["got"] == i["want"] for i in items)
    classes = sorted({i["want"] for i in items} | {i["got"] for i in items})
    f1s = []
    for c in classes:
        if not any(i["want"] == c for i in items):
            continue
        tp = sum(i["got"] == c and i["want"] == c for i in items)
        fp = sum(i["got"] == c and i["want"] != c for i in items)
        fn = sum(i["got"] != c and i["want"] == c for i in items)
        f1s.append(C.prf(tp, fp, fn)[2] or 0.0)
    acc = [i for i in items if i["status"] == "accepted"]
    typed = [i for i in items if i["status"] is not None]
    return {
        "accuracy": (C.ratio(correct, n), n),
        "macro_f1": (round(sum(f1s) / len(f1s), 4) if f1s else None, n),
        "accepted_precision": (C.ratio(sum(i["got"] == i["want"] for i in acc), len(acc)), len(acc)),
        "below_threshold_share": (
            C.ratio(sum(i["status"] == "below_threshold" for i in typed), len(typed)),
            len(typed),
        ),
        "unknown_share": (C.ratio(sum(i["got"] == "unknown" for i in items), n), n),
    }


def confusion(items: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    m: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for i in items:
        m[i["want"]][i["got"]] += 1
    return {k: dict(sorted(v.items())) for k, v in sorted(m.items())}


def justify(metrics: list[dict[str, Any]]) -> str:
    def g(c: str, m: str) -> str:
        return C.pct(C.overall(metrics, c, m))

    acc = {
        c: C.overall(metrics, c, "accuracy") or 0.0
        for c in ("tfidf-logreg", "e5small-embed-logreg", "e5small-finetune")
    }
    best_alt = max(acc["e5small-embed-logreg"], acc["e5small-finetune"])
    if best_alt > acc["tfidf-logreg"] + 0.01:
        verdict = (
            f"An alternative is more accurate here (+{100 * (best_alt - acc['tfidf-logreg']):.1f} points); the "
            "shipped model is still kept for this interim stage because"
        )
    elif best_alt > acc["tfidf-logreg"]:
        verdict = "The alternatives are within one point of it; the shipped model is kept because"
    else:
        verdict = "The shipped model is at least as accurate on this set, and"
    return (
        f"TF-IDF + logistic regression reaches accuracy {g('tfidf-logreg', 'accuracy')} and macro-F1 "
        f"{g('tfidf-logreg', 'macro_f1')} (accepted precision {g('tfidf-logreg', 'accepted_precision')}); the frozen "
        f"e5-small embeddings reach {g('e5small-embed-logreg', 'accuracy')} / {g('e5small-embed-logreg', 'macro_f1')} "
        f"and the fine-tuned e5-small {g('e5small-finetune', 'accuracy')} / {g('e5small-finetune', 'macro_f1')}. "
        f"{verdict} it needs no model download, runs in milliseconds on CPU, is deterministic and is "
        "retrained from the set in seconds; compare also accepted precision and below-threshold share. The transformer "
        "candidates stay the fallback if real layouts outside the synthetic families lower its accuracy."
    )


def run(out_dir: Path, quick: bool = False) -> dict[str, Any]:
    rows = C.split_rows("test", quick=quick)
    # shipped: the pipeline's own classification layer on the shipped Σ1 output
    shipped = []
    for r in rows:
        layer = C.pipeline(C.SET_DIR / r["file"])["layers"].get("classification") or {}
        code = layer.get("code", "unknown")
        shipped.append((code, float(layer.get("confidence", 0.0)), layer.get("status") if code != "unknown" else None))
    texts = C.map_parallel(lambda r: text_of(C.SET_DIR / r["file"]), rows, workers=4)
    results = {"tfidf-logreg": score_items(shipped, rows)}
    cms = {"tfidf-logreg": confusion(results["tfidf-logreg"])}
    for cand in trained_candidates():
        preds = [
            decide(rk) if t.strip() else ("unknown", 0.0, None)
            for rk, t in zip(cand.predict(texts), texts, strict=True)
        ]
        results[cand.id] = score_items(preds, rows)
        cms[cand.id] = confusion(results[cand.id])
    metrics = []
    for cid, items in results.items():
        metrics += C.rows_by_strata(cid, items, compute, skip_keys=("layout",))
    cands = [
        C.candidate(
            "tfidf-logreg",
            "TF-IDF (character and word n-grams) + logistic regression",
            "shipped",
            "BSD-3-Clause",
            "none",
            component="scikit-learn",
            selected=True,
            coverage="Any language; trained on the project set; CPU; model is a JSON file with a SHA-256 pin.",
        ),
        C.candidate(
            "e5small-embed-logreg",
            "multilingual-e5-small embeddings (frozen) + logistic regression",
            "alternative",
            "Apache-2.0 AND BSD-3-Clause",
            "MIT",
            component="transformers + scikit-learn",
            revision=E5_REVISION,
            coverage="~100 languages incl. Greek; 118M-parameter encoder on CPU.",
        ),
        C.candidate(
            "e5small-finetune",
            "multilingual-e5-small fine-tuned for document type",
            "alternative",
            "Apache-2.0",
            "MIT",
            component="transformers",
            revision=E5_REVISION,
            coverage="~100 languages incl. Greek; first 256 tokens per document; CPU training.",
        ),
    ]
    return {
        "capability": CAP,
        "title": "Λ1 Document classification",
        "unit": "document",
        "meta": C.meta(
            "test",
            {"model:multilingual-e5-small": {"revision": E5_REVISION, "source": f"huggingface.co/{E5}"}},
            quick=quick,
        ),
        "training": {"split": "dev", "documents": len(training_rows())},
        "dataset_composition": C.composition(),
        "candidates": cands,
        "metrics": metrics,
        "confusion_matrices": cms,
        "strata_not_applicable": {"layout": "Σ2 runs in every layout before any routing; Δ1–Δ3 share it."},
        "selection": {"selected": "tfidf-logreg", "justification": justify(metrics)},
    }
