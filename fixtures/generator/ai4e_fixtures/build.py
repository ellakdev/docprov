# SPDX-License-Identifier: EUPL-1.2
"""Build the whole synthetic test set.

    python -m ai4e_fixtures.build --out ../out [--jobs 2] [--quick]

Deterministic: same code + same seed => same labels. PDFs are byte-stable for digital files
(reportlab invariant mode); scanned files depend on OpenCV/JPEG versions.
"""
import argparse
import datetime as dt
import hashlib
import json
import multiprocessing as mp
import os
import random
import shutil

import cv2
import img2pdf
from pypdf import PdfReader, PdfWriter
from stdnum.gr import vat as gr_vat

from . import identities as ids
from . import realism as real_layouts
from .render import Doc
from .scan import rasterize, scan_pdf
from .templates import TYPES, validity_status

SEED = 20261217
SCHEMA = "ai4e-fixture-labels/0.1"
SHORT = {"tax_clearance_certificate": "tax", "social_security_clearance_certificate": "ssc",
         "gemi_general_certificate": "gemi", "representation_certificate": "rep", "solemn_declaration": "decl"}
COUNTS = {"el": 25, "en": 10}


def rng_for(key):
    return random.Random(int(hashlib.sha256(f"{SEED}:{key}".encode()).hexdigest()[:12], 16))


def split_for(key):
    return "test" if int(hashlib.sha256(f"split:{key}".encode()).hexdigest(), 16) % 10 < 3 else "dev"


def issue_date(rng, recent_bias=0.65):
    ref = ids.REFERENCE_DATE
    if rng.random() < recent_bias:
        return ref - dt.timedelta(days=rng.randint(1, 40))
    return ids.rand_date(rng, dt.date(2025, 9, 1), ref - dt.timedelta(days=41))


def render(doc_type, path, co, lang, rng, opts):
    d = Doc(path, rng)
    info = TYPES[doc_type](d, co, lang, rng, opts)
    d.save()
    return d, info


def expected(doc_type, co, info, fields, opts):
    afm_field = next((f for f in fields if f["name"] == "afm"), None)
    afm_value = afm_field["value"] if afm_field else co["afm"]
    exp = {
        "subject": {"afm": co["afm"], "legal_name": co["legal_name"]},
        "afm_valid": gr_vat.is_valid(afm_value) if afm_value else None,
        "validity": {
            "status": validity_status(doc_type, info),
            "issue_date": info["issue_date"].isoformat(),
            "valid_until": info["valid_until"].isoformat() if info.get("valid_until") else None,
            "rule": info["validity_rule"],
        },
        "missing_fields": sorted(opts.get("missing", [])),
    }
    if "arranged_debts" in info:
        exp["arranged_debts"] = info["arranged_debts"]
    return exp


GENERATOR_SOURCE = "gen-ai4e-fixtures"
TYPE_SOURCES = {
    "tax_clearance_certificate": ["pub-aade-a1162-2023"],
    "social_security_clearance_certificate": ["pub-efka-15435-913-2020"],
    "gemi_general_certificate": ["pub-gemi-blank-templates"],
    "representation_certificate": ["pub-gemi-blank-templates"],
    "solemn_declaration": ["pub-law-1599-1986-art8"],
}


def source_ids_for(data):
    ids_ = [GENERATOR_SOURCE, "pub-identifier-specs", "font-dejavu"]
    types = [data.get("doc_type")] + [s.get("doc_type") for s in data.get("segments", [])]
    for t in types:
        for sid in TYPE_SOURCES.get(t, []):
            if sid not in ids_:
                ids_.append(sid)
    return ids_


def write_labels(path, data):
    if "source_ids" not in data:
        data["source_ids"] = source_ids_for(data)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1, default=str)


def base_label(id_, file_, doc_type, lang, variant, split, seed_key, pages, fields, exp, edge=()):
    return {"schema": SCHEMA, "id": id_, "file": file_, "synthetic": True, "doc_type": doc_type, "language": lang,
            "variant": variant, "split": split, "seed_key": seed_key, "reference_date": ids.REFERENCE_DATE.isoformat(),
            "box_convention": "PDF points, origin top-left, [x0, y0, x1, y1]",
            "pages": pages, "fields": fields, "expected": exp, "edge_cases": list(edge)}


