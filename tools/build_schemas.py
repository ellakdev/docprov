# SPDX-License-Identifier: EUPL-1.2
"""Generate the JSON Schemas in schemas/ from one set of shared definitions.

    python tools/build_schemas.py           # write the schemas
    python tools/build_schemas.py --check   # exit 1 if a committed schema differs

Each schema is self-contained (no cross-file $ref) so any draft 2020-12 validator can load it alone.
Shared building blocks (region, provenance, confidence, standard mapping, element shapes) are defined
once here and copied into the `$defs` of every schema that uses them.
"""

import argparse
import copy
import json
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
SCHEMAS = REPO / "schemas"
DRAFT = "https://json-schema.org/draft/2020-12/schema"
BASE_ID = "urn:ai4evidence:schema:"

STAGES = ["intake", "text", "classification", "entities", "fields", "personal_data", "rules", "mapping", "assembly"]
# The output and the problem report name the stages by code, S0 (intake) to S8 (assembly)
STAGE_CODE = {"type": "string", "enum": [f"S{i}" for i in range(len(STAGES))]}
DOC_TYPE_CODE = {"type": "string", "pattern": "^[a-z][a-z0-9_]*$", "maxLength": 64}
ELEMENT_ID = {"type": "string", "pattern": "^[a-z][a-z0-9-]*$", "minLength": 1, "maxLength": 64}
UUID = {"type": "string", "format": "uuid", "pattern": "^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"}
# Where a page's text came from, in the output (Π1 Annex A): its own text layer, OCR, or both
TEXT_SOURCES = ["text_layer", "ocr", "mixed"]
ENTITY_TYPES = ["PERSON", "ORGANIZATION", "LOCATION", "DATE", "MONETARY_AMOUNT", "DOCUMENT_NUMBER", "IDENTIFIER"]
SCHEMES = ["AFM", "AMKA", "ADT", "IBAN", "ADA", "PROTOCOL_NUMBER", "GEMI"]
PD_CATEGORIES = [
    "name",
    "national_identifier",
    "tax_identifier",
    "social_security_number",
    "contact",
    "address",
    "financial_account",
    "date_of_birth",
    "health",
]
VALUE_TYPES = ["string", "number", "integer", "boolean", "date", "monetary_amount", "identifier"]
RESULTS = ["pass", "fail", "inconclusive", "not_applicable", "error"]
MATCH_TYPES = ["exactMatch", "closeMatch", "broadMatch", "narrowMatch", "relatedMatch"]
REASON_CODES = [
    "FILE-CORRUPT",
    "FILE-ENCRYPTED",
    "FILE-UNSUPPORTED-TYPE",
    "FILE-TOO-LARGE",
    "FILE-PAGE-LIMIT",
    "STAGE-ERROR",
]


def obj(props: dict[str, Any], required: list[str] | None = None, **extra: Any) -> dict[str, Any]:
    out: dict[str, Any] = {"type": "object", "properties": props, "additionalProperties": False}
    if required:
        out["required"] = required
    out.update(extra)
    return out


def arr(items: Any, **extra: Any) -> dict[str, Any]:
    return {"type": "array", "items": items, **extra}


def ref(name: str) -> dict[str, str]:
    return {"$ref": f"#/$defs/{name}"}


