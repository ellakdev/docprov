# SPDX-License-Identifier: EUPL-1.2
"""Boxes in PDF points, origin top-left: [x0, y0, x1, y1]. Lines, blocks and reading order."""

import statistics
import unicodedata
from dataclasses import dataclass, field

Box = list[float]


def union(boxes: list[Box]) -> Box:
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


def rnd(box: Box) -> Box:
    return [round(v, 2) for v in box]


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


@dataclass
class Word:
    text: str
    box: Box
    confidence: float | None = None
    line_key: tuple[int, ...] | None = None  # OCR: (block, paragraph, line) from the engine


@dataclass
class Line:
    words: list[Word] = field(default_factory=list)

    @property
    def box(self) -> Box:
        return union([w.box for w in self.words])


def group_lines(words: list[Word]) -> list[Line]:
    """Group words into lines: by the engine's line key when present, else by vertical overlap."""
    if words and all(w.line_key is not None for w in words):
        by_key: dict[tuple[int, ...], Line] = {}
        for w in words:
            by_key.setdefault(w.line_key or (), Line()).words.append(w)
        lines = list(by_key.values())
    else:
        lines = []
        for w in sorted(words, key=lambda w: ((w.box[1] + w.box[3]) / 2, w.box[0])):
            h = w.box[3] - w.box[1]
            placed = False
            for ln in reversed(lines[-3:]):
                lb = ln.box
                overlap = min(lb[3], w.box[3]) - max(lb[1], w.box[1])
                if overlap >= 0.5 * min(h, lb[3] - lb[1]):
                    ln.words.append(w)
                    placed = True
                    break
            if not placed:
                lines.append(Line([w]))
    for ln in lines:
        ln.words.sort(key=lambda w: w.box[0])
    lines.sort(key=lambda ln: (round(ln.box[1], 0), ln.box[0]))
    return lines


def group_blocks(lines: list[Line]) -> list[list[int]]:
    """Consecutive lines with a small vertical gap and horizontal overlap form a block (indices)."""
    if not lines:
        return []
    heights = [ln.box[3] - ln.box[1] for ln in lines]
    med = statistics.median(heights) if heights else 10.0
    blocks: list[list[int]] = [[0]]
    for i in range(1, len(lines)):
        prev, cur = lines[i - 1].box, lines[i].box
        gap = cur[1] - prev[3]
        horiz = min(prev[2], cur[2]) - max(prev[0], cur[0])
        if gap <= 1.2 * med and horiz > 0:
            blocks[-1].append(i)
        else:
            blocks.append([i])
    return blocks
