# SPDX-License-Identifier: EUPL-1.2
"""Draw a label file's field boxes on page 1 of its document and save a PNG under reports/.

Usage: debug_boxes.py <labels.json> [--page N] [--out reports/debug]
"""

import argparse
import json
import sys
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image, ImageDraw

REPO = Path(__file__).resolve().parents[1]
SCALE = 2.0


def page_image(doc: Path, page: int) -> Image.Image:
    if doc.suffix.lower() in (".jpg", ".jpeg", ".png", ".tif", ".tiff"):
        return Image.open(doc).convert("RGB")
    pdf = pdfium.PdfDocument(str(doc))
    return pdf[page - 1].render(scale=SCALE).to_pil().convert("RGB")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("labels", type=Path)
    parser.add_argument("--page", type=int, default=1)
    parser.add_argument("--out", type=Path, default=REPO / "reports" / "debug")
    args = parser.parse_args(argv)
    lab = json.loads(args.labels.read_text(encoding="utf-8"))
    stem = args.labels.name[: -len(".labels.json")]
    doc = next(p for p in args.labels.parent.iterdir() if p.stem == stem and not p.name.endswith(".json"))
    img = page_image(doc, args.page)
    pw = lab["pages"][args.page - 1]["width"]
    scale = img.width / pw
    draw = ImageDraw.Draw(img)
    for f in lab.get("fields", []):
        if f.get("page") != args.page or not f.get("bbox"):
            continue
        x0, y0, x1, y1 = (v * scale for v in f["bbox"])
        draw.rectangle([x0, y0, x1, y1], outline=(220, 30, 30), width=2)
        draw.text((x0, max(0, y0 - 11)), f["name"], fill=(220, 30, 30))
    args.out.mkdir(parents=True, exist_ok=True)
    target = args.out / f"{stem}-p{args.page}.png"
    img.save(target)
    print(target)
    return 0


if __name__ == "__main__":
    sys.exit(main())
