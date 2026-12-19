# SPDX-License-Identifier: EUPL-1.2
"""Λ6 · Personal-data detection and marking (Σ5), on the test split.

Gold: every labelled value with a personal-data category (gold.py maps the label categories onto
config/personal_data.yaml). A gold value is found when a mark on the same page overlaps its box. `recall` counts
it whatever the mark's category (the protection goal: no personal value left unmarked); `recall_same_category`
also requires the right category. `precision`: share of marks that overlap a labelled personal value
(unlabelled personal data on the page, if any, counts against precision). `missed`: gold values not found,
counted per category.

Candidates: the shipped Presidio framework with our own recognisers and the Σ3/Σ4 person context; zero-shot PII
(GLiNER multi PII v1, whose declared languages do not include Greek); and the union of both.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from tools.evalcmp import common as C
from tools.evalcmp import gold, zeroshot

CAP = "L6"
NAME = "l6_personal_data"

GLINER_PII = {
    "person": "name",
    "tax identification number": "tax_identifier",
    "address": "address",
    "date of birth": "date_of_birth",
    "place of birth": "address",
    "email": "contact",
    "phone number": "contact",
    "identity card number": "national_identifier",
    "social security number": "social_security_number",
    "iban": "financial_account",
}
CATEGORIES = [
    "name",
    "tax_identifier",
    "address",
    "date_of_birth",
    "contact",
    "national_identifier",
    "social_security_number",
    "financial_account",
]


def shipped(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    out = {}
    for r in rows:
        marks = (C.pipeline(C.SET_DIR / r["file"])["layers"].get("personal_data") or {}).get("marks", [])
        out[r["id"]] = [
            {"category": m["category"], "page": reg["page"], "bbox": reg["bbox"]}
            for m in marks
            for reg in m.get("provenance", {}).get("regions", [])
        ]
    return out


def gliner(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    sp = zeroshot.spans(zeroshot.GLINER_PII, list(GLINER_PII), rows)
    return {
        rid: [{"category": GLINER_PII[s["label"]], "page": s["page"], "bbox": s["bbox"]} for s in ss]
        for rid, ss in sp.items()
    }


def doc_items(marks: list[dict[str, Any]], golds: list[dict[str, Any]], r: dict[str, Any]) -> list[dict[str, Any]]:
    st = C.stratum(r)
    items = []
    for g in golds:
        hits = [m for m in marks if m["page"] == g["page"] and C.overlaps(m["bbox"], g["bbox"])]
        items.append(
            {
                "stratum": st,
                "kind": "gold",
                "category": g["category"],
                "found": bool(hits),
                "found_same": any(m["category"] == g["category"] for m in hits),
            }
        )
    for m in marks:
        hit = any(m["page"] == g["page"] and C.overlaps(m["bbox"], g["bbox"]) for g in golds)
        items.append({"stratum": st, "kind": "mark", "category": m["category"], "hit": hit})
    return items


def compute(items: list[dict[str, Any]]) -> dict[str, tuple[Any, int]]:
    g = [i for i in items if i["kind"] == "gold"]
    m = [i for i in items if i["kind"] == "mark"]
    return {
        "recall": (C.ratio(sum(i["found"] for i in g), len(g)), len(g)),
        "recall_same_category": (C.ratio(sum(i["found_same"] for i in g), len(g)), len(g)),
        "precision": (C.ratio(sum(i["hit"] for i in m), len(m)), len(m)),
        "missed": (sum(not i["found"] for i in g), len(g)),
    }


def run(out_dir: Path, quick: bool = False) -> dict[str, Any]:
    rows = C.split_rows("test", quick=quick)
    golds = {r["id"]: gold.personal_data(C.labels(r)) for r in rows}
    preds = {"presidio-own": shipped(rows)}
    cands = [
        C.candidate(
            "presidio-own",
            "Presidio analyzer with own pattern recognisers, Σ3 entities and Σ4 person context (shipped)",
            "shipped",
            "MIT AND EUPL-1.2",
            "none",
            component="presidio-analyzer",
            selected=True,
            coverage="Greek and English; categories from config; no NC models (Presidio's default Greek "
            "models are excluded, Β.9); marks stay when below threshold.",
        )
    ]
    try:
        preds["gliner-pii"] = gliner(rows)
        preds["union"] = {rid: preds["presidio-own"][rid] + preds["gliner-pii"][rid] for rid in preds["presidio-own"]}
        cands += [
            C.candidate(
                "gliner-pii",
                "GLiNER multi PII v1 zero-shot",
                "alternative",
                "Apache-2.0",
                "Apache-2.0",
                component="gliner 0.2.30",
                revision=zeroshot.GLINER_PII[1],
                coverage="Declared languages en, fr, de, es, pt, it (not Greek); spans mapped to word boxes; "
                "separate Python 3.14 environment.",
            ),
            C.candidate(
                "union",
                "Shipped marks ∪ GLiNER PII marks",
                "alternative",
                "MIT AND EUPL-1.2 AND Apache-2.0",
                "Apache-2.0",
                component="presidio-analyzer + gliner",
                coverage="As both; a value is marked if either marks it.",
            ),
        ]
    except RuntimeError as exc:
        for cid, name in (
            ("gliner-pii", "GLiNER multi PII v1 zero-shot"),
            ("union", "Shipped marks ∪ GLiNER PII marks"),
        ):
            cands.append(
                C.candidate(
                    cid, name, "alternative", "Apache-2.0", "Apache-2.0", status="not_measured", reason=str(exc)[:300]
                )
            )
    metrics = []
    for cid, pd in preds.items():
        items = []
        for r in rows:
            items += doc_items(pd.get(r["id"], []), golds[r["id"]], r)
        metrics += C.rows_by_strata(cid, items, compute)
        for cat in CATEGORIES:
            ci = [i for i in items if i["category"] == cat]
            if ci:
                metrics += C.rows_by_strata(
                    cid, ci, compute, extra={"category": cat}, skip_keys=("layout", "level", "text_source")
                )
    rec = C.overall(metrics, "presidio-own", "recall")
    prec = C.overall(metrics, "presidio-own", "precision")
    return {
        "capability": CAP,
        "title": "Λ6 Personal-data detection and marking",
        "unit": "labelled personal value (recall); mark (precision)",
        "meta": C.meta(
            "test",
            {
                "model:gliner_multi_pii-v1": {
                    "revision": zeroshot.GLINER_PII[1],
                    "source": f"huggingface.co/{zeroshot.GLINER_PII[0]}",
                }
            },
            quick=quick,
        ),
        "candidates": cands,
        "metrics": metrics,
        "selection": {
            "selected": "presidio-own",
            "justification": (
                f"The shipped recognisers reach recall {C.pct(rec)} at precision {C.pct(prec)}. GLiNER PII "
                f"reaches recall {C.pct(C.overall(metrics, 'gliner-pii', 'recall'))} at precision "
                f"{C.pct(C.overall(metrics, 'gliner-pii', 'precision'))}, and does not declare Greek among its "
                f"languages; the union raises recall to {C.pct(C.overall(metrics, 'union', 'recall'))} but lowers "
                f"precision to {C.pct(C.overall(metrics, 'union', 'precision'))}. The shipped recognisers are kept: "
                "their marks link to the elements they cover, and every missed category is listed above for "
                "targeted recognisers in Π3, rather than adding a second runtime whose false marks would each need "
                "review."
            ),
        },
    }
