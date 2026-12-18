# SPDX-License-Identifier: EUPL-1.2
"""Opening the received file: format detection from bytes, image wrapping, PDF opening.

Shared by the intake and text stages: both derive the same PDF from `<artifacts>/input`, so the wrapped
PDF of an image input never needs to be stored.
"""

import io
from dataclasses import dataclass

import pypdfium2 as pdfium

MAGIC = [
    (b"%PDF-", "application/pdf"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"II*\x00", "image/tiff"),
    (b"MM\x00*", "image/tiff"),
]
# Recognisable formats we do not accept (reported as FILE-UNSUPPORTED-TYPE rather than FILE-CORRUPT).
OTHER_FORMATS = [
    b"PK\x03\x04",
    b"GIF87a",
    b"GIF89a",
    b"\xd0\xcf\x11\xe0",
    b"{\\rtf",
    b"BM",
    b"RIFF",
    b"<?xml",
    b"<html",
]
A4_WIDTH_IN = 8.27


class IntakeError(Exception):
    def __init__(self, reason_code: str):
        super().__init__(reason_code)
        self.reason_code = reason_code


def sniff(data: bytes) -> str | None:
    """Media type from the first bytes; PDFs may have up to 1 KiB of leading junk."""
    for magic, media in MAGIC:
        if data.startswith(magic):
            return media
    if b"%PDF-" in data[:1024]:
        return "application/pdf"
    return None


def looks_like_other_format(data: bytes) -> bool:
    head = data[:16].lstrip()
    return any(head.startswith(m) for m in OTHER_FORMATS)


def wrap_image(data: bytes) -> bytes:
    """Wrap a JPEG/PNG/TIFF into a PDF, one page per frame, keeping the image bytes where possible.

    Images without a resolution are assumed to be A4-wide scans (width / 8.27 in), so page sizes in points
    stay realistic.
    """
    import img2pdf
    from PIL import Image

    try:
        with Image.open(io.BytesIO(data)) as im:
            im.verify()
        with Image.open(io.BytesIO(data)) as im:
            dpi = im.info.get("dpi")
            width = im.width
    except Exception as exc:
        raise IntakeError("FILE-CORRUPT") from exc
    if not dpi or not dpi[0] or dpi[0] < 30 or abs(float(dpi[0]) - 72.0) < 1e-6 or abs(float(dpi[0]) - 96.0) < 1e-6:
        assumed = max(72.0, width / A4_WIDTH_IN)
        layout = img2pdf.get_fixed_dpi_layout_fun((assumed, assumed))
    else:
        layout = None
    try:
        out: bytes = (
            img2pdf.convert([data], layout_fun=layout, rotation=img2pdf.Rotation.ifvalid)
            if layout
            else img2pdf.convert([data], rotation=img2pdf.Rotation.ifvalid)
        )
    except Exception:
        # Formats img2pdf cannot embed directly (e.g. some TIFF modes): re-encode losslessly as PNG frames.
        frames = []
        with Image.open(io.BytesIO(data)) as im:
            for i in range(getattr(im, "n_frames", 1)):
                im.seek(i)
                buf = io.BytesIO()
                im.convert("L" if im.mode in ("1", "L", "I;16") else "RGB").save(buf, format="PNG")
                frames.append(buf.getvalue())
        out = img2pdf.convert(frames, layout_fun=layout) if layout else img2pdf.convert(frames)
    return out


@dataclass
class OpenedDocument:
    input_media_type: str
    pdf_bytes: bytes
    pdf: pdfium.PdfDocument
    encrypted: bool


def open_input(data: bytes) -> OpenedDocument:
    """Detect, wrap if needed, and open with pypdfium2. Raises IntakeError with a reason code."""
    if not data:
        raise IntakeError("FILE-CORRUPT")
    media = sniff(data)
    if media is None:
        raise IntakeError("FILE-UNSUPPORTED-TYPE" if looks_like_other_format(data) else "FILE-CORRUPT")
    pdf_bytes = data if media == "application/pdf" else wrap_image(data)
    try:
        pdf = pdfium.PdfDocument(pdf_bytes)
    except pdfium.PdfiumError as exc:
        msg = str(exc).lower()
        if "password" in msg:
            raise IntakeError("FILE-ENCRYPTED") from exc
        raise IntakeError("FILE-CORRUPT") from exc
    if len(pdf) < 1:
        raise IntakeError("FILE-CORRUPT")
    encrypted = media == "application/pdf" and b"/Encrypt" in pdf_bytes
    return OpenedDocument(media, pdf_bytes, pdf, encrypted)


def page_geometry(page: pdfium.PdfPage) -> tuple[float, float, int]:
    """Displayed width and height in points, and the page rotation in degrees."""
    w, h = page.get_size()
    rot = page.get_rotation() % 360
    if rot in (90, 270):
        w, h = h, w
    return float(w), float(h), rot
