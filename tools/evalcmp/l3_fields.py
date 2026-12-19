# SPDX-License-Identifier: EUPL-1.2
"""Λ3 · Key fields, tables and forms (Σ4): shipped template filling vs zero-shot span extraction (GLiNER), on the
test split.

Fields: the labelled fields that the type's template defines (tests/cases/field_map.yaml), scalar fields only
for the comparison (GLiNER returns one best span per label; repeated groups such as representatives are scored
for the template only, as separate rows). A field is correct when its value matches the label after Unicode,
case and whitespace folding (normalised value or printed value). Per field: precision (correct / returned),
recall (correct / present in the document), F1 and the share returned empty although present.

Each candidate fills fields given the document type from the shipped classifier (Σ2), as Σ4 does in Δ1.
Tables: Docling's table detection is counted per stratum; structure and cell metrics need table annotations
that the set does not have yet.
"""

from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path
from typing import Any

import yaml
from tools.evalcmp import common as C
from tools.evalcmp import zeroshot

CAP = "L3"
NAME = "l3_fields"

# template field → GLiNER label (natural-language description)
GLINER_FIELD = {
    "tax_id": "tax identification number",
    "legal_name": "company name",
    "issue_date": "issue date",
    "valid_until": "expiry date",
    "certificate_number": "certificate number",
    "address": "address",
    "purpose": "purpose",
    "verification_code": "verification code",
    "validity_code": "validity code",
    "employer_registry_number": "employer registry number",
    "gemi_number": "business registry number",
    "protocol_number": "protocol number",
    "distinctive_title": "distinctive title",
    "legal_form": "legal form",
    "registration_date": "registration date",
    "capital": "share capital amount",
    "status": "company status",
    "recipient": "recipient authority",
    "declarant.first_name": "first name",
    "declarant.surname": "surname",
    "declarant.father_name": "father's name",
    "declarant.mother_name": "mother's name",
    "declarant.birth_date": "date of birth",
    "declarant.birth_place": "place of birth",
    "declarant.id_card": "identity card number",
    "declarant.tax_id": "tax identification number",
    "declarant.amka": "social security number",
    "declarant.address": "home address",
    "declarant.email": "email",
    "declarant.iban": "iban",
    "declaration_text": "declaration text",
    "declaration_date": "declaration date",
}


def field_maps() -> dict[str, dict[str, str]]:
    data: dict[str, dict[str, str]] = yaml.safe_load((C.REPO / "tests" / "cases" / "field_map.yaml").read_text("utf-8"))
    return data


def map_name(fmap: dict[str, str], name: str) -> str | None:
    if name in fmap:
        return fmap[name]
    for k, v in fmap.items():
        if "[*]" in k:
            m = re.fullmatch(re.escape(k).replace(r"\[\*\]", r"\[(\d+)\]"), name)
            if m:
                return v.replace("[*]", f"[{m.group(1)}]")
    return None


def gold_fields(r: dict[str, Any]) -> dict[str, dict[str, Any]]:
    fmap = field_maps().get(C.expected_type(r), {})
    out = {}
    for f in C.labels(r).get("fields", []):
        name = map_name(fmap, f["name"])
        if name:
            out[name] = f
    return out


def ok(pred: dict[str, Any] | None, g: dict[str, Any]) -> bool:
    if not pred or pred.get("value") in (None, ""):
        return False
    want = {C.norm_value(g.get("normalized")), C.norm_value(g.get("value"))} - {None}
    return C.norm_value(pred.get("normalized_value")) in want or C.norm_value(pred.get("value")) in want


def template(rows: list[dict[str, Any]]) -> dict[str, dict[str, dict[str, Any]]]:
    out = {}
    for r in rows:
        ft = C.pipeline(C.SET_DIR / r["file"])["layers"].get("fields_tables") or {}
        out[r["id"]] = {f["name"]: f for f in ft.get("fields", [])}
    return out


def predicted_type(r: dict[str, Any]) -> str:
    return str((C.pipeline(C.SET_DIR / r["file"])["layers"].get("classification") or {}).get("code", "unknown"))


def gliner(rows: list[dict[str, Any]]) -> dict[str, dict[str, dict[str, Any]]]:
    """Best span per template field, using the predicted type's field list (scalar fields only)."""
    by_type: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        by_type[predicted_type(r)].append(r)
    fmaps = field_maps()
    out: dict[str, dict[str, dict[str, Any]]] = {}
    for t, rs in by_type.items():
        names = sorted({v for v in fmaps.get(t, {}).values() if "[" not in v and v in GLINER_FIELD})
        if not names:
            for r in rs:
                out[r["id"]] = {}
            continue
        labels = [GLINER_FIELD[n] for n in names]
        sp = zeroshot.spans(zeroshot.GLINER_MULTI, labels, rs)
        for r in rs:
            best: dict[str, dict[str, Any]] = {}
            for s in sp[r["id"]]:
                if s["label"] not in best or s["score"] > best[s["label"]]["score"]:
                    best[s["label"]] = s
            out[r["id"]] = {
                n: {
                    "value": best[GLINER_FIELD[n]]["text"],
                    "normalized_value": best[GLINER_FIELD[n]]["text"],
                    "confidence": best[GLINER_FIELD[n]]["score"],
                    "provenance": {
                        "regions": [{"page": best[GLINER_FIELD[n]]["page"], "bbox": best[GLINER_FIELD[n]]["bbox"]}]
                    },
                }
                for n in names
                if GLINER_FIELD[n] in best
            }
    return out


