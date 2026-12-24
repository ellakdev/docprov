# SPDX-License-Identifier: EUPL-1.2
"""Draw the word boxes of one page of a working document onto the page image, as a PNG under reports/.

Usage: debug_words.py <workdoc.json> <page> [--artifacts DIR] [--out reports/debug]

The page image comes from `<artifacts>/input` (default: the `artifacts` folder next to the working
document). Embedded-text words are drawn in blue, OCR words in red, tables in green.
"""

import argparse
import json
import sys
from pathlib import Path

from PIL import ImageDraw

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
from ai4evidence.document import open_input  # noqa: E402

SCALE = 2.0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("workdoc", type=Path)
    parser.add_argument("page", type=int)
    parser.add_argument("--artifacts", type=Path)
    parser.add_argument("--out", type=Path, default=REPO / "reports" / "debug")
    args = parser.parse_args(argv)
    wd = json.loads(args.workdoc.read_text(encoding="utf-8"))
    artifacts = args.artifacts or args.workdoc.parent / "artifacts"
    opened = open_input((artifacts / "input").read_bytes())
    img = opened.pdf[args.page - 1].render(scale=SCALE).to_pil().convert("RGB")
    page = next(p for p in wd["layers"]["text"]["pages"] if p["page"] == args.page)
    sx = img.width / page["width"]
    sy = img.height / page["height"]
    draw = ImageDraw.Draw(img)
    colour = (30, 60, 220) if page["text_source"] == "embedded" else (220, 30, 30)
    for w in page["words"]:
        x0, y0, x1, y1 = w["bbox"]
        draw.rectangle([x0 * sx, y0 * sy, x1 * sx, y1 * sy], outline=colour, width=1)
    for t in (wd["layers"].get("layout") or {}).get("tables", []):
        if t["page"] != args.page:
            continue
        for c in t["cells"]:
            x0, y0, x1, y1 = c["bbox"]
            draw.rectangle([x0 * sx, y0 * sy, x1 * sx, y1 * sy], outline=(20, 160, 60), width=1)
    args.out.mkdir(parents=True, exist_ok=True)
    target = args.out / f"{wd['document_id']}-p{args.page}-words.png"
    img.save(target)
    print(target)
    return 0


if __name__ == "__main__":
    sys.exit(main())
