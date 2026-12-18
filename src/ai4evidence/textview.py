# SPDX-License-Identifier: EUPL-1.2
"""Read-side helpers over the `text` layer shared by the classification, entities, fields and personal-data stages.

Labels are compared after `norm()`: Unicode decomposition, combining marks removed, case folded and
everything but letters and digits dropped, so `Α.Φ.Μ.:`, `ΑΦΜ` and polytonic OCR variants compare equal.
"""

import difflib
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from ai4evidence import paths

JUNK = re.compile(r"^[\W_]+$")
LEAD_TRAIL = "'\"“”‘’`´|:;·,-–—_ "


def norm(s: str) -> str:
    d = unicodedata.normalize("NFD", s)
    d = "".join(c for c in d if not unicodedata.combining(c))
    return "".join(c for c in d.casefold() if c.isalnum())


def similar(a: str, b: str) -> float:
    if a == b:
        return 1.0
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b).ratio()


def union(boxes: list[list[float]]) -> list[float]:
    return [
        round(min(b[0] for b in boxes), 2),
        round(min(b[1] for b in boxes), 2),
        round(max(b[2] for b in boxes), 2),
        round(max(b[3] for b in boxes), 2),
    ]


def solid(box: list[float]) -> list[float]:
    """A box with positive width and height (degenerate glyph boxes get a hairline extent)."""
    x0, y0, x1, y1 = box
    if x1 <= x0:
        x1 = x0 + 0.5
    if y1 <= y0:
        y1 = y0 + 0.5
    return [x0, y0, x1, y1]


@dataclass
class Page:
    """One page of the text layer, indexed."""

    raw: dict[str, Any]

    def __post_init__(self) -> None:
        self.no: int = self.raw["page"]
        self.width: float = self.raw["width"]
        self.height: float = self.raw["height"]
        self.text: str = self.raw.get("text", "")
        self.words: list[dict[str, Any]] = self.raw.get("words", [])
        self.by_id = {w["id"]: w for w in self.words}
        self.lines = [[self.by_id[i] for i in ln["word_ids"] if i in self.by_id] for ln in self.raw.get("lines", [])]

    def box(self) -> list[float]:
        return [0.0, 0.0, round(self.width, 2), round(self.height, 2)]

    def words_in_span(self, start: int, end: int) -> list[dict[str, Any]]:
        return [w for w in self.words if w["span"]["start"] < end and w["span"]["end"] > start]

    def region(self, words: list[dict[str, Any]], span: tuple[int, int] | None = None) -> dict[str, Any]:
        r: dict[str, Any] = {"page": self.no, "bbox": solid(union([w["bbox"] for w in words]))}
        if span is None:
            span = (min(w["span"]["start"] for w in words), max(w["span"]["end"] for w in words))
        r["text_span"] = {"start": span[0], "end": span[1]}
        return r

    def ocr_confidence(self, words: list[dict[str, Any]]) -> float | None:
        vals = [w["confidence"] for w in words if w.get("confidence") is not None]
        return min(vals) if vals else None


def pages(text_layer: dict[str, Any]) -> list[Page]:
    return [Page(p) for p in text_layer.get("pages", [])]


def clean_tokens(words: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop OCR junk tokens (punctuation only) at the edges and inside a value."""
    return [w for w in words if not JUNK.match(w["text"])]


def clean_text(words: list[dict[str, Any]]) -> str:
    return " ".join(w["text"] for w in words).strip(LEAD_TRAIL)


def config_dir(config_path: Path | None) -> Path:
    """The configuration directory a stage config sits in (`<dir>/stages/sN.yaml`), or the bundled one."""
    if config_path is not None and config_path.parent.name == "stages":
        return config_path.parent.parent
    return paths.config_dir()


def load_yaml(path: Path) -> Any:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