def items_for(cid: str, preds: dict[str, dict[str, dict[str, Any]]], rows: list[dict[str, Any]], scalar_only: bool):
    items = []
    for r in rows:
        for name, g in gold_fields(r).items():
            is_array = "[" in name
            if scalar_only and is_array:
                continue
            p = preds.get(r["id"], {}).get(name)
            returned = bool(p and p.get("value") not in (None, ""))
            items.append(
                {
                    "stratum": C.stratum(r),
                    "field": re.sub(r"\[\d+\]", "[]", name),
                    "doc_type": C.expected_type(r),
                    "returned": returned,
                    "correct": ok(p, g),
                }
            )
    return items


def compute(items: list[dict[str, Any]]) -> dict[str, tuple[Any, int]]:
    n = len(items)
    ret = sum(i["returned"] for i in items)
    cor = sum(i["correct"] for i in items)
    p, r = C.ratio(cor, ret), C.ratio(cor, n)
    f = round(2 * p * r / (p + r), 4) if p and r else (0.0 if n else None)
    return {
        "precision": (p, ret),
        "recall": (r, n),
        "f1": (f, n),
        "empty_when_present_share": (C.ratio(n - ret, n), n),
    }


def tables(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for r in rows:
        lay = C.pipeline(C.SET_DIR / r["file"])["layers"].get("layout") or {}
        out.append({"stratum": C.stratum(r), "tables": len(lay.get("tables", []))})
    return out


def run(out_dir: Path, quick: bool = False) -> dict[str, Any]:
    rows = [r for r in C.split_rows("test", quick=quick) if not C.is_unrelated(r)]
    preds = {"template": template(rows)}
    cands = [
        C.candidate(
            "template",
            "Template filling from labels, layout and Σ3 entities (shipped)",
            "shipped",
            "EUPL-1.2",
            "none",
            component="ai4evidence",
            selected=True,
            coverage="All five types; scalar fields and repeated groups (representatives); per-field "
            "confidence; word-box provenance; required-field flags.",
        )
    ]
    try:
        preds["gliner-fields"] = gliner(rows)
        cands.append(
            C.candidate(
                "gliner-fields",
                "GLiNER multi v2.1, one zero-shot label per template field",
                "alternative",
                "Apache-2.0",
                "Apache-2.0",
                component="gliner 0.2.30",
                revision=zeroshot.GLINER_MULTI[1],
                coverage="Scalar fields only (one best span per label); no repeated groups; raw "
                "text without normalisation; separate Python 3.14 environment.",
            )
        )
    except RuntimeError as exc:
        cands.append(
            C.candidate(
                "gliner-fields",
                "GLiNER multi v2.1, one zero-shot label per template field",
                "alternative",
                "Apache-2.0",
                "Apache-2.0",
                status="not_measured",
                reason=str(exc)[:300],
            )
        )
    metrics = []
    for cid, pd in preds.items():
        items = items_for(cid, pd, rows, scalar_only=True)
        metrics += C.rows_by_strata(cid, items, compute)
        by_field: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for i in items:
            by_field[f"{i['doc_type']}:{i['field']}"].append(i)
        for fk, its in sorted(by_field.items()):
            metrics += C.rows_by_strata(
                cid, its, compute, extra={"field": fk}, skip_keys=("layout", "level", "text_source", "language")
            )
    arr = [i for i in items_for("template", preds["template"], rows, scalar_only=False) if "[" in i["field"]]
    if arr:
        metrics += C.rows_by_strata("template", arr, compute, extra={"field": "repeated-groups"}, skip_keys=("layout",))
    titems = tables(rows)
    metrics += C.rows_by_strata(
        "template",
        titems,
        lambda its: {"tables_detected": (sum(i["tables"] for i in its), len(its))},
        skip_keys=("layout",),
    )
    for m in metrics:
        m["stratum"]["layout"] = m["stratum"]["layout"] if m["stratum"]["layout"] != "all" else "all"
    return {
        "capability": CAP,
        "title": "Λ3 Key fields, tables and forms",
        "unit": "field",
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
        "not_measured_metrics": [
            {
                "metric": m,
                "reason": "The synthetic set has no table-structure annotations (cells, spans); table "
                "annotation is part of the annotation work deferred to Π3.2.",
            }
            for m in ("table_structure_similarity", "cell_precision", "cell_recall")
        ],
        "selection": {
            "selected": "template",
            "justification": (
                f"Template filling reaches field F1 {C.pct(C.overall(metrics, 'template', 'f1'))} against "
                f"{C.pct(C.overall(metrics, 'gliner-fields', 'f1'))} for zero-shot GLiNER on the same scalar fields. "
                "It also covers repeated groups, normalises values, flags required fields and links each field to the "
                "Σ3 entity it came from; GLiNER returns raw spans only and needs a second runtime."
            ),
        },
    }
