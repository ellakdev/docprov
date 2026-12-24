# SPDX-License-Identifier: EUPL-1.2
"""Gold data derived from the synthetic labels: entities (Λ4), personal-data spans (Λ6) and field values (Λ3, Λ7).

The labels list every generated value with its page and box. Entity gold is derived from them by field name
(e.g. `issue_date` → DATE, `legal_name` → ORGANIZATION); values the generator prints without a label (issuing
authority, boilerplate) are not in the gold, so precision counts them as false positives (see the report).
"""

from __future__ import annotations

import re
from typing import Any

# label field name (last segment, array index dropped) → (entity type, scheme)
ENTITY_OF_FIELD: list[tuple[str, str, str | None]] = [
    (r"(^|\.)(afm)$", "IDENTIFIER", "AFM"),
    (r"(^|\.)amka$", "IDENTIFIER", "AMKA"),
    (r"(^|\.)iban$", "IDENTIFIER", "IBAN"),
    (r"(^|\.)id_card$", "IDENTIFIER", "ADT"),
    (r"^gemi_number$", "IDENTIFIER", "GEMI"),
    (
        r"(^|\.)(issue_date|valid_from|valid_until|registration_date|gemi_registration_date|birth_date|declaration_date|from|date)$",
        "DATE",
        None,
    ),
    (r"^capital$", "MONETARY_AMOUNT", None),
    (r"^(protocol_number|certificate_number)$", "DOCUMENT_NUMBER", None),
    (r"^legal_name$", "ORGANIZATION", None),
    (r"(^|\.)(name|first_name|surname|father_name|mother_name)$", "PERSON", None),
    (r"(^|\.)(address|birth_place|residence)$", "LOCATION", None),
]
ENTITY_TYPES = ["IDENTIFIER", "DATE", "MONETARY_AMOUNT", "DOCUMENT_NUMBER", "ORGANIZATION", "PERSON", "LOCATION"]

# label personal-data category → pipeline category (config/personal_data.yaml)
PD_CATEGORY = {
    "name": "name",
    "family": "name",
    "tax_id": "tax_identifier",
    "address": "address",
    "birth_place": "address",
    "birth_date": "date_of_birth",
    "email": "contact",
    "phone": "contact",
    "id_number": "national_identifier",
    "social_security_number": "social_security_number",
    "financial_account": "financial_account",
}


def generic(name: str) -> str:
    return re.sub(r"\[\d+\]", "", name)


def entity_type(name: str) -> tuple[str, str | None] | None:
    g = generic(name)
    for pat, typ, scheme in ENTITY_OF_FIELD:
        if re.search(pat, g):
            return typ, scheme
    return None


def entities(labels: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for f in labels.get("fields", []):
        et = entity_type(f["name"])
        if et and f.get("bbox") and f.get("value"):
            out.append(
                {
                    "type": et[0],
                    "scheme": et[1],
                    "page": f["page"],
                    "bbox": f["bbox"],
                    "value": f["value"],
                    "normalized": f.get("normalized"),
                    "field": f["name"],
                }
            )
    return out


def personal_data(labels: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for f in labels.get("fields", []):
        cat = f.get("personal_data")
        if cat and f.get("bbox") and f.get("value"):
            out.append(
                {
                    "category": PD_CATEGORY.get(cat, cat),
                    "label_category": cat,
                    "page": f["page"],
                    "bbox": f["bbox"],
                    "field": f["name"],
                }
            )
    return out


def all_boxes(labels: dict[str, Any]) -> list[tuple[int, list[float]]]:
    return [(f["page"], f["bbox"]) for f in labels.get("fields", []) if f.get("bbox")]
