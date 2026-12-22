# SPDX-License-Identifier: EUPL-1.2
"""Assembly stage → the output document (schema 0.2.0) or a rejection (problem 0.1.0).

Builds the output from all layers without renaming fields, sets every element's status again from
`config/thresholds.yaml` (low confidence never drops an element), propagates below-threshold status
(entity → field, document type → fields), merges vocabulary mappings and fills `processing`. An element
without provenance or with an empty region rejects the output (PROV-001). Up to that check the document
uses the names of the working document; `to_output` then converts what the output names differently (stage
codes, arrangement, model revisions, rule messages), and the result is validated against the output schema.
Writes {"outcome": "complete", "result": ...} or {"outcome": "rejected", "problem": ...}.
"""

import os
import re
from typing import Any

from ai4evidence import __version__, problem, provenance, schemas
from ai4evidence.stagekit import STAGE_CODES, Context
from ai4evidence.textview import config_dir
from ai4evidence.thresholds import Thresholds, status
from ai4evidence.workdoc import LAYERS

STAGE = "assembly"
REQUIRES = LAYERS
COMPONENT = "assembly"
OUTPUT_SCHEMA = "ai4evidence-output.schema.0.2.0.json"
STAGE_OF = {
    "source": "intake",
    "text": "text",
    "classification": "classification",
    "entities": "entities",
    "fields_tables": "fields",
    "personal_data": "personal_data",
    "validation": "rules",
    "standards_mapping": "mapping",
}
# Element fields of the working document that the output does not have
WORKING_ONLY = ("required", "currency")
ARRANGEMENTS = {"sequential": "D1", "gated": "D2", "routed": "D3"}


def artifact_digest() -> str:
    d = os.environ.get("AI4E_IMAGE_DIGEST", "")
    return d if re.fullmatch(r"sha256:[0-9a-f]{64}", d) else "unknown"


def components(ctx: Context) -> list[dict[str, Any]]:
    out = []
    digest = artifact_digest()
    for layer, stage in STAGE_OF.items():
        meta = (ctx.layer(layer) or {}).get("meta") or {}
        c: dict[str, Any] = {
            "stage": stage,
            "component": meta.get("component", "unknown"),
            "version": meta.get("version", "unknown"),
            "artifact_digest": digest,
        }
        if meta.get("model_revisions"):
            c["model_revisions"] = meta["model_revisions"]
        out.append(c)
    out.append({"stage": STAGE, "component": COMPONENT, "version": __version__, "artifact_digest": digest})
    return out


def _rescore(
    th: Thresholds,
    doc_type: dict[str, Any],
    entities: list[dict[str, Any]],
    fields: list[dict[str, Any]],
    tables: list[dict[str, Any]],
    marks: list[dict[str, Any]],
) -> None:
    code = doc_type["code"]
    doc_below = code == "unknown" or doc_type["confidence"] < th.document_type(code)
    doc_type["status"] = "below_threshold" if doc_below else "accepted"
    ent_status = {}
    for e in entities:
        e["status"] = status(e["confidence"], th.entity(e["type"], e.get("scheme")))
        ent_status[e["element_id"]] = e["status"]
    for f in fields:
        if f.get("value") is None or "confidence" not in f:
            f.pop("status", None)
            continue
        weak = any(ent_status.get(r) == "below_threshold" for r in f.get("entity_refs") or [])
        own = status(f["confidence"], th.field(code, f["name"]))
        f["status"] = "below_threshold" if doc_below or weak or own == "below_threshold" else "accepted"
    tdef = float((th.data.get("tables") or {}).get("default", 0.6))
    for t in tables:
        if "confidence" in t:
            t["status"] = status(t["confidence"], tdef)
    pd = th.data.get("personal_data") or {}
    for m in marks:
        if "confidence" in m:
            thr = float((pd.get("per_category") or {}).get(m["category"], pd.get("default", 0.5)))
            m["status"] = status(m["confidence"], thr)