# -- shared definitions ------------------------------------------------------------------------
DEFS: dict[str, Any] = {
    "element_id": ELEMENT_ID,
    "uuid": UUID,
    "confidence": {"type": "number", "minimum": 0, "maximum": 1},
    "status": {"type": "string", "enum": ["accepted", "below_threshold"]},
    "bbox": arr(
        {"type": "number"},
        minItems=4,
        maxItems=4,
        description="[x0, y0, x1, y1] in PDF points, origin at the top-left of the page",
    ),
    "digest": obj(
        {
            "algorithm": {"type": "string", "enum": ["sha256"]},
            "value": {"type": "string", "pattern": "^[0-9a-f]{32,128}$"},
        },
        ["algorithm", "value"],
    ),
    "region": obj(
        {
            "page": {"type": "integer", "minimum": 1},
            "bbox": ref("bbox"),
            "text_span": obj(
                {"start": {"type": "integer", "minimum": 0}, "end": {"type": "integer", "minimum": 0}}, ["start", "end"]
            ),
        },
        ["page", "bbox"],
    ),
    "provenance": obj(
        {
            "stage": {"type": "string", "enum": STAGES},
            "component": {"type": "string", "minLength": 1, "maxLength": 128},
            "regions": arr(ref("region"), minItems=1),
            "derived_from": arr(ref("element_id")),
            "basis": {
                "type": "string",
                "enum": ["extracted", "derived", "searched"],
                "description": "searched: no value was found; regions show where it was looked for",
            },
        },
        ["stage", "component", "regions"],
    ),
    "mapping": obj(
        {
            "vocabulary": {"type": "string", "minLength": 1},
            "vocabulary_version": {"type": "string", "minLength": 1},
            "term_uri": {"type": "string", "format": "uri", "minLength": 1},
            "match_type": {"type": "string", "enum": MATCH_TYPES},
            "mapping_ref": {"type": "string", "minLength": 1},
        },
        ["vocabulary", "vocabulary_version", "term_uri", "match_type", "mapping_ref"],
    ),
    "standard_mapping": {
        **obj(
            {
                "status": {"type": "string", "enum": ["mapped", "no_match", "not_applicable", "pending"]},
                "mappings": arr(ref("mapping")),
                "reason": {"type": "string", "minLength": 1, "maxLength": 500},
            },
            ["status"],
        ),
        "if": {"properties": {"status": {"const": "mapped"}}},
        "then": {"required": ["mappings"], "properties": {"mappings": {"minItems": 1}}},
        "else": {"required": ["reason"], "properties": {"mappings": {"maxItems": 0}}},
    },
    "field_value": {"type": ["string", "number", "integer", "boolean", "null"]},
    "field": obj(
        {
            "element_id": ref("element_id"),
            "name": {"type": "string", "pattern": "^[a-z][a-z0-9_.\\[\\]]*$", "maxLength": 128},
            "value_type": {"type": "string", "enum": VALUE_TYPES},
            "value": ref("field_value"),
            "normalized_value": ref("field_value"),
            "currency": {"type": "string", "pattern": "^[A-Z]{3}$"},
            "required": {"type": "boolean"},
            "confidence": ref("confidence"),
            "status": ref("status"),
            "entity_refs": arr(ref("element_id")),
            "standard_mapping": ref("standard_mapping"),
            "provenance": ref("provenance"),
        },
        ["element_id", "name", "value_type", "value", "provenance"],
        dependentRequired={"confidence": ["status"]},
    ),
    "cell": obj(
        {
            "element_id": ref("element_id"),
            "row": {"type": "integer", "minimum": 0},
            "column": {"type": "integer", "minimum": 0},
            "row_span": {"type": "integer", "minimum": 1},
            "column_span": {"type": "integer", "minimum": 1},
            "is_header": {"type": "boolean"},
            "text": {"type": "string"},
            "provenance": ref("provenance"),
        },
        ["element_id", "row", "column", "row_span", "column_span", "is_header", "text", "provenance"],
    ),
    "table": obj(
        {
            "element_id": ref("element_id"),
            "row_count": {"type": "integer", "minimum": 0},
            "column_count": {"type": "integer", "minimum": 0},
            "cells": arr(ref("cell")),
            "confidence": ref("confidence"),
            "status": ref("status"),
            "provenance": ref("provenance"),
        },
        ["element_id", "row_count", "column_count", "cells", "provenance"],
        dependentRequired={"confidence": ["status"]},
    ),
    "entity": {
        **obj(
            {
                "element_id": ref("element_id"),
                "type": {"type": "string", "enum": ENTITY_TYPES},
                "scheme": {"type": "string", "enum": SCHEMES},
                "text": {"type": "string"},
                "normalized_value": ref("field_value"),
                "currency": {"type": "string", "pattern": "^[A-Z]{3}$"},
                "confidence": ref("confidence"),
                "status": ref("status"),
                "standard_mapping": ref("standard_mapping"),
                "provenance": ref("provenance"),
            },
            ["element_id", "type", "text", "confidence", "status", "provenance"],
        ),
        "if": {"properties": {"type": {"enum": ["DOCUMENT_NUMBER", "IDENTIFIER"]}}, "required": ["type"]},
        "then": {"required": ["scheme"]},
    },
    "personal_data_mark": obj(
        {
            "element_id": ref("element_id"),
            "category": {"type": "string", "enum": PD_CATEGORIES},
            "special_category": {"type": "boolean"},
            "targets": arr(ref("element_id"), minItems=1),
            "confidence": ref("confidence"),
            "status": ref("status"),
            "provenance": ref("provenance"),
        },
        ["element_id", "category", "special_category", "targets", "provenance"],
        dependentRequired={"confidence": ["status"]},
    ),
    "message": obj(
        {
            "el": {"type": "string", "minLength": 1, "maxLength": 500},
            "en": {"type": "string", "minLength": 1, "maxLength": 500},
        },
        ["el", "en"],
    ),
    "validation_result": obj(
        {
            "rule_id": {"type": "string", "pattern": "^[A-Z][A-Z0-9-]*$"},
            "rule_version": {"type": "string"},
            "kind": {"type": "string", "enum": ["validity", "completeness", "consistency"]},
            "result": {"type": "string", "enum": RESULTS},
            "severity": {"type": "string", "enum": ["info", "warning", "error"]},
            "element_refs": arr(ref("element_id")),
            "message": ref("message"),
        },
        ["rule_id", "result", "severity", "element_refs"],
    ),
    "component_info": obj(
        {
            "stage": {"type": "string", "enum": [*STAGES, "stub"]},
            "component": {"type": "string", "minLength": 1},
            "version": {"type": "string", "minLength": 1},
            "model_revisions": {"type": "object", "additionalProperties": {"type": "string"}},
        },
        ["stage", "component", "version"],
    ),
}


