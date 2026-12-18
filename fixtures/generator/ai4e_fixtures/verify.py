# SPDX-License-Identifier: EUPL-1.2
"""Check the generated set: boxes hit the printed text, identifiers are right, counts add up.

    python -m ai4e_fixtures.verify --out ../out
Exit code 0 when every check passes.
"""
import argparse
import collections
import json
import os
import re
import subprocess
import sys
import xml.etree.ElementTree as ET

from stdnum import iban as std_iban
from stdnum.gr import amka as gr_amka
from stdnum.gr import vat as gr_vat

from .scan import rasterize


def norm(s):
    return re.sub(r"\s+", "", s or "")


def words(pdf):
    xml = subprocess.run(["pdftotext", "-bbox", pdf, "-"], capture_output=True, text=True).stdout
    xml = re.sub(r"<!DOCTYPE[^>]*>", "", xml)
    root = ET.fromstring(xml)
    pages = []
    for p in root.iter("{http://www.w3.org/1999/xhtml}page"):
        pages.append([(float(w.get("xMin")), float(w.get("yMin")), float(w.get("xMax")), float(w.get("yMax")), w.text or "")
                      for w in p.iter("{http://www.w3.org/1999/xhtml}word")])
    return pages


def text_in(page_words, box, pad=1.5):
    x0, y0, x1, y1 = box
    hits = [w for w in page_words if x0 - pad <= (w[0] + w[2]) / 2 <= x1 + pad and y0 - pad <= (w[1] + w[3]) / 2 <= y1 + pad]
    hits.sort(key=lambda w: (round(w[1]), w[0]))
    return "".join(w[4] for w in hits)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    man = json.load(open(os.path.join(a.out, "manifest.json"), encoding="utf-8"))
    problems = []
    stats = collections.Counter()
    pair_split = {}
    for row in man["documents"]:
        lab_path = os.path.join(a.out, os.path.splitext(row["file"])[0] + ".labels.json")
        lab = json.load(open(lab_path, encoding="utf-8"))
        f = os.path.join(a.out, lab["file"])
        stats[(lab.get("doc_type"), lab.get("language"), lab.get("variant"))] += 1
        if "core/" in lab["file"]:
            base = re.sub(r"_(digital|scanned)$", "", lab["id"])
            if pair_split.setdefault(base, lab["split"]) != lab["split"]:
                problems.append(f"{lab['id']}: digital/scanned pair in different splits")
        exp = lab.get("expected", {})
        if not lab.get("source_ids"):
            problems.append(f"{lab['id']}: no source_ids")
        for fld in lab.get("fields", []):
            if fld["name"] in ("afm",) and exp.get("afm_valid") is not None:
                if gr_vat.is_valid(fld["value"]) != exp["afm_valid"]:
                    problems.append(f"{lab['id']}: afm_valid label wrong")
            if fld["name"].endswith(".afm") and not gr_vat.is_valid(fld["value"]):
                problems.append(f"{lab['id']}: person AFM {fld['name']} invalid")
            if fld["name"].endswith("amka") and not gr_amka.is_valid(fld["normalized"]):
                problems.append(f"{lab['id']}: AMKA {fld['name']} invalid")
            if fld["name"].endswith("iban") and std_iban.is_valid(fld["normalized"]) == bool(fld.get("deliberately_invalid")):
                problems.append(f"{lab['id']}: IBAN {fld['name']} check digit does not match its label")
            pw, ph = lab["pages"][fld["page"] - 1]["width"], lab["pages"][fld["page"] - 1]["height"]
            x0, y0, x1, y1 = fld["bbox"]
            if not (-2 <= x0 < x1 <= pw + 2 and -2 <= y0 < y1 <= ph + 2):
                problems.append(f"{lab['id']}: {fld['name']} box outside page")
        if lab.get("variant") == "digital" and lab.get("fields") and "encrypted" not in lab.get("edge_cases", []) \
                and "corrupt" not in lab.get("edge_cases", []):
            pw_ = words(f)
            for fld in lab["fields"]:
                got = text_in(pw_[fld["page"] - 1], fld["bbox"])
                stats["boxes_checked_text"] += 1
                if norm(got) != norm(fld["value"]):
                    problems.append(f"{lab['id']}: {fld['name']} box text {got!r} != {fld['value']!r}")
        elif lab.get("variant") == "scanned" and lab.get("fields"):
            imgs = rasterize(f, 72)
            for fld in lab["fields"]:
                img = imgs[fld["page"] - 1]
                x0, y0, x1, y1 = [int(round(v)) for v in fld["bbox"]]
                crop = img[max(0, y0):y1 + 1, max(0, x0):x1 + 1]
                stats["boxes_checked_ink"] += 1
                if crop.size == 0 or (crop < 140).mean() < 0.02:
                    problems.append(f"{lab['id']}: {fld['name']} no ink inside box")
    print("documents per (type, language, variant):")
    for k, v in sorted(((k, v) for k, v in stats.items() if isinstance(k, tuple)), key=lambda kv: tuple(map(str, kv[0]))):
        print(f"  {str(k[0]):40} {str(k[1]):4} {str(k[2]):10} {v}")
    print(f"boxes checked against PDF text: {stats['boxes_checked_text']}")
    print(f"boxes checked for ink (scanned): {stats['boxes_checked_ink']}")
    splits = collections.Counter(r["split"] for r in man["documents"])
    print(f"splits: {dict(splits)}")
    if problems:
        print(f"\n{len(problems)} problem(s):")
        for p in problems[:60]:
            print("  " + p)
        sys.exit(1)
    print("\nOK: all checks passed")


if __name__ == "__main__":
    main()
