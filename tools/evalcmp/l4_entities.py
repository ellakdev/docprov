# SPDX-License-Identifier: EUPL-1.2
"""Λ4 · Entity recognition (Σ3): shipped rule recognisers vs zero-shot NER (GLiNER multi), on the test split.

Gold entities are derived from the labelled fields (gold.py). A prediction matches a gold entity of the same
type on the same page: strictly when the boxes' IoU ≥ 0.5, partially when they overlap at all. Normalised-value
accuracy: among strict matches, the predicted normalised value equals the label's normalised (or printed)
value after case and whitespace folding.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from tools.evalcmp import common as C
from tools.evalcmp import gold, zeroshot

CAP = "L4"
NAME = "l4_entities"
IOU_STRICT = 0.5

# GLiNER label → entity type (Π1.1 Annex A types)
GLINER_LABELS = {
    "person": "PERSON",
    "organization": "ORGANIZATION",
    "address": "LOCATION",
    "location": "LOCATION",
    "date": "DATE",
    "tax identification number": "IDENTIFIER",
    "identity card number": "IDENTIFIER",
    "social security number": "IDENTIFIER",
    "iban": "IDENTIFIER",
    "registry number": "IDENTIFIER",
    "protocol number": "DOCUMENT_NUMBER",
    "amount of money": "MONETARY_AMOUNT",
}


def shipped(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    out = {}
    for r in rows:
        ents = (C.pipeline(C.SET_DIR / r["file"])["layers"].get("entities") or {}).get("entities", [])
        preds = []
        for e in ents:
            for reg in e.get("provenance", {}).get("regions", [])[:1]:
                preds.append(
                    {
                        "type": e["type"],
                        "page": reg["page"],
                        "bbox": reg["bbox"],
                        "normalized": e.get("normalized_value"),
                        "text": e.get("text"),
                        "confidence": e.get("confidence"),
                    }
                )
        out[r["id"]] = preds
    return out


def gliner(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    sp = zeroshot.spans(zeroshot.GLINER_MULTI, list(GLINER_LABELS), rows)
    return {
        rid: [
            {
                "type": GLINER_LABELS[s["label"]],
                "page": s["page"],
                "bbox": s["bbox"],
                "normalized": s["text"],
                "text": s["text"],
                "confidence": s["score"],
            }
            for s in ss
        ]
        for rid, ss in sp.items()
    }


def match_doc(preds: list[dict[str, Any]], golds: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One record per entity type present in preds or golds: counts for strict and partial matching."""
    recs = []
    for t in gold.ENTITY_TYPES:
        p = [x for x in preds if x["type"] == t]
        g = [x for x in golds if x["type"] == t]
        if not p and not g:
            continue
        rec = {"type": t}
        for mode in ("strict", "partial"):

            def hit(a, b, mode=mode):
                if a["page"] != b["page"]:
                    return False
                return (
                    C.iou(a["bbox"], b["bbox"]) >= IOU_STRICT if mode == "strict" else C.overlaps(a["bbox"], b["bbox"])
                )

            rec[f"tp_p_{mode}"] = sum(any(hit(a, b) for b in g) for a in p)
            rec[f"tp_g_{mode}"] = sum(any(hit(a, b) for a in p) for b in g)
        rec["n_pred"], rec["n_gold"] = len(p), len(g)
        nv_ok = nv_n = 0
        for b in g:
            m = [a for a in p if a["page"] == b["page"] and C.iou(a["bbox"], b["bbox"]) >= IOU_STRICT]
            if m:
                nv_n += 1
                want = {C.norm_value(b.get("normalized")), C.norm_value(b.get("value"))} - {None}
                nv_ok += int(
                    any(C.norm_value(a.get("normalized")) in want or C.norm_value(a.get("text")) in want for a in m)
                )
        rec["nv_ok"], rec["nv_n"] = nv_ok, nv_n
        recs.append(rec)
    return recs


def compute(items: list[dict[str, Any]]) -> dict[str, tuple[Any, int]]:
    out: dict[str, tuple[Any, int]] = {}
    np_ = sum(i["n_pred"] for i in items)
    ng = sum(i["n_gold"] for i in items)
    for mode in ("strict", "partial"):
        tpp = sum(i[f"tp_p_{mode}"] for i in items)
        tpg = sum(i[f"tp_g_{mode}"] for i in items)
        p, r = C.ratio(tpp, np_), C.ratio(tpg, ng)
        f = round(2 * p * r / (p + r), 4) if p and r else 0.0 if (p == 0 or r == 0) else None
        out[f"precision_{mode}"] = (p, np_)
        out[f"recall_{mode}"] = (r, ng)
        out[f"f1_{mode}"] = (f, ng)
    out["normalized_value_accuracy"] = (
        C.ratio(sum(i["nv_ok"] for i in items), sum(i["nv_n"] for i in items)),
        sum(i["nv_n"] for i in items),
    )
    return out