# ---------------------------------------------------------------------------
def core_task(args):
    out, doc_type, lang, i = args
    key = f"core:{doc_type}:{lang}:{i}"
    rng = rng_for(key)
    co = ids.company(rng)
    opts = {"issue_date": issue_date(rng)}
    split = split_for(key)
    stem = f"{SHORT[doc_type]}_{lang}_{i:03d}"
    folder = os.path.join(out, "core", doc_type)
    os.makedirs(folder, exist_ok=True)
    dig = os.path.join(folder, f"{stem}_digital.pdf")
    d, info = render(doc_type, dig, co, lang, rng, opts)
    exp = expected(doc_type, co, info, d.fields, opts)
    write_labels(dig.replace(".pdf", ".labels.json"),
                 base_label(f"{stem}_digital", os.path.relpath(dig, out), doc_type, lang, "digital", split, key, d.pages, d.fields, exp))
    scn = os.path.join(folder, f"{stem}_scanned.pdf")
    strength = rng.choice(["light", "medium", "medium", "heavy"])
    dpi = rng.choice([150, 150, 200])
    fields, pages = scan_pdf(dig, scn, d.fields, rng, dpi=dpi, strength=strength)
    lab = base_label(f"{stem}_scanned", os.path.relpath(scn, out), doc_type, lang, "scanned", split, key, pages, fields, exp)
    lab["scan"] = {"dpi": dpi, "strength": strength}
    write_labels(scn.replace(".pdf", ".labels.json"), lab)
    return 2


# ---------------------------------------------------------------------------
def rotate_scan(src_pdf, dst, fields, rng, k):
    """Physically rotate page 1 by k*90° clockwise; move boxes."""
    img = rasterize(src_pdf, 150)[0]
    h, w = img.shape
    s, inv = 150 / 72, 72 / 150
    code = {1: cv2.ROTATE_90_CLOCKWISE, 2: cv2.ROTATE_180}[k]
    out = cv2.rotate(img, code)
    nf = []
    for f in fields:
        if f["page"] != 1:
            continue
        x0, y0, x1, y1 = [v * s for v in f["bbox"]]
        if k == 1:
            b = [h - y1, x0, h - y0, x1]
        else:
            b = [w - x1, h - y1, w - x0, h - y0]
        nf.append({**f, "bbox": [round(v * inv, 2) for v in b]})
    ok, buf = cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, 75])
    oh, ow = out.shape
    layout = img2pdf.get_layout_fun((ow * inv, oh * inv))
    open(dst, "wb").write(img2pdf.convert([buf.tobytes()], layout_fun=layout))
    return nf, [{"width": round(ow * inv, 2), "height": round(oh * inv, 2)}]