def deps(defs: dict[str, Any], *names: str) -> dict[str, Any]:
    """Shared definitions needed by `names`, transitively."""
    out: dict[str, Any] = {}
    todo = list(names)
    while todo:
        n = todo.pop()
        if n in out:
            continue
        out[n] = copy.deepcopy(defs[n])
        text = json.dumps(out[n])
        todo += [d for d in defs if f'"#/$defs/{d}"' in text and d not in out]
    return dict(sorted(out.items()))


def schema(
    name: str, title: str, body: dict[str, Any], description: str = "", defs: dict[str, Any] = DEFS
) -> dict[str, Any]:
    s: dict[str, Any] = {"$schema": DRAFT, "$id": f"{BASE_ID}{name}", "title": title}
    if description:
        s["description"] = description
    s.update(body)
    used = [d for d in defs if f'"#/$defs/{d}"' in json.dumps(body)]
    if used:
        s["$defs"] = deps(defs, *used)
    return s


META = {"meta": ref("component_info")}

# -- working-document layers -------------------------------------------------------------------
word = obj(
    {
        "id": ref("element_id"),
        "text": {"type": "string", "minLength": 1},
        "bbox": ref("bbox"),
        "confidence": {"type": ["number", "null"], "minimum": 0, "maximum": 1},
        "span": obj(
            {"start": {"type": "integer", "minimum": 0}, "end": {"type": "integer", "minimum": 0}}, ["start", "end"]
        ),
        "line": ref("element_id"),
    },
    ["id", "text", "bbox", "confidence"],
)
line = obj(
    {"id": ref("element_id"), "bbox": ref("bbox"), "word_ids": arr(ref("element_id")), "block": ref("element_id")},
    ["id", "bbox", "word_ids"],
)
block = obj(
    {"id": ref("element_id"), "bbox": ref("bbox"), "line_ids": arr(ref("element_id"))}, ["id", "bbox", "line_ids"]
)
page_text = obj(
    {
        "page": {"type": "integer", "minimum": 1},
        "width": {"type": "number", "exclusiveMinimum": 0},
        "height": {"type": "number", "exclusiveMinimum": 0},
        "text_source": {"type": "string", "enum": ["embedded", "ocr"]},
        "ocr_confidence": {"type": ["number", "null"], "minimum": 0, "maximum": 1},
        "quality": {"type": "object", "additionalProperties": {"type": ["number", "boolean", "string", "null"]}},
        "language": {"type": ["string", "null"], "pattern": "^[a-z]{2,3}(-[A-Za-z0-9]+)*$"},
        "rotation": {"type": "integer", "enum": [0, 90, 180, 270]},
        "text": {"type": "string", "description": "NFC page text; word spans index into it"},
        "words": arr(word),
        "lines": arr(line),
        "blocks": arr(block),
    },
    ["page", "width", "height", "text_source", "ocr_confidence", "quality", "language", "words", "lines", "blocks"],
)
layout_cell = obj(
    {
        "row": {"type": "integer", "minimum": 0},
        "column": {"type": "integer", "minimum": 0},
        "row_span": {"type": "integer", "minimum": 1},
        "column_span": {"type": "integer", "minimum": 1},
        "is_header": {"type": "boolean"},
        "bbox": ref("bbox"),
        "text": {"type": "string"},
        "word_ids": arr(ref("element_id")),
    },
    ["row", "column", "row_span", "column_span", "is_header", "bbox", "text", "word_ids"],
)
layout_table = obj(
    {
        "id": ref("element_id"),
        "page": {"type": "integer", "minimum": 1},
        "bbox": ref("bbox"),
        "row_count": {"type": "integer", "minimum": 0},
        "column_count": {"type": "integer", "minimum": 0},
        "cells": arr(layout_cell),
        "component": {"type": "string"},
    },
    ["id", "page", "bbox", "row_count", "column_count", "cells"],
)
alternative = obj({"code": DOC_TYPE_CODE, "confidence": ref("confidence")}, ["code", "confidence"])

