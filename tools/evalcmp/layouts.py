# SPDX-License-Identifier: EUPL-1.2
"""Layouts (§3.1): Δ1 sequential vs Δ2 gated vs Δ3 routed, on the test split.

Δ1 is the shipped layout: every stage runs on every document. Δ2 is simulated over the same stage outputs
and timings, applying the four gates of §3.8 in order:

- GATE-S1-PAGE-QUALITY: a page read by OCR with mean word confidence below `S1_OCR_MIN`, or with no text,
  sends the document to human review after Σ1; nothing downstream runs.
- GATE-S2-UNKNOWN-TYPE: classification `unknown` sends the document to review after Σ2.
- GATE-S3-NOT-NEEDED: Σ3 is skipped when no field of the document type is derived from an entity.
- GATE-S4-FIELD-LOW: a required field missing or below its threshold flags the document for review; the
  output is still produced.

Because the simulation reuses Δ1's outputs, Δ2's quality can only be equal or lower; what it buys is time and
earlier review. Δ3 (routing to per-type or per-source specialised paths) needs alternative components per
route, which do not exist yet; it is recorded as not measured.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from tools.evalcmp import common as C
from tools.evalcmp import l3_fields

CAP = "layouts"
NAME = "layouts"
S1_OCR_MIN = 0.7
GATES = ["GATE-S1-PAGE-QUALITY", "GATE-S2-UNKNOWN-TYPE", "GATE-S3-NOT-NEEDED", "GATE-S4-FIELD-LOW"]
AFTER_S1 = ("intake", "text")
AFTER_S2 = (*AFTER_S1, "classification")


def entity_free_types(pipes: dict[str, dict[str, Any]]) -> set[str]:
    """Document types none of whose returned fields is derived from a Σ3 entity (observed on Δ1 output)."""
    uses: dict[str, bool] = defaultdict(bool)
    for p in pipes.values():
        t = (p["layers"].get("classification") or {}).get("code", "unknown")
        for f in (p["layers"].get("fields_tables") or {}).get("fields", []):
            uses[t] |= bool((f.get("provenance") or {}).get("derived_from"))
    return {t for t, u in uses.items() if not u}


def gates_for(p: dict[str, Any], no_entities: set[str]) -> list[str]:
    layers = p["layers"]
    pages = (layers.get("text") or {}).get("pages", [])
    if not pages or any(
        (pg.get("text_source") == "ocr" and (pg.get("ocr_confidence") or 0) < S1_OCR_MIN)
        or not (pg.get("text") or "").strip()
        for pg in pages
    ):
        return ["GATE-S1-PAGE-QUALITY"]
    code = (layers.get("classification") or {}).get("code", "unknown")
    if code == "unknown":
        return ["GATE-S2-UNKNOWN-TYPE"]
    fired = []
    if code in no_entities:
        fired.append("GATE-S3-NOT-NEEDED")
    fields = (layers.get("fields_tables") or {}).get("fields", [])
    if any(f.get("required") and (f.get("value") in (None, "") or f.get("status") != "accepted") for f in fields):
        fired.append("GATE-S4-FIELD-LOW")
    return fired


def d2_seconds(p: dict[str, Any], fired: list[str]) -> float:
    secs = p["seconds"]
    if "GATE-S1-PAGE-QUALITY" in fired:
        keep: tuple[str, ...] = AFTER_S1
    elif "GATE-S2-UNKNOWN-TYPE" in fired:
        keep = AFTER_S2
    else:
        keep = tuple(k for k in secs if not ("GATE-S3-NOT-NEEDED" in fired and k == "entities"))
    return sum(v for k, v in secs.items() if k in keep)


def run(out_dir: Path, quick: bool = False) -> dict[str, Any]:
    rows = C.split_rows("test", quick=quick)
    pipes = {r["id"]: C.pipeline(C.SET_DIR / r["file"]) for r in rows}
    no_ent = entity_free_types(pipes)
    fired = {rid: gates_for(p, no_ent) for rid, p in pipes.items()}
    stops = {rid for rid, f in fired.items() if {"GATE-S1-PAGE-QUALITY", "GATE-S2-UNKNOWN-TYPE"} & set(f)}
    activ = Counter(g for f in fired.values() for g in f)
    gate_activations = {g: {"documents": activ.get(g, 0), "share": C.ratio(activ.get(g, 0), len(rows))} for g in GATES}

    related = [r for r in rows if not C.is_unrelated(r)]
    d1_fields = l3_fields.template(related)
    d2_fields = {rid: ({} if rid in stops else f) for rid, f in d1_fields.items()}

    metrics: list[dict[str, Any]] = []
    for cid, layout, fields, secs_of in (
        ("d1-sequential", "d1-sequential", d1_fields, lambda rid: sum(pipes[rid]["seconds"].values())),
        ("d2-gated", "d2-gated", d2_fields, lambda rid: d2_seconds(pipes[rid], fired[rid])),
    ):
        t_items = [
            {
                "stratum": C.stratum(r, layout),
                "s": secs_of(r["id"]),
                "review": bool(fired[r["id"]]) and layout == "d2-gated",
            }
            for r in rows
        ]
        metrics += C.rows_by_strata(
            cid,
            t_items,
            lambda its: {
                "seconds_per_document": (round(sum(i["s"] for i in its) / len(its), 3) if its else None, len(its)),
                "review_share": (C.ratio(sum(i["review"] for i in its), len(its)), len(its)),
            },
        )
        f_items = l3_fields.items_for(cid, fields, related, scalar_only=True)
        for i in f_items:
            i["stratum"] = {**i["stratum"], "layout": layout}
        metrics += C.rows_by_strata(cid, f_items, lambda its: {"field_f1": l3_fields.compute(its)["f1"]})
    s1 = C.overall(metrics, "d1-sequential", "seconds_per_document")
    s2 = C.overall(metrics, "d2-gated", "seconds_per_document")
    f1 = C.overall(metrics, "d1-sequential", "field_f1")
    f2 = C.overall(metrics, "d2-gated", "field_f1")
    return {
        "capability": CAP,
        "title": "Layouts Δ1, Δ2, Δ3",
        "unit": "document",
        "meta": C.meta("test", quick=quick),
        "gate_parameters": {
            "s1_ocr_confidence_min": S1_OCR_MIN,
            "s4": "config/thresholds.yaml (fields)",
            "s3_entity_free_types": sorted(no_ent),
        },
        "gate_activations": gate_activations,
        "candidates": [
            C.candidate(
                "d1-sequential",
                "Δ1 sequential: all stages on every document (shipped)",
                "shipped",
                "EUPL-1.2",
                "none",
                component="ai4evidence",
                selected=True,
                coverage="Every document gets every layer; low confidence is flagged per element.",
            ),
            C.candidate(
                "d2-gated",
                "Δ2 gated: the four gates of §3.8, simulated on Δ1 outputs and timings",
                "alternative",
                "EUPL-1.2",
                "none",
                component="ai4evidence (simulation)",
                coverage="Stops after Σ1/Σ2 for poor pages or unknown type; skips Σ3 when not needed; "
                "flags low required fields.",
            ),
            C.candidate(
                "d3-routed",
                "Δ3 routed: per-type or per-source specialised paths",
                "alternative",
                "EUPL-1.2",
                "none",
                status="not_measured",
                reason="Needs a second specialised component per route (e.g. a per-type extractor or a "
                "scan-only text path); only one shipped component per capability exists, so a "
                "routed layout would run the same code as Δ1.",
            ),
        ],
        "metrics": metrics,
        "selection": {
            "selected": "d1-sequential",
            "justification": f"Δ2 changes mean time per document from {s1:.1f} s to {s2:.1f} s and field F1 from "
            f"{C.pct(f1)} to {C.pct(f2)}, since stopped documents return no fields: most time is spent in Σ1, "
            "before any gate can act, so gating saves little. Δ1 keeps every layer and flags low confidence per "
            "element; the gates are kept as review signals whose activation counts are reported.",
        },
    }