def edge_cases(out):
    E = os.path.join(out, "edge")
    n = 0
    types = list(TYPES)

    def mk(case, doc_type, lang="el", co_kw=None, opts_kw=None, idx=0):
        key = f"edge:{case}:{doc_type}:{idx}"
        rng = rng_for(key)
        co = ids.company(rng, **(co_kw or {}))
        opts = {"issue_date": issue_date(rng), **(opts_kw or {})}
        folder = os.path.join(E, case)
        os.makedirs(folder, exist_ok=True)
        stem = f"{case}_{SHORT[doc_type]}_{idx}"
        path = os.path.join(folder, stem + ".pdf")
        d, info = render(doc_type, path, co, lang, rng, opts)
        exp = expected(doc_type, co, info, d.fields, opts)
        return key, rng, co, path, d, info, exp, stem, folder

    def save(path, key, doc_type, variant, pages, fields, exp, case, extra=None, lang="el"):
        lab = base_label(os.path.splitext(os.path.basename(path))[0], os.path.relpath(path, out), doc_type, lang,
                         variant, "test", key, pages, fields, exp, [case])
        if extra:
            lab.update(extra)
        write_labels(os.path.splitext(path)[0] + ".labels.json", lab)

    # 1 wrong AFM check digit
    for i, t in enumerate(types[:4]):
        key, rng, co, path, d, info, exp, *_ = mk("wrong_check_digit", t, co_kw={"valid_afm": False}, idx=i)
        save(path, key, t, "digital", d.pages, d.fields, exp, "wrong_check_digit"); n += 1
    # 2 expired / stale
    old = [("tax_clearance_certificate", dt.date(2026, 6, 3)), ("tax_clearance_certificate", dt.date(2025, 11, 20)),
           ("social_security_clearance_certificate", dt.date(2026, 3, 1)),
           ("social_security_clearance_certificate", dt.date(2026, 6, 10)), ("gemi_general_certificate", dt.date(2026, 9, 3))]
    for i, (t, d0) in enumerate(old):
        key, rng, co, path, d, info, exp, *_ = mk("expired", t, opts_kw={"issue_date": d0, "arranged": False}, idx=i)
        save(path, key, t, "digital", d.pages, d.fields, exp, "expired"); n += 1
    # 3 missing field
    miss = {"tax_clearance_certificate": "valid_until", "social_security_clearance_certificate": "afm",
            "gemi_general_certificate": "gemi_number", "representation_certificate": "legal_name",
            "solemn_declaration": "declarant.id_card"}
    for i, (t, m) in enumerate(miss.items()):
        key, rng, co, path, d, info, exp, *_ = mk("missing_field", t, opts_kw={"missing": [m]}, idx=i)
        save(path, key, t, "digital", d.pages, d.fields, exp, "missing_field"); n += 1
    # 4 smudged date (scanned)
    sm = {"tax_clearance_certificate": "valid_until", "social_security_clearance_certificate": "valid_until",
          "gemi_general_certificate": "issue_date", "representation_certificate": "issue_date", "solemn_declaration": "declaration_date"}
    for i, (t, f) in enumerate(sm.items()):
        key, rng, co, path, d, info, exp, stem, folder = mk("smudged_date", t, idx=i)
        dst = os.path.join(folder, stem + "_scanned.pdf")
        fields, pages = scan_pdf(path, dst, d.fields, rng, strength="medium", smudge_fields=(f,))
        os.remove(path)
        save(dst, key, t, "scanned", pages, fields, exp, "smudged_date", {"smudged_field": f}); n += 1
    # 5 mixed pages: two documents in one PDF
    pairs = [("tax_clearance_certificate", "social_security_clearance_certificate"),
             ("gemi_general_certificate", "representation_certificate"),
             ("representation_certificate", "solemn_declaration")]
    for i, (a, b) in enumerate(pairs):
        ka, rng, co, pa, da, ia, ea, *_ = mk("mixed_pages", a, idx=10 + i)
        kb, _, _, pb, db, ib, eb, *_ = mk("mixed_pages", b, idx=20 + i)
        w = PdfWriter()
        for p in (pa, pb):
            for pg in PdfReader(p).pages:
                w.add_page(pg)
        dst = os.path.join(E, "mixed_pages", f"mixed_pages_{i}.pdf")
        with open(dst, "wb") as fh:
            w.write(fh)
        off = len(da.pages)
        fields = [{**f, "segment": 0} for f in da.fields] + [{**f, "page": f["page"] + off, "segment": 1} for f in db.fields]
        lab = base_label(f"mixed_pages_{i}", os.path.relpath(dst, out), "mixed", "el", "digital", "test", ka,
                         da.pages + db.pages, fields, {"segments": [ea, eb]}, ["mixed_pages"])
        lab["segments"] = [{"pages": list(range(1, off + 1)), "doc_type": a},
                           {"pages": list(range(off + 1, off + len(db.pages) + 1)), "doc_type": b}]
        write_labels(dst.replace(".pdf", ".labels.json"), lab)
        os.remove(pa); os.remove(pb); n += 1
    # 6 image inputs
    for i, t in enumerate(types):
        key, rng, co, path, d, info, exp, stem, folder = mk("image_input", t, idx=i)
        ext = "png" if i >= 4 else "jpg"
        dst = os.path.join(folder, f"{stem}.{ext}")
        fields, pages = scan_pdf(path, dst, d.fields, rng, strength="light", as_image=ext)
        os.remove(path)
        save(dst, key, t, f"image/{ext}", pages, fields, exp, "image_input", {"note": "page 1 only"}); n += 1
    key, rng, co, path, d, info, exp, stem, folder = mk("image_input", "tax_clearance_certificate", idx=9)
    dst = os.path.join(folder, f"{stem}.png")
    fields, pages = scan_pdf(path, dst, d.fields, rng, strength="medium", as_image="png")
    os.remove(path)
    save(dst, key, "tax_clearance_certificate", "image/png", pages, fields, exp, "image_input", {"note": "page 1 only"}); n += 1
    # 7 encrypted
    for i, (user_pw, desc) in enumerate([("ai4e", "user password 'ai4e' required to open"),
                                         ("", "owner password only; opens without a password, edits restricted")]):
        t = "gemi_general_certificate"
        key, rng, co, path, d, info, exp, stem, folder = mk("encrypted", t, idx=i)
        r = PdfReader(path); w = PdfWriter()
        for pg in r.pages:
            w.add_page(pg)
        w.encrypt(user_password=user_pw, owner_password="owner-ai4e", algorithm="AES-256")
        with open(path, "wb") as fh:
            w.write(fh)
        exp["expected_outcome"] = "problem: encrypted_document" if user_pw else "process normally"
        save(path, key, t, "digital", d.pages, d.fields, exp, "encrypted", {"note": desc}); n += 1
    # 8 corrupt / empty / not a PDF
    key, rng, co, path, d, info, exp, stem, folder = mk("corrupt", "tax_clearance_certificate", idx=0)
    data = open(path, "rb").read()
    open(path, "wb").write(data[: len(data) // 2])
    save(path, key, "tax_clearance_certificate", "digital", d.pages, [], {"expected_outcome": "problem: unreadable_document"}, "corrupt", {"note": "truncated at 50%"}); n += 1
    folder = os.path.join(E, "corrupt")
    for name, content, note in [("zero_bytes.pdf", b"", "empty file"),
                                ("not_a_pdf.pdf", "Αυτό είναι απλό κείμενο, όχι PDF.\n".encode(), "text with .pdf extension")]:
        p = os.path.join(folder, name)
        open(p, "wb").write(content)
        write_labels(p.replace(".pdf", ".labels.json"), {"schema": SCHEMA, "id": name[:-4], "file": os.path.relpath(p, out),
                     "synthetic": True, "doc_type": None, "variant": "invalid", "split": "test", "fields": [],
                     "expected": {"expected_outcome": "problem: unreadable_document"}, "edge_cases": ["corrupt"], "note": note}); n += 1
    # 9 rotated pages
    for i, (t, k) in enumerate([("tax_clearance_certificate", 1), ("representation_certificate", 1), ("solemn_declaration", 2)]):
        key, rng, co, path, d, info, exp, stem, folder = mk("rotated", t, idx=i)
        dst = os.path.join(folder, f"{stem}_{k * 90}deg.pdf")
        fields, pages = rotate_scan(path, dst, d.fields, rng, k)
        os.remove(path)
        save(dst, key, t, "scanned", pages, fields, exp, "rotated", {"rotation_degrees": k * 90, "note": "page 1 only"}); n += 1
    # 10 low quality
    for i, t in enumerate(["tax_clearance_certificate", "gemi_general_certificate", "solemn_declaration"]):
        key, rng, co, path, d, info, exp, stem, folder = mk("low_quality", t, idx=i)
        dst = os.path.join(folder, f"{stem}_scanned.pdf")
        fields, pages = scan_pdf(path, dst, d.fields, rng, dpi=100, strength="heavy", quality=35)
        os.remove(path)
        save(dst, key, t, "scanned", pages, fields, exp, "low_quality", {"scan": {"dpi": 100, "strength": "heavy", "quality": 35}}); n += 1
    # 11 blank page
    folder = os.path.join(E, "blank"); os.makedirs(folder, exist_ok=True)
    p = os.path.join(folder, "blank_page.pdf")
    w = PdfWriter(); w.add_blank_page(595.28, 841.89)
    with open(p, "wb") as fh:
        w.write(fh)
    write_labels(p.replace(".pdf", ".labels.json"), {"schema": SCHEMA, "id": "blank_page", "file": os.path.relpath(p, out),
                 "synthetic": True, "doc_type": "other", "variant": "digital", "split": "test", "fields": [],
                 "expected": {"expected_outcome": "classified as other / no fields"}, "edge_cases": ["blank"]}); n += 1
    # 12 IBAN on solemn declarations: one valid, one with a deliberately wrong check digit
    for i, valid in enumerate([True, False]):
        t = "solemn_declaration"
        ib = ids.iban(rng_for(f"edge:iban:{t}:{i}:number"), valid=valid)
        key, rng, co, path, d, info, exp, *_ = mk("iban", t, opts_kw={"iban": ib, "iban_invalid": not valid}, idx=i)
        exp["iban_valid"] = valid
        save(path, key, t, "digital", d.pages, d.fields, exp, "iban"); n += 1
    # 13 English with long-form company name and Greek labels mismatch: covered by core EN set.
    return n


# ---------------------------------------------------------------------------
def reference_cases(out):
    R = os.path.join(out, "reference")
    n = 0
    variants = {
        "a_all_valid_digital": "All five documents valid and consistent. Digital PDFs.",
        "b_all_valid_scanned": "Same as a, scanned.",
        "c_tax_expired": "Tax clearance expired on the reference date. Everything else valid.",
        "d_inconsistent": "Social-security clearance carries AFM 998877667 (bad check digit). "
                          "Solemn declaration signed by a person who is not a listed representative.",
    }
    base = dict(ids.REFERENCE_COMPANY)
    rng0 = rng_for("reference:people")
    reps = [ids.person(rng0), ids.person(rng0)]
    for r, role in zip(reps, ["Πρόεδρος και Διευθύνων Σύμβουλος", "Αντιπρόεδρος"]):
        r["role"] = role
        r["from"] = dt.date(2023, 6, 1)
    stranger = ids.person(rng0); stranger["role"] = "Διευθύνων Σύμβουλος"; stranger["from"] = dt.date(2024, 1, 1)
    for v, desc in variants.items():
        folder = os.path.join(R, v)
        os.makedirs(folder, exist_ok=True)
        case = {"schema": "ai4e-case-labels/0.1", "case": v, "description": desc, "synthetic": True,
                "reference_date": ids.REFERENCE_DATE.isoformat(),
                "subject": {"afm": base["afm"], "legal_name": base["legal_name"], "gemi": base["gemi"]},
                "documents": [], "expected_findings": []}
        for t in TYPES:
            key = f"reference:{v}:{t}"
            rng = rng_for(key)
            co = {**base, "representatives": list(reps)}
            idate = ids.REFERENCE_DATE - dt.timedelta(days=rng.randint(5, 20))
            opts = {"issue_date": idate, "arranged": False}
            if v == "c_tax_expired" and t == "tax_clearance_certificate":
                opts["issue_date"] = dt.date(2026, 9, 15)
                case["expected_findings"].append({"rule": "tax_clearance_valid", "result": "fail", "document": t})
            if v == "d_inconsistent" and t == "social_security_clearance_certificate":
                co["afm"] = "998877667"
                case["expected_findings"].append({"rule": "afm_check_digit", "result": "fail", "document": t})
                case["expected_findings"].append({"rule": "afm_matches_subject", "result": "fail", "document": t})
            if v == "d_inconsistent" and t == "solemn_declaration":
                co["representatives"] = [stranger]
                case["expected_findings"].append({"rule": "declarant_is_representative", "result": "fail", "document": t})
            path = os.path.join(folder, f"{SHORT[t]}.pdf")
            d, info = render(t, path, co, "el", rng, opts)
            if v == "d_inconsistent" and t == "social_security_clearance_certificate":
                for f in d.fields:
                    if f["name"] == "afm":
                        f["deliberately_invalid"] = True
            exp = expected(t, co, info, d.fields, opts)
            exp["subject"] = case["subject"]
            fields, pages, variant = d.fields, d.pages, "digital"
            if v == "b_all_valid_scanned":
                tmp = path + ".tmp.pdf"
                fields, pages = scan_pdf(path, tmp, d.fields, rng, strength="medium")
                os.replace(tmp, path)
                variant = "scanned"
            write_labels(path.replace(".pdf", ".labels.json"),
                         base_label(f"{v}/{SHORT[t]}", os.path.relpath(path, out), t, "el", variant, "test", key, pages, fields, exp, ["reference_case"]))
            case["documents"].append({"file": os.path.relpath(path, out), "doc_type": t, "validity": exp["validity"]["status"]})
            n += 1
        if not case["expected_findings"]:
            case["expected_findings"].append({"rule": "all", "result": "pass"})
        write_labels(os.path.join(folder, "case.labels.json"), case)
    return n


# ---------------------------------------------------------------------------
UNRELATED = [
    ("invoice", "ΤΙΜΟΛΟΓΙΟ ΠΑΡΟΧΗΣ ΥΠΗΡΕΣΙΩΝ", ["Αριθμός", "Ημερομηνία", "Πελάτης", "Α.Φ.Μ. πελάτη", "Περιγραφή", "Καθαρή αξία", "Φ.Π.Α. 24%", "Σύνολο"]),
    ("minutes", "ΠΡΑΚΤΙΚΟ ΣΥΝΕΔΡΙΑΣΗΣ ΔΙΟΙΚΗΤΙΚΟΥ ΣΥΜΒΟΥΛΙΟΥ", ["Ημερομηνία", "Τόπος", "Παρόντες", "Θέμα 1ο", "Απόφαση"]),
    ("application", "ΑΙΤΗΣΗ ΧΟΡΗΓΗΣΗΣ ΑΠΟΔΕΙΚΤΙΚΟΥ ΕΝΗΜΕΡΟΤΗΤΑΣ", ["Αιτών", "Α.Φ.Μ.", "Σκοπός", "Ημερομηνία αίτησης"]),
    ("lease", "ΙΔΙΩΤΙΚΟ ΣΥΜΦΩΝΗΤΙΚΟ ΜΙΣΘΩΣΗΣ", ["Εκμισθωτής", "Μισθωτής", "Μίσθιο", "Μίσθωμα", "Διάρκεια"]),
    ("letter_en", "COVER LETTER — TENDER SUBMISSION", ["To", "From", "Date", "Subject", "Enclosures"]),
]


def unrelated(out):
    folder = os.path.join(out, "unrelated")
    os.makedirs(folder, exist_ok=True)
    n = 0
    for kind, title, labels in UNRELATED:
        for i in range(2):
            key = f"unrelated:{kind}:{i}"
            rng = rng_for(key)
            co = ids.company(rng)
            p = ids.person(rng)
            path = os.path.join(folder, f"{kind}_{i}.pdf")
            d = Doc(path, rng)
            d.text(co["legal_name"], bold=True)
            d.text(co["address"])
            d.space(1)
            d.text(title, bold=True, size=d.size + 3, center=True)
            d.space(0.6)
            for lb in labels:
                val = rng.choice([co["afm"] if "Φ.Μ" in lb else None, f"{p['first_name']} {p['surname']}",
                                  ids.REFERENCE_DATE.strftime("%d/%m/%Y"), f"{rng.randint(100, 9999)},00 €",
                                  "Παροχή υπηρεσιών ανάπτυξης λογισμικού"]) or co["afm"]
                d.field(lb, "x", str(val))
            d.space(1)
            d.paragraph("Το παρόν έγγραφο δημιουργήθηκε αυτόματα για τις ανάγκες δοκιμών και δεν αποτελεί πιστοποιητικό. "
                        "Χρησιμοποιείται ως αρνητικό παράδειγμα για την ταξινόμηση εγγράφων." * rng.randint(1, 3))
            d.save()
            write_labels(path.replace(".pdf", ".labels.json"),
                         {"schema": SCHEMA, "id": f"{kind}_{i}", "file": os.path.relpath(path, out), "synthetic": True,
                          "doc_type": "other", "language": "en" if kind.endswith("_en") else "el", "variant": "digital",
                          "split": split_for(key), "fields": [], "expected": {"doc_type": "other"},
                          "edge_cases": ["hard_negative"] if kind == "application" else [], "subtype": kind})
            n += 1
    return n


REALISM_SOURCE = "obs-issued-document-layouts"


def realism_variants(out):
    """Extra layouts under realism/<type>/ (see realism.py). Own seed keys: the other groups are unchanged."""
    n = 0
    for doc_type, variants in real_layouts.VARIANTS.items():
        folder = os.path.join(out, "realism", doc_type)
        os.makedirs(folder, exist_ok=True)
        for i, (lang, extra) in enumerate(variants, start=1):
            key = f"realism:{doc_type}:{lang}:{i}"
            rng = rng_for(key)
            co = ids.company(rng)
            opts = {"issue_date": issue_date(rng), **extra}
            split = split_for(key)
            stem = f"{SHORT[doc_type]}_real_{lang}_{i:02d}"
            dig = os.path.join(folder, f"{stem}_digital.pdf")
            d = Doc(dig, rng)
            info = real_layouts.LAYOUTS[doc_type](d, co, lang, rng, opts)
            d.save()
            exp = expected(doc_type, co, info, d.fields, opts)
            extra_label = {"layout": "realism", "layout_options": {k: v for k, v in extra.items()}}
            lab = base_label(f"{stem}_digital", os.path.relpath(dig, out), doc_type, lang, "digital", split, key,
                             d.pages, d.fields, exp, ["realism"])
            lab.update(extra_label)
            lab["source_ids"] = source_ids_for(lab) + [REALISM_SOURCE]
            write_labels(dig.replace(".pdf", ".labels.json"), lab)
            scn = os.path.join(folder, f"{stem}_scanned.pdf")
            strength = rng.choice(["light", "medium"])
            fields, pages = scan_pdf(dig, scn, d.fields, rng, dpi=200, strength=strength)
            lab = base_label(f"{stem}_scanned", os.path.relpath(scn, out), doc_type, lang, "scanned", split, key,
                             pages, fields, exp, ["realism"])
            lab.update(extra_label)
            lab["scan"] = {"dpi": 200, "strength": strength}
            lab["source_ids"] = source_ids_for(lab) + [REALISM_SOURCE]
            write_labels(scn.replace(".pdf", ".labels.json"), lab)
            n += 2
    return n


def manifest(out):
    rows = []
    for root, _, files in os.walk(out):
        for f in sorted(files):
            if f.endswith(".labels.json") and f != "case.labels.json":
                lab = json.load(open(os.path.join(root, f), encoding="utf-8"))
                p = os.path.join(out, lab["file"])
                rows.append({"id": lab["id"], "file": lab["file"], "doc_type": lab.get("doc_type"),
                             "language": lab.get("language"), "variant": lab.get("variant"), "split": lab.get("split"),
                             "edge_cases": lab.get("edge_cases", []), "n_fields": len(lab.get("fields", [])),
                             "sha256": hashlib.sha256(open(p, "rb").read()).hexdigest()})
    rows.sort(key=lambda r: r["file"])
    json.dump({"schema": "ai4e-fixture-manifest/0.1", "seed": SEED, "reference_date": ids.REFERENCE_DATE.isoformat(),
               "generated_by": "ai4e_fixtures", "synthetic": True, "documents": rows},
              open(os.path.join(out, "manifest.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    for s in ("dev", "test"):
        with open(os.path.join(out, f"split-{s}.txt"), "w") as fh:
            fh.write("\n".join(r["file"] for r in rows if r["split"] == s) + "\n")
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2)))
    ap.add_argument("--quick", action="store_true", help="2 per type/language, for smoke tests")
    a = ap.parse_args()
    if os.path.exists(a.out):
        shutil.rmtree(a.out)
    os.makedirs(a.out)
    counts = {"el": 2, "en": 1} if a.quick else COUNTS
    tasks = [(a.out, t, lang, i) for t in TYPES for lang, k in counts.items() for i in range(1, k + 1)]
    with mp.Pool(a.jobs) as pool:
        n = sum(pool.imap_unordered(core_task, tasks, chunksize=4))
    print(f"core: {n}")
    print(f"edge: {edge_cases(a.out)}")
    print(f"reference: {reference_cases(a.out)}")
    print(f"unrelated: {unrelated(a.out)}")
    print(f"realism: {realism_variants(a.out)}")
    rows = manifest(a.out)
    print(f"total documents: {len(rows)}")


if __name__ == "__main__":
    main()
