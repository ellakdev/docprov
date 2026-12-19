# SPDX-License-Identifier: EUPL-1.2
"""Export the Markdown report to PDF for submission (reportlab + markdown-it-py; DejaVu fonts for Greek).

Supports what the renderer emits: headings, paragraphs with bold, italic and code, bullet lists, tables
and code blocks. HTML comments are dropped."""

from __future__ import annotations

import html
from pathlib import Path
from typing import Any

FONT_DIRS = [Path("/usr/share/fonts/truetype/dejavu"), Path("/usr/share/fonts/dejavu")]


def _fonts() -> tuple[str, str, str, str]:
    from reportlab.lib.fonts import addMapping
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont

    for d in FONT_DIRS:
        if (d / "DejaVuSans.ttf").exists():
            files = {
                "DV": "DejaVuSans.ttf",
                "DV-B": "DejaVuSans-Bold.ttf",
                "DV-I": "DejaVuSans-Oblique.ttf",
                "DV-BI": "DejaVuSans-BoldOblique.ttf",
                "DVM": "DejaVuSansMono.ttf",
            }
            fallback = {"DV-B": "DV", "DV-I": "DV", "DV-BI": "DV-B", "DVM": "DV"}  # italics are optional
            for name, f in files.items():
                path = d / f
                if not path.exists():
                    path = d / files[fallback[name]]
                    if not path.exists():
                        path = d / files["DV"]
                pdfmetrics.registerFont(TTFont(name, str(path)))
            addMapping("DV", 0, 0, "DV")
            addMapping("DV", 1, 0, "DV-B")
            addMapping("DV", 0, 1, "DV-I")
            addMapping("DV", 1, 1, "DV-BI")
            return "DV", "DV-B", "DVM", "DV-I"
    raise RuntimeError("DejaVu fonts not found (needed for Greek text); install fonts-dejavu-core")


def _inline(children: list[Any] | None) -> str:
    out = []
    for t in children or []:
        if t.type == "text":
            out.append(html.escape(t.content, quote=False))
        elif t.type == "code_inline":
            out.append(f'<font face="DVM">{html.escape(t.content, quote=False)}</font>')
        elif t.type == "strong_open":
            out.append("<b>")
        elif t.type == "strong_close":
            out.append("</b>")
        elif t.type == "em_open":
            out.append("<i>")
        elif t.type == "em_close":
            out.append("</i>")
        elif t.type in ("softbreak", "hardbreak"):
            out.append(" ")
        elif t.type == "html_inline":
            continue
        else:
            out.append(html.escape(getattr(t, "content", "") or "", quote=False))
    return "".join(out)


def export(md: Path, out: Path) -> None:
    from markdown_it import MarkdownIt
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import LongTable, Paragraph, Preformatted, SimpleDocTemplate, Spacer, TableStyle

    reg, bold, mono, _ = _fonts()
    st = {
        "p": ParagraphStyle("p", fontName=reg, fontSize=9, leading=12, spaceAfter=5),
        "li": ParagraphStyle("li", fontName=reg, fontSize=9, leading=12, leftIndent=12, bulletIndent=3, spaceAfter=2),
        "h1": ParagraphStyle("h1", fontName=bold, fontSize=16, leading=20, spaceAfter=8),
        "h2": ParagraphStyle("h2", fontName=bold, fontSize=13, leading=16, spaceBefore=10, spaceAfter=6),
        "h3": ParagraphStyle("h3", fontName=bold, fontSize=11, leading=14, spaceBefore=8, spaceAfter=4),
        "td": ParagraphStyle("td", fontName=reg, fontSize=6.5, leading=8),
        "th": ParagraphStyle("th", fontName=bold, fontSize=6.5, leading=8),
        "pre": ParagraphStyle(
            "pre", fontName=mono, fontSize=7.5, leading=9.5, backColor=colors.whitesmoke, borderPadding=4, spaceAfter=6
        ),
    }
    page = landscape(A4)
    width = page[0] - 30 * mm
    tokens = MarkdownIt("commonmark").enable("table").parse(md.read_text(encoding="utf-8"))
    flow: list[Any] = []
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if t.type == "heading_open":
            flow.append(Paragraph(_inline(tokens[i + 1].children), st[t.tag if t.tag in st else "h3"]))
            i += 3
            continue
        if t.type == "paragraph_open":
            style = st["li"] if flow and t.level > 0 else st["p"]
            text = _inline(tokens[i + 1].children)
            if t.level > 0:
                flow.append(Paragraph(text, style, bulletText="•"))
            elif text.strip():
                flow.append(Paragraph(text, style))
            i += 3
            continue
        if t.type in ("fence", "code_block"):
            flow.append(Preformatted(t.content.rstrip("\n"), st["pre"]))
        elif t.type == "table_open":
            rows: list[list[Any]] = []
            j = i + 1
            row: list[Any] = []
            while tokens[j].type != "table_close":
                tj = tokens[j]
                if tj.type == "tr_open":
                    row = []
                elif tj.type in ("th_open", "td_open"):
                    row.append(Paragraph(_inline(tokens[j + 1].children), st["th" if tj.type == "th_open" else "td"]))
                elif tj.type == "tr_close":
                    rows.append(row)
                j += 1
            ncol = max(len(r) for r in rows)
            lens = [max(len(tokens_text(r[c])) for r in rows if c < len(r)) for c in range(ncol)]
            weights = [min(max(x, 11), 60) for x in lens]
            cw = [width * w / sum(weights) for w in weights]
            tbl = LongTable(rows, colWidths=cw, repeatRows=1)
            tbl.setStyle(
                TableStyle(
                    [
                        ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8eef4")),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("LEFTPADDING", (0, 0), (-1, -1), 2),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 2),
                    ]
                )
            )
            flow += [tbl, Spacer(1, 6)]
            i = j
        i += 1
    doc = SimpleDocTemplate(
        str(out),
        pagesize=page,
        leftMargin=15 * mm,
        rightMargin=15 * mm,
        topMargin=14 * mm,
        bottomMargin=14 * mm,
        title="AI4Evidence interim evaluation and validation report (Π2.2)",
        author="AI4Evidence",
        invariant=1,
    )

    def footer(canvas: Any, d: Any) -> None:
        canvas.saveState()
        canvas.setFont(reg, 7)
        canvas.drawRightString(page[0] - 15 * mm, 8 * mm, f"Π2.2 interim evaluation report · page {d.page}")
        canvas.restoreState()

    out.parent.mkdir(parents=True, exist_ok=True)
    doc.build(flow, onFirstPage=footer, onLaterPages=footer)


def tokens_text(p: Any) -> str:
    return str(getattr(p, "text", "") or "")