LAYERS: dict[str, tuple[str, dict[str, Any]]] = {
    "source": (
        "Layer source (intake stage): the received file",
        obj(
            {
                "document_id": ref("uuid"),
                "digest": ref("digest"),
                "media_type": {"type": "string", "enum": ["application/pdf"]},
                "input_media_type": {
                    "type": "string",
                    "enum": ["application/pdf", "image/jpeg", "image/png", "image/tiff"],
                },
                "size_bytes": {"type": "integer", "minimum": 0},
                "encrypted": {"type": "boolean"},
                "page_count": {"type": "integer", "minimum": 1},
                "pages": arr(
                    obj(
                        {
                            "page": {"type": "integer", "minimum": 1},
                            "width": {"type": "number", "exclusiveMinimum": 0},
                            "height": {"type": "number", "exclusiveMinimum": 0},
                            "rotation": {"type": "integer", "enum": [0, 90, 180, 270]},
                        },
                        ["page", "width", "height"],
                    ),
                    minItems=1,
                ),
                **META,
            },
            ["document_id", "digest", "media_type", "page_count", "pages"],
        ),
    ),
    "text": (
        "Layer text (text stage): words, lines and blocks with boxes, per page",
        obj({"pages": arr(page_text, minItems=1), **META}, ["pages"]),
    ),
    "layout": (
        "Layer layout (text stage): tables with cells linked to words",
        obj({"tables": arr(layout_table), **META}, ["tables"]),
    ),
    "classification": (
        "Layer classification (classification stage): document type",
        obj(
            {
                "code": DOC_TYPE_CODE,
                "confidence": ref("confidence"),
                "status": ref("status"),
                "alternatives": arr(alternative, maxItems=3),
                "pages": arr({"type": "integer", "minimum": 1}),
                "provenance": ref("provenance"),
                **META,
            },
            ["code", "confidence", "alternatives", "pages", "provenance"],
        ),
    ),
    "entities": ("Layer entities (entities stage)", obj({"entities": arr(ref("entity")), **META}, ["entities"])),
    "fields_tables": (
        "Layer fields_tables (fields stage): template fields and tables",
        obj(
            {"document_type": DOC_TYPE_CODE, "fields": arr(ref("field")), "tables": arr(ref("table")), **META},
            ["document_type", "fields", "tables"],
        ),
    ),
    "personal_data": (
        "Layer personal_data (personal-data stage): marks, never values",
        obj({"marks": arr(ref("personal_data_mark")), **META}, ["marks"]),
    ),
    "validation": (
        "Layer validation (rules stage): rule results",
        obj(
            {"reference_date": {"type": "string", "format": "date"}, "results": arr(ref("validation_result")), **META},
            ["results"],
        ),
    ),
    "standards_mapping": (
        "Layer standards_mapping (mapping stage): vocabulary terms per element",
        obj(
            {
                "document_type": ref("standard_mapping"),
                "elements": arr(
                    obj(
                        {
                            "element_ref": ref("element_id"),
                            "name": {"type": "string"},
                            "standard_mapping": ref("standard_mapping"),
                        },
                        ["element_ref", "standard_mapping"],
                    )
                ),
                **META,
            },
            ["document_type", "elements"],
        ),
    ),
}


