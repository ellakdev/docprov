# SPDX-License-Identifier: EUPL-1.2
"""Words from a page's embedded text layer (pypdfium2), in PDF points from the top-left."""

import pypdfium2 as pdfium

from ai4evidence.text.geometry import Box, Word, nfc

BREAKS = set(" \t\r\n\u00a0\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u202f\u205f\u3000")


def _to_display(box: tuple[float, float, float, float], crop: tuple[float, float, float, float], rot: int) -> Box:
    left, bottom, right, top = box
    cl, cb, cr, ct = crop
    w, h = cr - cl, ct - cb
    # unrotated, top-left origin
    u0, v0, u1, v1 = left - cl, ct - top, right - cl, ct - bottom
    corners = [(u0, v0), (u1, v0), (u0, v1), (u1, v1)]
    if rot == 90:
        pts = [(h - v, u) for u, v in corners]
    elif rot == 180:
        pts = [(w - u, h - v) for u, v in corners]
    elif rot == 270:
        pts = [(v, w - u) for u, v in corners]
    else:
        pts = corners
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return [min(xs), min(ys), max(xs), max(ys)]


def page_text(page: pdfium.PdfPage) -> str:
    tp = page.get_textpage()
    try:
        return str(tp.get_text_range(0, tp.count_chars()))
    finally:
        tp.close()


def words(page: pdfium.PdfPage, rotation: int) -> list[Word]:
    crop = tuple(float(v) for v in page.get_cropbox())
    tp = page.get_textpage()
    out: list[Word] = []
    try:
        n = tp.count_chars()
        text = tp.get_text_range(0, n) if n else ""
        cur_chars: list[str] = []
        cur_boxes: list[Box] = []

        def flush() -> None:
            if cur_chars:
                t = nfc("".join(cur_chars)).strip()
                if t:
                    out.append(
                        Word(
                            t,
                            [
                                min(b[0] for b in cur_boxes),
                                min(b[1] for b in cur_boxes),
                                max(b[2] for b in cur_boxes),
                                max(b[3] for b in cur_boxes),
                            ],
                        )
                    )
            cur_chars.clear()
            cur_boxes.clear()

        for i in range(min(n, len(text))):
            ch = text[i]
            if ch in BREAKS or ord(ch) < 32:
                flush()
                continue
            b = _to_display(tp.get_charbox(i), crop, rotation)  # type: ignore[arg-type]
            if b[2] - b[0] <= 0 and b[3] - b[1] <= 0:
                continue
            if cur_boxes:
                prev = cur_boxes[-1]
                height = max(prev[3] - prev[1], b[3] - b[1], 1.0)
                gap = b[0] - prev[2]
                vshift = abs((b[1] + b[3]) / 2 - (prev[1] + prev[3]) / 2)
                if gap > 0.6 * height or gap < -2.5 * height or vshift > 0.6 * height:
                    flush()
            cur_chars.append(ch)
            cur_boxes.append(b)
        flush()
    finally:
        tp.close()
    return out
