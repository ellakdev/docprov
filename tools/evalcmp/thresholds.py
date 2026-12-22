# SPDX-License-Identifier: EUPL-1.2
"""Thresholds (§1.3, §6.2, §6.5): sweep on the development split and propose values. Never reads the test split.

Per element kind, every candidate threshold t on a 0.05 grid splits the dev elements into accepted
(confidence ≥ t) and below threshold. The proposed value is the smallest t whose accepted precision reaches
the kind's target with at least `MIN_ACCEPTED` accepted elements; if no t reaches it, the t with the highest
accepted precision is proposed and marked `target_reached: false`.

Correctness on dev:
- document type: out-of-fold (5-fold) probabilities of the shipped TF-IDF + logistic regression recipe, since
  the shipped model was trained on the dev split and would be overconfident on it;
- entities: same type, same page, IoU ≥ 0.5 with a labelled field box, and equal normalised value;
- fields: value equal to the labelled one (normalised or printed);
- personal data: overlaps a labelled personal-data box of the same category.
Labels cover the template fields only, so entity and personal-data precision is a lower bound: a correct
element on an unlabelled span counts as wrong.
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any

from tools.evalcmp import common as C
from tools.evalcmp import gold, l1_classification, l3_fields

CAP = "thresholds"
NAME = "thresholds"
GRID = [round(0.05 * i, 2) for i in range(1, 20)]
MIN_ACCEPTED = 10
TARGET = {"document_type": 0.98, "entities": 0.95, "fields": 0.95, "personal_data": 0.90}
FOLDS = 5


def oof_document_type(quick: bool) -> list[dict[str, Any]]:
    from ai4evidence.classify import OTHER, Classifier, train

    rows = l1_classification.training_rows()
    if quick:
        rows = rows[::6]
    texts = C.map_parallel(lambda r: l1_classification.text_of(C.SET_DIR / r[0]["file"]), rows)
    items: list[dict[str, Any]] = []
    for k in range(FOLDS):
        tr = [i for i in range(len(rows)) if i % FOLDS != k and texts[i].strip()]
        te = [i for i in range(len(rows)) if i % FOLDS == k]
        clf = Classifier(train([texts[i] for i in tr], [rows[i][1] for i in tr]))
        for i in te:
            ranked = [x for x in (clf.predict(texts[i]) if texts[i].strip() else []) if x[0] != OTHER]
            code, conf = ranked[0] if ranked else ("unknown", 0.0)
            items.append({"row": rows[i][0], "confidence": conf, "correct": code == rows[i][1]})
    return items


def pipe(r: dict[str, Any]) -> dict[str, Any]:
    return C.pipeline(C.SET_DIR / r["file"], text="cached")["layers"]


def entity_items(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        golds = gold.entities(C.labels(r))
        for e in (pipe(r).get("entities") or {}).get("entities", []):
            reg = (e.get("provenance") or {}).get("regions", [])[:1]
            if not reg:
                continue
            want = [
                g
                for g in golds
                if g["type"] == e["type"] and g["page"] == reg[0]["page"] and C.iou(g["bbox"], reg[0]["bbox"]) >= 0.5
            ]
            if e["type"] == "MONETARY_AMOUNT":
                # Labels keep the printed form (250.000,00), the pipeline a decimal string (250000.00): compare numbers
                num = C.amount(e.get("normalized_value"))
                ok = num is not None and any(num in {C.amount(g.get("normalized")), C.amount(g["value"])} for g in want)
            else:
                val = C.norm_value(e.get("normalized_value"))
                ok = any(val in {C.norm_value(g.get("normalized")), C.norm_value(g["value"])} for g in want)
            out[e["type"]].append({"confidence": e.get("confidence") or 0.0, "correct": ok})
    return out


def field_items(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    items = []
    for r in rows:
        golds = l3_fields.gold_fields(r)
        for f in (pipe(r).get("fields_tables") or {}).get("fields", []):
            if f.get("value") in (None, "") or "[" in f["name"]:
                continue
            items.append(
                {
                    "confidence": f.get("confidence") or 0.0,
                    "correct": l3_fields.ok(f, golds.get(f["name"], {})) if f["name"] in golds else False,
                }
            )
    return items


def pd_items(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    items = []
    for r in rows:
        golds = gold.personal_data(C.labels(r))
        for m in (pipe(r).get("personal_data") or {}).get("marks", []):
            regs = (m.get("provenance") or {}).get("regions", [])
            ok = any(
                g["category"] == m["category"] and g["page"] == x["page"] and C.overlaps(g["bbox"], x["bbox"])
                for g in golds
                for x in regs
            )
            items.append({"confidence": m.get("confidence") or 0.0, "correct": ok})
    return items


def sweep(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    n = len(items)
    out = []
    for t in GRID:
        acc = [i for i in items if i["confidence"] >= t]
        out.append(
            {
                "t": t,
                "accepted": len(acc),
                "accepted_precision": C.ratio(sum(i["correct"] for i in acc), len(acc)),
                "below_threshold_share": C.ratio(n - len(acc), n),
                "correct_below_share": C.ratio(sum(i["correct"] for i in items if i["confidence"] < t), n),
            }
        )
    return out


def propose(
    kind: str, items: list[dict[str, Any]], current: float | None, target: float, floor: float = 0.0
) -> dict[str, Any]:
    """`floor`: no proposal below it (for the document type, values under `unknown_below` have no effect)."""
    curve = sweep(items)
    ok = [
        c
        for c in curve
        if c["t"] >= floor - 1e-9 and c["accepted"] >= MIN_ACCEPTED and (c["accepted_precision"] or 0) >= target
    ]
    cur = next((c for c in curve if current is not None and abs(c["t"] - current) < 1e-9), None)
    if len(items) < 2 * MIN_ACCEPTED:
        best, reached, why = cur or curve[0], False, "insufficient_dev_data"
    elif ok and len(ok) == len([c for c in curve if c["t"] >= floor - 1e-9 and c["accepted"] >= MIN_ACCEPTED]):
        best, reached, why = ok[0], True, "every_threshold_reaches_target_lowest_proposed"
    elif ok:
        best, reached, why = ok[0], True, "smallest_threshold_reaching_target"
    else:
        # no threshold reaches the target: the remaining errors are confident ones; keep the current value
        best, reached, why = cur or curve[0], False, "target_not_reachable_keep_current"
    return {
        "kind": kind,
        "value": best["t"],
        "basis": why,
        "current": current,
        "target_precision": target,
        "target_reached": reached,
        "n": len(items),
        "accepted_precision": best["accepted_precision"],
        "below_threshold_share": best["below_threshold_share"],
        "current_accepted_precision": cur["accepted_precision"] if cur else None,
        "current_below_threshold_share": cur["below_threshold_share"] if cur else None,
        "curve": curve,
    }


def run(out_dir: Path, quick: bool = False) -> dict[str, Any]:
    cfg = C.thresholds_config()
    rows = C.split_rows("dev", quick=quick)
    related = [r for r in rows if not C.is_unrelated(r)]
    C.log(f"thresholds: {len(rows)} dev documents")
    C.map_parallel(pipe, rows, workers=4)
    dt = oof_document_type(quick)
    dt_cur = cfg["document_type"]["default"]
    floor = float(cfg["document_type"]["unknown_below"])
    proposed: list[dict[str, Any]] = [propose("document_type", dt, dt_cur, TARGET["document_type"], floor)]
    ents = entity_items(related)
    ecfg = cfg["entities"]
    for t in gold.ENTITY_TYPES:
        if ents.get(t):
            cur = ((ecfg.get("per_type") or {}).get(t) or {}).get("default", ecfg["default"])
            proposed.append(propose(f"entities:{t}", ents[t], cur, TARGET["entities"]))
    proposed.append(propose("fields", field_items(related), cfg["fields"]["default"], TARGET["fields"]))
    proposed.append(
        propose("personal_data", pd_items(related), cfg["personal_data"]["default"], TARGET["personal_data"])
    )
    ids = sorted({r["file"] for r in rows} | {i["row"]["file"] for i in dt})
    return {
        "capability": CAP,
        "title": "Proposed thresholds",
        "meta": C.meta("dev", quick=quick),
        "rule": {
            "document_type_floor": "unknown_below (below it the type is unknown anyway)",
            "grid": "0.05 to 0.95, step 0.05",
            "min_accepted": MIN_ACCEPTED,
            "target_precision": TARGET,
            "choice": "smallest threshold whose accepted precision on dev reaches the target",
        },
        "document_ids": ids,
        "proposed": proposed,
        "notes": [
            "Entity and personal-data precision are lower bounds (labels cover template fields only).",
            "Document-type confidences are out-of-fold (5 folds) over the classifier's dev training rows.",
            "Proposed values are not applied: for Π2 the values in config/thresholds.yaml apply; "
            "they are examined in Π3.",
        ],
    }