def build() -> dict[Path, dict[str, Any]]:
    out: dict[Path, dict[str, Any]] = {}
    for name, (title, body) in LAYERS.items():
        out[SCHEMAS / "layers" / f"{name}.schema.json"] = schema(f"layer:{name}", title, body)
    out.update(extra_schemas())
    return out


# -- output 0.2.0 --------------------------------------------------------------------------------
OUTPUT_VERSION = "0.2.0"
PROBLEM_VERSION = "0.1.0"
DATE_TIME = {"type": "string", "format": "date-time"}
CONFIG_DIGEST = {
    "type": "string",
    "pattern": "^sha256:[0-9a-f]{64}$",
    "description": "digest of the whole configuration used by the run",
}
PAGE = obj(
    {
        "number": {"type": "integer", "minimum": 1},
        "width": {"type": "number", "exclusiveMinimum": 0, "description": "PDF points"},
        "height": {"type": "number", "exclusiveMinimum": 0, "description": "PDF points"},
        "text_source": {"type": "string", "enum": TEXT_SOURCES},
        "language": {"type": "string", "pattern": "^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$"},
        "quality": {
            "type": "object",
            "additionalProperties": {"type": ["number", "boolean", "string", "null"]},
            "description": "text quality signals of the page, never text",
        },
    },
    ["number", "text_source"],
)
COMPONENT = obj(
    {
        "stage": STAGE_CODE,
        "component": {"type": "string", "minLength": 1, "maxLength": 128},
        "version": {"type": "string", "minLength": 1, "maxLength": 64},
        "artifact_digest": {
            "type": "string",
            "pattern": "^(sha256:[0-9a-f]{64}|unknown)$",
            "description": "digest of the image or artifact bundle that ran the component",
        },
        "model_revisions": arr(
            obj(
                {"model": {"type": "string", "minLength": 1}, "revision": {"type": "string", "minLength": 1}},
                ["model", "revision"],
            )
        ),
    },
    ["stage", "component", "version", "artifact_digest"],
)
ERROR = obj(
    {
        "stage": STAGE_CODE,
        "code": {"type": "string", "pattern": "^[A-Z][A-Z0-9-]*$"},
        "message": {"type": "string", "minLength": 1, "maxLength": 500},
    },
    ["stage", "code", "message"],
)
STAGE_RUN = {
    **obj(
        {
            "stage": STAGE_CODE,
            "outcome": {"type": "string", "enum": ["executed", "skipped", "escalated"]},
            "reason_code": {"type": "string", "pattern": "^[A-Z][A-Z0-9-]*$"},
            "component": {"type": "string", "minLength": 1, "maxLength": 128},
            "scope": arr({"type": "integer", "minimum": 1}),
        },
        ["stage", "outcome"],
    ),
    "if": {"properties": {"outcome": {"const": "executed"}}},
    "then": {},
    "else": {"required": ["reason_code"]},
}
# The output's shared definitions: those of the layers, with stage codes and one-language rule messages,
# without the fields that only the working document has
OUTPUT_DEFS = copy.deepcopy(DEFS)
del OUTPUT_DEFS["field"]["properties"]["required"]
del OUTPUT_DEFS["field"]["properties"]["currency"]
del OUTPUT_DEFS["entity"]["properties"]["currency"]
OUTPUT_DEFS["provenance"]["properties"]["stage"] = STAGE_CODE
OUTPUT_DEFS["entity"]["properties"]["normalized_value"] = {"type": ["string", "number", "null"]}
OUTPUT_DEFS["validation_result"]["properties"]["message"] = {"type": "string", "minLength": 1, "maxLength": 500}
OUTPUT_DEFS["validation_result"]["required"] = [
    "rule_id",
    "rule_version",
    "kind",
    "result",
    "severity",
    "element_refs",
]
OUTPUT_BODY = obj(
    {
        "schema_version": {"const": OUTPUT_VERSION},
        "document": obj(
            {
                "document_id": ref("uuid"),
                "digest": ref("digest"),
                "media_type": {"type": "string", "enum": ["application/pdf"]},
                "input_media_type": {
                    "type": "string",
                    "enum": ["application/pdf", "image/jpeg", "image/png", "image/tiff"],
                },
                "page_count": {"type": "integer", "minimum": 1},
                "pages": arr(PAGE, minItems=1),
                "languages": arr({"type": "string", "pattern": "^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$"}),
                "client_reference": {"type": "string", "maxLength": 128},
                "supersedes": ref("uuid"),
            },
            ["document_id", "digest", "media_type", "page_count", "pages"],
        ),
        "processing": obj(
            {
                "pipeline_version": {"type": "string", "minLength": 1},
                "arrangement": {"type": "string", "enum": ["D1", "D2", "D3"]},
                "config_digest": CONFIG_DIGEST,
                "job_id": ref("uuid"),
                "reference_date": {"type": "string", "format": "date"},
                "started_at": DATE_TIME,
                "completed_at": DATE_TIME,
                "status": {"const": "complete"},
                "components": arr(COMPONENT, minItems=1),
                "stage_runs": arr(STAGE_RUN),
                "errors": arr(ERROR),
            },
            ["pipeline_version", "arrangement", "config_digest", "started_at", "completed_at", "status", "components"],
        ),
        "document_type": obj(
            {
                "code": DOC_TYPE_CODE,
                "confidence": ref("confidence"),
                "status": ref("status"),
                "alternatives": arr(alternative, maxItems=3),
                "standard_mapping": ref("standard_mapping"),
                "provenance": ref("provenance"),
            },
            ["code", "confidence", "status", "provenance"],
        ),
        "fields": arr(ref("field")),
        "tables": arr(ref("table")),
        "entities": arr(ref("entity")),
        "personal_data": arr(ref("personal_data_mark")),
        "validation": arr(ref("validation_result")),
    },
    [
        "schema_version",
        "document",
        "processing",
        "document_type",
        "fields",
        "tables",
        "entities",
        "personal_data",
        "validation",
    ],
)

