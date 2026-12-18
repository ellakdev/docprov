# SPDX-License-Identifier: EUPL-1.2
"""The working document: one JSON file per input document, one layer per stage.

This module is the only code that reads or writes the working-document file. Storage may change
later (a database, DocLang XML); callers only use the interface below.
"""

import json
import os
import tempfile
import uuid
from pathlib import Path
from typing import Any

LAYERS = (
    "source",
    "text",
    "layout",
    "classification",
    "entities",
    "fields_tables",
    "personal_data",
    "validation",
    "standards_mapping",
)


class WorkingDocument:
    def __init__(self, path: Path, data: dict[str, Any]):
        self.path = Path(path)
        self.data = data

    # -- construction ---------------------------------------------------------------------
    @classmethod
    def new(
        cls,
        path: str | Path,
        *,
        reference_date: str | None = None,
        client_reference: str | None = None,
        document_id: str | None = None,
        job_id: str | None = None,
    ) -> WorkingDocument:
        data = {
            "document_id": document_id or str(uuid.uuid4()),
            "job_id": job_id or str(uuid.uuid4()),
            "submission": {"reference_date": reference_date, "client_reference": client_reference},
            "layers": {},
        }
        wd = cls(Path(path), data)
        wd.save()
        return wd

    @classmethod
    def load(cls, path: str | Path) -> WorkingDocument:
        p = Path(path)
        data = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or "layers" not in data or "document_id" not in data:
            raise ValueError("not a working document")
        return cls(p, data)

    # -- access ---------------------------------------------------------------------------
    @property
    def document_id(self) -> str:
        return str(self.data["document_id"])

    @property
    def job_id(self) -> str:
        return str(self.data["job_id"])

    @property
    def submission(self) -> dict[str, Any]:
        return dict(self.data.get("submission") or {})

    def layer(self, name: str) -> Any | None:
        return self.data.get("layers", {}).get(name)

    def merge_layer(self, name: str, content: Any) -> None:
        if name not in LAYERS:
            raise KeyError(f"unknown layer {name}")
        self.data.setdefault("layers", {})[name] = content

    # -- persistence ----------------------------------------------------------------------
    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".wd-", suffix=".json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(self.data, fh, ensure_ascii=False, indent=1)
            os.replace(tmp, self.path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
