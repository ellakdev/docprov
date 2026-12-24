# SPDX-License-Identifier: EUPL-1.2
"""OCR of a rendered page with Tesseract 5 (pinned tessdata_best), boxes converted to PDF points."""

import os
from pathlib import Path

import pypdfium2 as pdfium
import pytesseract

from ai4evidence.text.geometry import Word, nfc

# Latin capitals that look like Greek capitals, and back (OCR confuses them in mixed Greek/Latin text).
LATIN_TO_GREEK = dict(zip("ABEZHIKMNOPTYXo", "ΑΒΕΖΗΙΚΜΝΟΡΤΥΧο", strict=True))
LATIN_TO_GREEK["o"] = "ο"
GREEK_TO_LATIN = {g: lat for lat, g in LATIN_TO_GREEK.items()}


def _is_greek(ch: str) -> bool:
    return "\u0370" <= ch <= "\u03ff" or "\u1f00" <= ch <= "\u1fff"


def clean_word(text: str) -> str:
    """Fix common OCR confusions: the micro sign for Greek mu, and homoglyphs in mixed-script words."""
    text = text.replace("\u00b5", "\u03bc")
    greek = [c for c in text if _is_greek(c)]
    latin = [c for c in text if c.isascii() and c.isalpha()]
    if greek and latin:
        if all(c in LATIN_TO_GREEK for c in latin) and len(greek) >= len(latin):
            text = "".join(LATIN_TO_GREEK.get(c, c) for c in text)
        elif all(c in GREEK_TO_LATIN for c in greek) and len(latin) > len(greek):
            text = "".join(GREEK_TO_LATIN.get(c, c) for c in text)
    return text


def tesseract_version() -> str:
    try:
        return str(pytesseract.get_tesseract_version()).split()[0]
    except Exception:  # noqa: BLE001
        return "unknown"


def render(page: pdfium.PdfPage, dpi: int):  # -> PIL.Image
    return page.render(scale=dpi / 72.0, grayscale=True).to_pil()


def remove_rules(image):  # PIL.Image -> PIL.Image
    """Paint long horizontal and vertical ruling lines white. Text inside boxed rows (table-style forms)
    is otherwise often dropped by Tesseract's page segmentation."""
    import cv2
    import numpy as np
    from PIL import Image

    g = np.asarray(image.convert("L"))
    bw = cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 25, 15)
    h = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (max(40, g.shape[1] // 15), 1)))
    v = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, max(40, g.shape[0] // 30))))
    mask = cv2.dilate(cv2.bitwise_or(h, v), np.ones((3, 3), np.uint8))
    out = g.copy()
    out[mask > 0] = 255
    return Image.fromarray(out)


def ocr_page(
    page: pdfium.PdfPage, *, dpi: int, langs: str, psm: int, oem: int, tessdata: Path | None, rules: bool = True
) -> list[Word]:
    image = render(page, dpi)
    if rules:
        image = remove_rules(image)
    config = f"--oem {oem} --psm {psm}"
    if tessdata is not None:
        config += f" --tessdata-dir {tessdata}"
    os.environ["OMP_THREAD_LIMIT"] = "1"  # deterministic, one core per document
    data = pytesseract.image_to_data(image, lang=langs, config=config, output_type=pytesseract.Output.DICT)
    scale = 72.0 / dpi
    out: list[Word] = []
    for i, raw in enumerate(data["text"]):
        text = clean_word(nfc((raw or "").strip()))
        if not text:
            continue
        conf = float(data["conf"][i])
        x, y, w, h = (float(data[k][i]) for k in ("left", "top", "width", "height"))
        if w <= 0 or h <= 0:
            continue
        key = (int(data["block_num"][i]), int(data["par_num"][i]), int(data["line_num"][i]))
        out.append(
            Word(
                text,
                [x * scale, y * scale, (x + w) * scale, (y + h) * scale],
                confidence=round(max(0.0, min(1.0, conf / 100.0)), 4) if conf >= 0 else None,
                line_key=key,
            )
        )
    return out