# -- problem 0.1.0 (RFC 9457) -----------------------------------------------------------------------
VIOLATION = obj(
    {
        "rule_id": {"type": "string", "pattern": "^[A-Z][A-Z0-9-]*$"},
        "stage": STAGE_CODE,
        "component": {"type": "string", "minLength": 1, "description": "name and version"},
        "element_type": {
            "type": "string",
            "enum": ["document_type", "field", "table", "cell", "entity", "personal_data"],
        },
        "element_label": ref("message"),
        "element_path": {"type": "string", "pattern": "^(/([^/~]|~[01])*)+$", "description": "JSON Pointer"},
        "page": {"type": ["integer", "null"], "minimum": 1},
        "message": ref("message"),
    },
    [
        "rule_id",
        "stage",
        "component",
        "element_type",
        "element_label",
        "element_path",
        "page",
        "message",
    ],
)
FAILURE = obj(
    {
        "reason_code": {"type": "string", "enum": REASON_CODES},
        "stage": STAGE_CODE,
        "message": ref("message"),
    },
    ["reason_code", "stage", "message"],
)
PROBLEM_BODY = {
    **obj(
        {
            "type": {"type": "string", "format": "uri", "pattern": "^urn:ai4evidence:problem:[a-z0-9-]+$"},
            "title": {"type": "string", "minLength": 1, "maxLength": 200},
            "status": {"type": "integer", "enum": [422, 500]},
            "detail": {"type": "string", "maxLength": 500},
            "instance": {"type": "string", "format": "uri-reference", "minLength": 1},
            "document_id": ref("uuid"),
            "job_id": ref("uuid"),
            "client_reference": {"type": "string", "maxLength": 128},
            "digest": ref("digest"),
            "outcome": {"type": "string", "enum": ["rejected", "failed"]},
            "pipeline_version": {"type": "string"},
            "config_digest": CONFIG_DIGEST,
            "violations": arr(VIOLATION, minItems=1),
            "failure": FAILURE,
        },
        ["type", "title", "status", "document_id", "job_id", "outcome"],
    ),
    "allOf": [
        {
            "if": {"properties": {"outcome": {"const": "rejected"}}, "required": ["outcome"]},
            "then": {
                "required": ["violations"],
                "properties": {"status": {"const": 422}},
                "not": {"required": ["failure"]},
            },
        },
        {
            "if": {"properties": {"outcome": {"const": "failed"}}, "required": ["outcome"]},
            "then": {"required": ["failure"], "not": {"required": ["violations"]}},
        },
    ],
}


