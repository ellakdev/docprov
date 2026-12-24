# SPDX-License-Identifier: EUPL-1.2
"""Thresholds from `config/thresholds.yaml`, one per kind of element."""

from pathlib import Path
from typing import Any

from ai4evidence.textview import load_yaml

SECTIONS = ("document_type", "entities", "fields", "tables", "personal_data")


class Thresholds:
    def __init__(self, data: dict[str, Any]):
        self.data = data

    @classmethod
    def load(cls, config_dir: Path) -> Thresholds:
        p = config_dir / "thresholds.yaml"
        return cls(load_yaml(p) if p.exists() else {})

    def missing(self) -> list[str]:
        """Kinds of element without a section in the file; the code defaults apply to them."""
        return [s for s in SECTIONS if s not in self.data]

    def document_type(self, code: str) -> float:
        d = self.data.get("document_type", {}) or {}
        return float((d.get("per_type") or {}).get(code, d.get("default", 0.7)))

    def unknown_below(self) -> float:
        return float((self.data.get("document_type", {}) or {}).get("unknown_below", 0.45))

    def entity(self, etype: str, scheme: str | None = None) -> float:
        d = self.data.get("entities", {}) or {}
        per = ((d.get("per_type") or {}).get(etype)) or {}
        if scheme and scheme in per:
            return float(per[scheme])
        return float(per.get("default", d.get("default", 0.6)))

    def field(self, doc_type: str, name: str) -> float:
        d = self.data.get("fields", {}) or {}
        per = d.get("per_field") or {}
        return float(per.get(f"{doc_type}.{name}", per.get(name, d.get("default", 0.6))))


def status(confidence: float, threshold: float) -> str:
    return "accepted" if confidence >= threshold else "below_threshold"
