# SPDX-License-Identifier: EUPL-1.2
"""Generate the four reference-case inputs (synthetic, no personal data).

Usage: python fixtures/reference/generate.py [--out fixtures/reference]

One scanned one-page tax clearance certificate for «ΣΥΝΘΕΤΙΚΗ ΕΤΑΙΡΕΙΑ ΔΟΚΙΜΩΝ Α.Ε.» (AFM 998877666),
issued ten days before the reference date 2026-12-17 and valid for two months:
  case-a.pdf  the certificate
  case-b.pdf  the same certificate with the expiry date blurred (read, but only at a low confidence)
  case-c.pdf  a copy of case A (run with the fields-stage test double that drops positions)
  case-d.pdf  case A truncated to its first 600 bytes (corrupt)
The expected outcomes are in expected/<case>.json.
"""

import argparse
import datetime as dt
import hashlib
import random
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "generator"))

import cv2  # noqa: E402
from ai4e_fixtures import identities as ids  # noqa: E402
from ai4e_fixtures import scan  # noqa: E402
from ai4e_fixtures.build import render  # noqa: E402

SEED = "ai4evidence-reference-cases-v1"
TRUNCATE_AT = 600
# Smudge for case B: blur and fade the expiry date so OCR still reads it, but loses a separator or
# confidence (sigma 1.8-2.0 at 150 DPI gives "0702/2027" with Tesseract 5 and tessdata_best).
BLUR_SIGMA = 1.9
FADE = 0.45


def rng(key: str) -> random.Random:
    return random.Random(int(hashlib.sha256(f"{SEED}:{key}".encode()).hexdigest()[:12], 16))


def light_smudge(img, box_px, r):  # same signature as scan.smudge
    x0, y0, x1, y1 = [int(v) for v in box_px]
    x0, y0 = max(0, x0 - 3), max(0, y0 - 3)
    roi = cv2.GaussianBlur(img[y0 : y1 + 3, x0 : x1 + 3], (0, 0), BLUR_SIGMA)
    roi = cv2.addWeighted(roi, 1 - FADE, roi * 0 + 200, FADE, 0)
    out = img.copy()
    out[y0 : y1 + 3, x0 : x1 + 3] = roi
    return out


def _no_dates(convert):  # img2pdf writes the current time into the PDF unless told not to
    def wrapped(*args, **kwargs):
        kwargs.setdefault("nodate", True)
        kwargs.setdefault("engine", scan.img2pdf.Engine.internal)  # no random /ID
        return convert(*args, **kwargs)

    return wrapped


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(HERE))
    out = Path(ap.parse_args().out)
    out.mkdir(parents=True, exist_ok=True)
    scan.img2pdf.convert = _no_dates(scan.img2pdf.convert)
    co = {**ids.REFERENCE_COMPANY}
    issue = ids.REFERENCE_DATE - dt.timedelta(days=10)
    opts = {"issue_date": issue, "arranged": False}
    with tempfile.TemporaryDirectory() as tmp:
        digital = Path(tmp) / "digital.pdf"
        doc, _ = render("tax_clearance_certificate", str(digital), co, "el", rng("render"), opts)
        scan.scan_pdf(str(digital), str(out / "case-a.pdf"), doc.fields, rng("scan"), strength="light")
        original = scan.smudge
        scan.smudge = light_smudge
        try:
            scan.scan_pdf(
                str(digital),
                str(out / "case-b.pdf"),
                doc.fields,
                rng("scan"),
                strength="light",
                smudge_fields=("valid_until",),
            )
        finally:
            scan.smudge = original
    shutil.copyfile(out / "case-a.pdf", out / "case-c.pdf")
    (out / "case-d.pdf").write_bytes((out / "case-a.pdf").read_bytes()[:TRUNCATE_AT])
    for name in ("a", "b", "c", "d"):
        p = out / f"case-{name}.pdf"
        print(f"{p.name} sha256:{hashlib.sha256(p.read_bytes()).hexdigest()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
