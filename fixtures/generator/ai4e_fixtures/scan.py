# SPDX-License-Identifier: EUPL-1.2
"""Turn a digital PDF into a "scanned" one: raster, skew, noise, blur, JPEG. Boxes move with the page."""
import os
import subprocess
import tempfile

import cv2
import img2pdf
import numpy as np


def rasterize(pdf, dpi):
    with tempfile.TemporaryDirectory() as td:
        subprocess.run(["pdftoppm", "-r", str(dpi), "-gray", "-png", pdf, os.path.join(td, "p")], check=True)
        files = sorted(f for f in os.listdir(td) if f.endswith(".png"))
        return [cv2.imread(os.path.join(td, f), cv2.IMREAD_GRAYSCALE) for f in files]


def _transform_box(box, M, s, inv_s):
    x0, y0, x1, y1 = [v * s for v in box]
    pts = np.array([[x0, y0, 1], [x1, y0, 1], [x0, y1, 1], [x1, y1, 1]]).T
    out = M @ pts
    return [round(float(out[0].min()) * inv_s, 2), round(float(out[1].min()) * inv_s, 2),
            round(float(out[0].max()) * inv_s, 2), round(float(out[1].max()) * inv_s, 2)]


def degrade(img, rng, strength):
    """strength: 'light' | 'medium' | 'heavy'. Returns image and 2x3 affine used (pixels)."""
    h, w = img.shape
    ang = {"light": 0.6, "medium": 1.5, "heavy": 3.0}[strength] * rng.uniform(-1, 1)
    dx = rng.uniform(-8, 8) * (2 if strength == "heavy" else 1)
    dy = rng.uniform(-8, 8) * (2 if strength == "heavy" else 1)
    M = cv2.getRotationMatrix2D((w / 2, h / 2), ang, 1.0)
    M[0, 2] += dx
    M[1, 2] += dy
    out = cv2.warpAffine(img, M, (w, h), flags=cv2.INTER_LINEAR, borderValue=255)
    # paper tone and contrast
    lo = rng.randint(0, 40 if strength == "heavy" else 20)
    hi = rng.randint(225, 250)
    lut = np.clip(np.linspace(lo, hi, 256), 0, 255).astype(np.uint8)
    out = cv2.LUT(out, lut)
    # noise
    sigma = {"light": 4, "medium": 9, "heavy": 16}[strength]
    cv2.setRNGSeed(rng.randint(0, 2**31 - 1))
    signed = cv2.randn(np.zeros((h, w), np.int16), 0, sigma)
    out = np.clip(out.astype(np.int16) + signed, 0, 255).astype(np.uint8)
    # blur
    k = {"light": 1, "medium": 3, "heavy": 3}[strength]
    if k > 1:
        out = cv2.GaussianBlur(out, (k, k), 0)
    # speckles
    n = {"light": 30, "medium": 150, "heavy": 500}[strength]
    for _ in range(n):
        cv2.circle(out, (rng.randint(0, w - 1), rng.randint(0, h - 1)), rng.randint(0, 1), rng.randint(0, 120), -1)
    return out, M


def smudge(img, box_px, rng):
    x0, y0, x1, y1 = [int(v) for v in box_px]
    cx = rng.randint(x0, max(x0, x1))
    cy = (y0 + y1) // 2
    ax = max(8, int((x1 - x0) * rng.uniform(0.25, 0.45)))
    ay = max(6, int((y1 - y0) * 0.9))
    overlay = img.copy()
    cv2.ellipse(overlay, (cx, cy), (ax, ay), rng.uniform(-20, 20), 0, 360, rng.randint(70, 130), -1)
    return cv2.addWeighted(overlay, 0.75, img, 0.25, 0)


def scan_pdf(src_pdf, dst, fields, rng, dpi=150, strength="medium", quality=None, smudge_fields=(), as_image=None):
    """Write a scanned version. Returns new fields (boxes moved) and per-page sizes in points.
    as_image: None (PDF) | 'jpg' | 'png' -> writes only page 1 as an image file."""
    pages = rasterize(src_pdf, dpi)
    s, inv = dpi / 72.0, 72.0 / dpi
    quality = quality or rng.randint(55, 85)
    new_fields = [dict(f) for f in fields]
    jpgs = []
    for i, img in enumerate(pages, start=1):
        out, M = degrade(img, rng, strength)
        for f in new_fields:
            if f["page"] == i and f.get("bbox"):
                f["bbox"] = _transform_box(f["bbox"], M, s, inv)
                if f["name"] in smudge_fields:
                    out = smudge(out, [v * s for v in f["bbox"]], rng)
                    f["legibility"] = "degraded"
        ok, buf = cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, quality])
        jpgs.append(buf.tobytes())
        if as_image:
            break
    h_pt, w_pt = pages[0].shape[0] * inv, pages[0].shape[1] * inv
    if as_image == "jpg":
        open(dst, "wb").write(jpgs[0])
    elif as_image == "png":
        img = cv2.imdecode(np.frombuffer(jpgs[0], np.uint8), cv2.IMREAD_GRAYSCALE)
        cv2.imwrite(dst, img)
    else:
        layout = img2pdf.get_layout_fun((img2pdf.mm_to_pt(210), img2pdf.mm_to_pt(297)))
        open(dst, "wb").write(img2pdf.convert(jpgs, layout_fun=layout))
    n = 1 if as_image else len(pages)
    if as_image:
        new_fields = [f for f in new_fields if f["page"] == 1]
    return new_fields, [{"width": round(w_pt, 2), "height": round(h_pt, 2)}] * n