def assemble(ctx: Context) -> dict[str, Any]:
    wd = ctx.wd
    th = Thresholds.load(config_dir(ctx.config_path))
    proc_in = wd.data.get("processing") or {}
    src = ctx.layer("source")
    text = ctx.layer("text")
    cls = dict(ctx.layer("classification"))
    ft = ctx.layer("fields_tables")
    sm = ctx.layer("standards_mapping")
    mapping = {e["element_ref"]: e["standard_mapping"] for e in sm.get("elements", [])}

    doc_type = {k: cls[k] for k in ("code", "confidence", "status", "alternatives", "provenance") if k in cls}
    doc_type.setdefault("status", "below_threshold")
    doc_type["standard_mapping"] = sm["document_type"]
    entities = [dict(e) for e in ctx.layer("entities")["entities"]]
    fields = [dict(f) for f in ft["fields"]]
    tables = [dict(t) for t in ft["tables"]]
    marks = [dict(m) for m in ctx.layer("personal_data")["marks"]]
    for el in (*entities, *fields):
        if el["element_id"] in mapping:
            el["standard_mapping"] = mapping[el["element_id"]]
    _rescore(th, doc_type, entities, fields, tables, marks)

    sub = wd.submission
    document: dict[str, Any] = {
        "document_id": wd.document_id,
        "digest": src["digest"],
        "media_type": src["media_type"],
        "input_media_type": src.get("input_media_type", src["media_type"]),
        "page_count": src["page_count"],
        "pages": output_pages(src["pages"], text["pages"]),
        "languages": sorted({p["language"] for p in text["pages"] if p.get("language")}),
    }
    if sub.get("client_reference"):
        document["client_reference"] = sub["client_reference"]
    processing: dict[str, Any] = {
        "pipeline_version": __version__,
        "arrangement": proc_in.get("arrangement", "sequential"),
        "config_digest": proc_in.get("config_digest") or "sha256:" + "0" * 64,
        "job_id": wd.job_id,
        "reference_date": ctx.layer("validation").get("reference_date") or sub.get("reference_date"),
        "started_at": proc_in.get("started_at") or problem.now(),
        "completed_at": problem.now(),
        "status": "complete",
        "components": components(ctx),
        "stage_runs": [*proc_in.get("stage_runs", []), {"stage": STAGE, "outcome": "executed"}],
    }
    if not processing["reference_date"]:
        processing.pop("reference_date")
    return {
        "schema_version": "0.2.0",
        "document": document,
        "processing": processing,
        "document_type": doc_type,
        "fields": fields,
        "tables": tables,
        "entities": entities,
        "personal_data": marks,
        "validation": ctx.layer("validation")["results"],
    }


# Text stage source per page -> output value (Π1 Annex A: text_layer, ocr, mixed)
TEXT_SOURCE = {"embedded": "text_layer", "ocr": "ocr"}


def output_pages(source_pages: list[dict[str, Any]], text_pages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Pages of the output: size from intake; from the text stage, whether the text came from the page's text
    layer or from OCR, its language and its quality signals."""
    by_page = {p["page"]: p for p in text_pages}
    out = []
    for p in source_pages:
        text = by_page[p["page"]]
        page = {
            "number": p["page"],
            "width": p["width"],
            "height": p["height"],
            "text_source": TEXT_SOURCE[text["text_source"]],
        }
        if text.get("language"):
            page["language"] = text["language"]
        quality = dict(text.get("quality") or {})
        if text.get("ocr_confidence") is not None:
            quality["ocr_mean_word_confidence"] = text["ocr_confidence"]
        if quality:
            page["quality"] = quality
        out.append(page)
    return out


def _with_code(el: dict[str, Any]) -> dict[str, Any]:
    return {**el, "stage": STAGE_CODES[el["stage"]]}


def _element(el: dict[str, Any]) -> dict[str, Any]:
    kept = {k: v for k, v in el.items() if k not in WORKING_ONLY}
    return {**kept, "provenance": _with_code(el["provenance"])}


def to_output(doc: dict[str, Any]) -> dict[str, Any]:
    """The assembled document as the output schema names things: stage codes S0 to S8, arrangement D1 to D3,
    model revisions as a list, rule messages in Greek, no working-only fields. The input is not changed."""
    proc = dict(doc["processing"])
    proc["arrangement"] = ARRANGEMENTS[proc["arrangement"]]
    proc["components"] = [_with_code(c) for c in proc["components"]]
    for c in proc["components"]:
        if "model_revisions" in c:
            c["model_revisions"] = [{"model": m, "revision": r} for m, r in sorted(c["model_revisions"].items())]
    proc["stage_runs"] = [_with_code(r) for r in proc["stage_runs"]]
    return {
        **doc,
        "processing": proc,
        "document_type": _element(doc["document_type"]),
        **{k: [_element(e) for e in doc[k]] for k in ("fields", "entities", "personal_data")},
        "tables": [{**_element(t), "cells": [_element(c) for c in t["cells"]]} for t in doc["tables"]],
        "validation": [{**v, "message": v["message"]["el"]} if "message" in v else v for v in doc["validation"]],
    }


def run(ctx: Context) -> dict[str, Any]:
    doc = assemble(ctx)
    versions = {c["stage"]: (c["component"], c["version"]) for c in doc["processing"]["components"]}
    bad = provenance.violations(doc, STAGE, versions)
    if bad:
        ids = {
            "document_id": ctx.wd.document_id,
            "job_id": ctx.wd.job_id,
            "digest": doc["document"]["digest"],
            "config_digest": doc["processing"]["config_digest"],
            "client_reference": ctx.wd.submission.get("client_reference"),
        }
        return {"outcome": "rejected", "problem": problem.rejected(ids, bad)}
    out = to_output(doc)
    errors = schemas.validate_file(OUTPUT_SCHEMA, out)
    if errors:
        raise RuntimeError("assembled output does not validate")
    return {"outcome": "complete", "result": out}
