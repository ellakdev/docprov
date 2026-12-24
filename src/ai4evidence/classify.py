# SPDX-License-Identifier: EUPL-1.2
"""Document-type classifier: TF-IDF character n-grams + logistic regression (scikit-learn).

The trained model is stored as JSON (vocabulary, idf, coefficients), not as a pickle: loading it runs
no code, and its SHA-256 is checked against the stage configuration before use.
"""

import hashlib
import json
import re
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

FORMAT = "ai4evidence-tfidf-logreg/1"
OTHER = "_other"
VECTORIZER: dict[str, Any] = {
    "analyzer": "char_wb",
    "ngram_range": [3, 5],
    "lowercase": True,
    "strip_accents": "unicode",
    "sublinear_tf": True,
    "min_df": 2,
    "max_features": 6000,
}


class ModelError(Exception):
    pass


def features_text(text_layer: dict[str, Any], *, bottom_margin: float, drop_patterns: list[str]) -> str:
    """Text the classifier sees: words above the bottom margin, minus lines matching `drop_patterns`."""
    pats = [re.compile(p, re.IGNORECASE) for p in drop_patterns]
    out: list[str] = []
    for page in text_layer.get("pages", []):
        limit = page["height"] - bottom_margin
        by_id = {w["id"]: w for w in page.get("words", [])}
        for line in page.get("lines", []):
            words = [by_id[i] for i in line["word_ids"] if i in by_id and by_id[i]["bbox"][3] <= limit]
            text = " ".join(w["text"] for w in words)
            if text and not any(p.search(text) for p in pats):
                out.append(text)
    return "\n".join(out)


def train(texts: list[str], labels: list[str], *, c: float = 10.0) -> dict[str, Any]:
    params = dict(VECTORIZER)
    vec = TfidfVectorizer(**{**params, "ngram_range": tuple(params["ngram_range"])})
    x = vec.fit_transform(texts)
    clf = LogisticRegression(alpha=1.0 / c, max_iter=5000, class_weight="balanced")
    clf.fit(x, labels)
    vocab = {t: int(i) for t, i in sorted(vec.vocabulary_.items(), key=lambda kv: kv[1])}
    return {
        "format": FORMAT,
        "classes": [str(k) for k in clf.classes_],
        "vectorizer": {**params, "vocabulary": vocab, "idf": [round(float(v), 6) for v in vec.idf_]},
        "coef": [[round(float(v), 6) for v in row] for row in clf.coef_],
        "intercept": [round(float(v), 6) for v in clf.intercept_],
    }


def dumps(model: dict[str, Any]) -> bytes:
    return (json.dumps(model, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Classifier:
    def __init__(self, model: dict[str, Any]):
        if model.get("format") != FORMAT:
            raise ModelError("unsupported model format")
        v = model["vectorizer"]
        params = {k: v[k] for k in VECTORIZER}
        params["ngram_range"] = tuple(params["ngram_range"])
        self.vec = TfidfVectorizer(**params, vocabulary=v["vocabulary"])
        self.vec.idf_ = np.asarray(v["idf"], dtype=float)
        self.classes = list(model["classes"])
        self.coef = np.asarray(model["coef"], dtype=float)
        self.intercept = np.asarray(model["intercept"], dtype=float)

    @classmethod
    def load(cls, path: Path, expected_sha256: str | None) -> Classifier:
        if expected_sha256 and sha256(path) != expected_sha256:
            raise ModelError("model digest mismatch")
        return cls(json.loads(path.read_text(encoding="utf-8")))

    def predict(self, text: str) -> list[tuple[str, float]]:
        """Classes with probabilities, best first."""
        x = self.vec.transform([text])
        scores = np.asarray(x @ self.coef.T).ravel() + self.intercept
        if len(self.classes) == 2:  # binary logistic regression has one row of coefficients
            p1 = 1.0 / (1.0 + np.exp(-scores[0]))
            probs = np.array([1.0 - p1, p1])
        else:
            e = np.exp(scores - scores.max())
            probs = e / e.sum()
        order = np.argsort(-probs, kind="stable")
        return [(self.classes[i], float(probs[i])) for i in order]
