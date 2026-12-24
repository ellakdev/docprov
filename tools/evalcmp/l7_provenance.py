# SPDX-License-Identifier: EUPL-1.2
"""Λ7 · Traceability and provenance, on the test split.

Λ7 has no component of its own (Annex Β.7): regions come from Σ1's word boxes through whatever produced the
element. We compare the provenance of the two Λ3 candidates' field values against the labelled boxes.

Acceptance criterion, fixed before measuring (Γ.2): a region passes when it is on the labelled page and its
IoU with the labelled box is at least 0.5. Metrics over returned fields whose label exists: share with a
region at all, share on the correct page, mean IoU, share passing the criterion. Values are scored whatever
their text, so a correctly located but misread value still counts as traced.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from tools.evalcmp import common as C
from tools.evalcmp import l3_fields

CAP = "L7"
NAME = "l7_provenance"
IOU_MIN = 0.5


def items_for(preds: dict[str, dict[str, dict[str, Any]]], rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    items = []
    for r in rows:
        for name, g in l3_fields.gold_fields(r).items():
            if "[" in name or not g.get("bbox"):
                continue
            p = preds.get(r["id"], {}).get(name)
            if not p or p.get("value") in (None, ""):
                continue
            regs = (p.get("provenance") or {}).get("regions") or []
            best = max((C.iou(x["bbox"], g["bbox"]) for x in regs if x.get("page") == g["page"]), default=0.0)
            items.append(
                {
                    "stratum": C.stratum(r),
                    "has_region": bool(regs),
                    "page_ok": any(x.get("page") == g["page"] for x in regs),
                    "iou": best,
                }
            )
    return items


def compute(items: list[dict[str, Any]]) -> dict[str, tuple[Any, int]]:
    n = len(items)
    return {
        "region_present_share": (C.ratio(sum(i["has_region"] for i in items), n), n),
        "page_correct_share": (C.ratio(sum(i["page_ok"] for i in items), n), n),
        "region_iou_mean": (round(sum(i["iou"] for i in items) / n, 4) if n else None, n),
        "region_iou_pass_share": (C.ratio(sum(i["iou"] >= IOU_MIN for i in items), n), n),
    }


def run(out_dir: Path, quick: bool = False) -> dict[str, Any]:
    rows = [r for r in C.split_rows("test", quick=quick) if not C.is_unrelated(r)]
    preds = {"word-boxes-template": l3_fields.template(rows)}
    cands = [
        C.candidate(
            "word-boxes-template",
            "Word-box regions carried from Σ1 through the template fields (shipped)",
            "shipped",
            "EUPL-1.2",
            "none",
            component="ai4evidence",
            selected=True,
            coverage="Every element carries page, box and text span; Σ8 rejects output without them.",
        )
    ]
    try:
        preds["word-boxes-gliner"] = l3_fields.gliner(rows)
        cands.append(
            C.candidate(
                "word-boxes-gliner",
                "Word-box regions of GLiNER spans (Λ3 alternative)",
                "alternative",
                "EUPL-1.2 AND Apache-2.0",
                "Apache-2.0",
                component="gliner 0.2.30",
                coverage="Spans mapped onto the same Σ1 word boxes.",
            )
        )
    except RuntimeError as exc:
        cands.append(
            C.candidate(
                "word-boxes-gliner",
                "Word-box regions of GLiNER spans (Λ3 alternative)",
                "alternative",
                "EUPL-1.2 AND Apache-2.0",
                "Apache-2.0",
                status="not_measured",
                reason=str(exc)[:300],
            )
        )
    metrics = []
    for cid, pd in preds.items():
        metrics += C.rows_by_strata(cid, items_for(pd, rows), compute)
    v = C.overall(metrics, "word-boxes-template", "region_iou_pass_share")
    return {
        "capability": CAP,
        "title": "Λ7 Traceability and provenance",
        "unit": "returned field with a labelled box",
        "acceptance_criterion": {
            "iou_min": IOU_MIN,
            "page": "must equal the labelled page",
            "fixed": "before measurement, in the evaluation plan",
        },
        "meta": C.meta("test", quick=quick),
        "candidates": cands,
        "metrics": metrics,
        "selection": {
            "selected": "word-boxes-template",
            "justification": f"Shipped provenance passes the IoU criterion for {C.pct(v)} of returned fields.",
        },
    }
