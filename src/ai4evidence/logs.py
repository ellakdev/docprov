# SPDX-License-Identifier: EUPL-1.2
"""Structured logging for stages: JSON lines with IDs, timings and codes only.

Free text is not accepted. Every value must be a number, a boolean, None, or a string that looks like
an identifier or a code (UUID, stage id, reason code, component name). Anything else is replaced by
"<redacted>", so document text can never reach a log line by accident.
"""

import json
import re
import sys
import time
from typing import Any

SAFE = re.compile(r"^[A-Za-z0-9_.:/+\-]{0,80}$")
KEYS = {
    "stage",
    "event",
    "document_id",
    "job_id",
    "code",
    "duration_ms",
    "component",
    "version",
    "page",
    "pages",
    "count",
    "exit_code",
    "layer",
    "errors",
    "element_id",
    "rule_id",
    "result",
    "status",
    "exception",
    "text_source",
    "language",
    "words",
}


def _clean(value: Any) -> Any:
    if value is None or isinstance(value, bool | int | float):
        return value
    if isinstance(value, str) and SAFE.match(value):
        return value
    return "<redacted>"


def log(event: str, **fields: Any) -> None:
    rec: dict[str, Any] = {"ts": round(time.time(), 3), "event": _clean(event)}
    for k, v in fields.items():
        if k in KEYS:
            rec[k] = _clean(v)
    sys.stderr.write(json.dumps(rec, ensure_ascii=True) + "\n")
    sys.stderr.flush()
