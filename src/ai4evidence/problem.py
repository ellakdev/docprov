# SPDX-License-Identifier: EUPL-1.2
"""RFC 9457 problem details (schema 0.1.0) for rejected and failed documents. Never carries content."""

import datetime as dt
from typing import Any

from ai4evidence import __version__

SCHEMA_VERSION = "0.1.0"
FAILURE_MESSAGES = {
    "FILE-CORRUPT": ("Το αρχείο είναι κατεστραμμένο ή δεν διαβάζεται.", "The file is corrupt or unreadable."),
    "FILE-ENCRYPTED": ("Το αρχείο είναι κρυπτογραφημένο.", "The file is encrypted."),
    "FILE-UNSUPPORTED-TYPE": ("Ο τύπος αρχείου δεν υποστηρίζεται.", "The file type is not supported."),
    "FILE-TOO-LARGE": ("Το αρχείο υπερβαίνει το όριο μεγέθους.", "The file exceeds the size limit."),
    "FILE-PAGE-LIMIT": ("Το αρχείο υπερβαίνει το όριο σελίδων.", "The file exceeds the page limit."),
    "STAGE-ERROR": ("Σφάλμα επεξεργασίας σε στάδιο.", "A processing stage failed."),
}


def now() -> str:
    return dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _base(ids: dict[str, Any]) -> dict[str, Any]:
    p: dict[str, Any] = {
        "instance": f"urn:uuid:{ids['job_id']}",
        "schema_version": SCHEMA_VERSION,
        "document_id": ids["document_id"],
        "job_id": ids["job_id"],
    }
    if ids.get("client_reference"):
        p["client_reference"] = ids["client_reference"]
    if ids.get("digest"):
        p["document_digest"] = ids["digest"]
    return p


def rejected(ids: dict[str, Any], violations: list[dict[str, Any]]) -> dict[str, Any]:
    n = len(violations)
    return {
        "type": "urn:ai4evidence:problem:provenance-missing",
        "title": "Output rejected: elements without provenance",
        "title_el": "Η έξοδος απορρίφθηκε: στοιχεία χωρίς προέλευση",
        "status": 422,
        "detail": f"{n} element{'s' if n != 1 else ''} without a page region.",
        **_base(ids),
        "outcome": "rejected",
        "pipeline_version": __version__,
        "occurred_at": now(),
        "violations": violations,
    }


def failed(ids: dict[str, Any], stage: str, reason_code: str) -> dict[str, Any]:
    code = reason_code if reason_code in FAILURE_MESSAGES else "STAGE-ERROR"
    el, en = FAILURE_MESSAGES[code]
    return {
        "type": "urn:ai4evidence:problem:" + code.lower(),
        "title": "Document processing failed",
        "title_el": "Η επεξεργασία του εγγράφου απέτυχε",
        "status": 422 if code.startswith("FILE-") else 500,
        **_base(ids),
        "outcome": "failed",
        "pipeline_version": __version__,
        "occurred_at": now(),
        "failure": {"reason_code": code, "stage": stage, "message": {"el": el, "en": en}},
    }