def extra_schemas() -> dict[Path, dict[str, Any]]:
    return {
        SCHEMAS / f"ai4evidence-output.schema.{OUTPUT_VERSION}.json": schema(
            f"output:{OUTPUT_VERSION}",
            f"AI4Evidence output {OUTPUT_VERSION}",
            OUTPUT_BODY,
            "Labelled, traceable data from one supporting document. Every element carries provenance with at "
            "least one page region. No file name is stored anywhere.",
            OUTPUT_DEFS,
        ),
        SCHEMAS / f"ai4evidence-problem.schema.{PROBLEM_VERSION}.json": schema(
            f"problem:{PROBLEM_VERSION}",
            f"AI4Evidence problem report {PROBLEM_VERSION} (RFC 9457 problem details)",
            PROBLEM_BODY,
            "A rejected (HTTP 422, provenance or schema violations) or failed (reason code) document. Messages never "
            "contain document text.",
        ),
    }


def render(data: dict[str, Any]) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    stale = []
    for path, data in build().items():
        text = render(data)
        if args.check:
            if not path.exists() or path.read_text(encoding="utf-8") != text:
                stale.append(path)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
    for p in stale:
        print(f"stale: {p.relative_to(REPO)} (run tools/build_schemas.py)")
    return 1 if stale else 0


if __name__ == "__main__":
    sys.exit(main())