def run(out_dir: Path, quick: bool = False) -> dict[str, Any]:
    rows = [r for r in C.split_rows("test", quick=quick) if not C.is_unrelated(r)]
    golds = {r["id"]: gold.entities(C.labels(r)) for r in rows}
    preds: dict[str, dict[str, list[dict[str, Any]]]] = {"rules": shipped(rows)}
    cands = [
        C.candidate(
            "rules",
            "Rule recognisers: check digits, schemes, dates, amounts, label anchors (shipped)",
            "shipped",
            "EUPL-1.2 AND LGPL-2.1-or-later",
            "none",
            component="ai4evidence + python-stdnum",
            selected=True,
            coverage="AFM/AMKA/IBAN/ADT/GEMI with check digits, dates, amounts, label-anchored names, "
            "organisations and places; Greek and English labels; word boxes.",
        )
    ]
    try:
        preds["gliner-multi"] = gliner(rows)
        cands.append(
            C.candidate(
                "gliner-multi",
                "GLiNER multi v2.1 zero-shot NER",
                "alternative",
                "Apache-2.0",
                "Apache-2.0",
                component="gliner 0.2.30",
                revision=zeroshot.GLINER_MULTI[1],
                coverage="Multilingual (mDeBERTa backbone); any label set; no check digits; spans "
                "mapped to word boxes; separate Python 3.14 environment.",
            )
        )
    except RuntimeError as exc:
        cands.append(
            C.candidate(
                "gliner-multi",
                "GLiNER multi v2.1 zero-shot NER",
                "alternative",
                "Apache-2.0",
                "Apache-2.0",
                status="not_measured",
                reason=str(exc)[:300],
            )
        )
    cands.append(
        C.candidate(
            "ner-finetune",
            "Multilingual encoder fine-tuned for NER (Annex Β.4)",
            "alternative",
            "Apache-2.0",
            "MIT",
            status="not_measured",
            reason="Needs NER training data under a usable licence: the Greek legal NER set is NC "
            "(excluded, Β.9) and the synthetic labels cover template fields only, so a "
            "fine-tuned model would learn the generator, not entity recognition.",
        )
    )
    metrics = []
    for cid, pd in preds.items():
        items = []
        for r in rows:
            for rec in match_doc(pd.get(r["id"], []), golds[r["id"]]):
                items.append({**rec, "stratum": C.stratum(r)})
        metrics += C.rows_by_strata(cid, items, compute, skip_keys=("layout",))
        for t in gold.ENTITY_TYPES:
            ti = [i for i in items if i["type"] == t]
            if ti:
                metrics += C.rows_by_strata(
                    cid, ti, compute, extra={"entity_type": t}, skip_keys=("layout", "level", "text_source")
                )
    return {
        "capability": CAP,
        "title": "Λ4 Entity recognition",
        "unit": "entity",
        "gold": "Derived from labelled fields by field name; unlabelled printed values count as false positives.",
        "meta": C.meta(
            "test",
            {
                "model:gliner_multi-v2.1": {
                    "revision": zeroshot.GLINER_MULTI[1],
                    "source": f"huggingface.co/{zeroshot.GLINER_MULTI[0]}",
                }
            },
            quick=quick,
        ),
        "candidates": cands,
        "metrics": metrics,
        "strata_not_applicable": {"layout": "Σ3 is identical in Δ1 and Δ3 and skipped by a Δ2 gate; see Layouts."},
        "selection": {
            "selected": "rules",
            "justification": (
                f"Rule recognisers reach strict F1 {C.pct(C.overall(metrics, 'rules', 'f1_strict'))} and "
                f"normalised-value accuracy {C.pct(C.overall(metrics, 'rules', 'normalized_value_accuracy'))}; "
                f"zero-shot GLiNER reaches {C.pct(C.overall(metrics, 'gliner-multi', 'f1_strict'))} and "
                f"{C.pct(C.overall(metrics, 'gliner-multi', 'normalized_value_accuracy'))}. "
                "Rules validate check digits, "
                "which identifiers require, run in milliseconds and need no model. A fine-tuned NER model is not "
                "measured: no suitably licensed Greek NER training data exists, and the labelled set covers template "
                "fields only."
            ),
        },
    }
