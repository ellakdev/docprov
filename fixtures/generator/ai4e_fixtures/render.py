# SPDX-License-Identifier: EUPL-1.2
"""Tiny layout engine on reportlab that records a box for every labelled value.

Boxes are in PDF points, origin top-left of the page: [x0, y0, x1, y1].
"""
import os
import random

from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

FONT_DIR = os.path.join(os.path.dirname(__file__), "fonts")
FAMILIES = {
    "sans": ("DejaVuSans", "DejaVuSans-Bold"),
    "serif": ("DejaVuSerif", "DejaVuSerif-Bold"),
    "condensed": ("DejaVuSansCondensed", "DejaVuSans-Bold"),
}
_registered = False

FOOTER = "ΣΥΝΘΕΤΙΚΟ ΕΓΓΡΑΦΟ ΔΟΚΙΜΩΝ · SYNTHETIC TEST DOCUMENT · ΔΕΝ ΙΣΧΥΕΙ / NOT VALID"


def register_fonts():
    global _registered
    if _registered:
        return
    for name in {n for pair in FAMILIES.values() for n in pair} | {"DejaVuSansMono"}:
        pdfmetrics.registerFont(TTFont(name, os.path.join(FONT_DIR, name + ".ttf")))
    _registered = True


class Doc:
    """One PDF being drawn. Keeps a cursor, a style and the list of field boxes."""

    def __init__(self, path, rng: random.Random, family=None, title_meta="Synthetic test document"):
        register_fonts()
        self.rng = rng
        self.W, self.H = A4
        self.c = canvas.Canvas(path, pagesize=A4, invariant=1)
        self.c.setTitle(title_meta)
        self.c.setAuthor("ai4e_fixtures")
        self.family = family or rng.choice(list(FAMILIES))
        self.font, self.bold = FAMILIES[self.family]
        self.size = rng.choice([9, 9.5, 10, 10.5, 11])
        self.left = rng.randint(50, 72)
        self.right = self.W - rng.randint(50, 72)
        self.label_w = rng.randint(150, 200)
        self.lead = self.size * rng.uniform(1.55, 1.95)
        self.y = self.H - rng.randint(55, 80)  # baseline, bottom-left origin (reportlab)
        self.page = 1
        self.fields = []
        self.pages = [{"width": self.W, "height": self.H}]
        self.style = rng.choice(["colon", "table"])

    # -- primitives ---------------------------------------------------------
    def _box(self, x, baseline, text, font, size):
        w = pdfmetrics.stringWidth(text, font, size)
        asc, desc = pdfmetrics.getAscentDescent(font, size)
        return [round(x, 2), round(self.H - (baseline + asc), 2), round(x + w, 2), round(self.H - (baseline + desc), 2)]

    def text(self, s, x=None, size=None, bold=False, center=False, gap=None):
        size = size or self.size
        font = self.bold if bold else self.font
        self.c.setFont(font, size)
        if center:
            w = pdfmetrics.stringWidth(s, font, size)
            x = (self.W - w) / 2
        x = self.left if x is None else x
        self.c.drawString(x, self.y, s)
        box = self._box(x, self.y, s, font, size)
        self.y -= gap if gap is not None else size * 1.6
        return box

    def space(self, k=1.0):
        self.y -= self.lead * k

    def rule(self):
        self.c.setLineWidth(0.6)
        self.c.line(self.left, self.y + self.size * 0.6, self.right, self.y + self.size * 0.6)
        self.y -= self.size * 0.8

    def record(self, name, value, normalized, box, page=None, pii=None):
        f = {"name": name, "value": value, "normalized": normalized, "page": page or self.page, "bbox": box}
        if pii:
            f["personal_data"] = pii
        self.fields.append(f)
        return f

    def ensure(self, need):
        if self.y - need < 70:
            self.new_page()

    def new_page(self):
        self.footer()
        self.c.showPage()
        self.page += 1
        self.pages.append({"width": self.W, "height": self.H})
        self.y = self.H - self.rng.randint(55, 80)

    def footer(self):
        self.c.setFont(self.font, 6.5)
        self.c.setFillGray(0.35)
        w = pdfmetrics.stringWidth(FOOTER, self.font, 6.5)
        self.c.drawString((self.W - w) / 2, 28, FOOTER)
        self.c.drawRightString(self.right, 40, f"{self.page}")
        self.c.setFillGray(0)

    # -- labelled field ------------------------------------------------------
    def field(self, label, name, value, normalized=None, pii=None, bold_value=False):
        """Draw `label` + `value` on one row and record the value's box."""
        if value is None:  # missing-field edge case: draw label, leave value empty
            self.ensure(self.lead)
            self.c.setFont(self.font, self.size)
            self.c.drawString(self.left, self.y, label + (":" if self.style == "colon" else ""))
            self.y -= self.lead
            return None
        self.ensure(self.lead)
        size = self.size
        font = self.bold if bold_value else self.font
        vx = self.left + self.label_w
        while pdfmetrics.stringWidth(value, font, size) > self.right - vx and size > 6:
            size -= 0.5
        lsize = self.size
        ltext = label if self.style == "table" else label + ":"
        while pdfmetrics.stringWidth(ltext, self.font, lsize) > self.label_w - 10 and lsize > 6:
            lsize -= 0.5
        self.c.setFont(self.font, lsize)
        if self.style == "table":
            top = self.y + self.size * 1.05
            h = self.lead
            self.c.setLineWidth(0.4)
            self.c.rect(self.left - 4, top - h, self.right - self.left + 8, h)
            self.c.line(vx - 6, top - h, vx - 6, top)
            self.c.setFont(self.font, lsize)
            self.c.drawString(self.left, self.y, label)
        else:
            self.c.drawString(self.left, self.y, label + ":")
        self.c.setFont(font, size)
        self.c.drawString(vx, self.y, value)
        box = self._box(vx, self.y, value, font, size)
        self.y -= self.lead
        return self.record(name, value, normalized if normalized is not None else value, box, pii=pii)

    def paragraph(self, text, name=None, normalized=None, width=None, size=None, pii=None):
        """Wrap text; record one box spanning all lines (union)."""
        size = size or self.size
        width = width or (self.right - self.left)
        words, line, lines = text.split(), "", []
        for w in words:
            t = (line + " " + w).strip()
            if pdfmetrics.stringWidth(t, self.font, size) > width:
                lines.append(line)
                line = w
            else:
                line = t
        if line:
            lines.append(line)
        boxes = []
        self.c.setFont(self.font, size)
        for ln in lines:
            self.ensure(size * 1.5)
            self.c.setFont(self.font, size)
            self.c.drawString(self.left, self.y, ln)
            boxes.append((self.page, self._box(self.left, self.y, ln, self.font, size)))
            self.y -= size * 1.45
        if name:
            pages = {p for p, _ in boxes}
            if len(pages) == 1:
                bs = [b for _, b in boxes]
                union = [min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs)]
                self.record(name, text, normalized if normalized is not None else text, union, page=boxes[0][0], pii=pii)
            else:  # spans pages: record first page's part only, flag it
                bs = [b for p, b in boxes if p == boxes[0][0]]
                union = [min(b[0] for b in bs), min(b[1] for b in bs), max(b[2] for b in bs), max(b[3] for b in bs)]
                f = self.record(name, text, normalized if normalized is not None else text, union, page=boxes[0][0], pii=pii)
                f["spans_pages"] = sorted(pages)
        return boxes

    def qr_like(self, seed_text):
        """Pseudo-random square pattern (not a real QR code)."""
        r = random.Random(seed_text)
        n, cell = 21, 2.6
        x0, y0 = self.right - n * cell, self.H - 60 - n * cell
        self.c.setFillGray(0)
        for i in range(n):
            for j in range(n):
                if r.random() < 0.45:
                    self.c.rect(x0 + i * cell, y0 + j * cell, cell, cell, stroke=0, fill=1)

    def stamp(self, lines):
        """Faint round stamp with text (not any real authority's seal)."""
        cx, cy, rad = self.right - 90, max(self.y - 40, 120), 42
        self.c.saveState()
        self.c.setStrokeColorRGB(0.2, 0.3, 0.7)
        self.c.setFillColorRGB(0.2, 0.3, 0.7)
        self.c.setLineWidth(1.2)
        self.c.circle(cx, cy, rad)
        self.c.circle(cx, cy, rad - 6)
        self.c.setFont(self.font, 6)
        for k, ln in enumerate(lines):
            self.c.drawCentredString(cx, cy + 6 - k * 8, ln)
        self.c.restoreState()

    def save(self):
        self.footer()
        self.c.save()
