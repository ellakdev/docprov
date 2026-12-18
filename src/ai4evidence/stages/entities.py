# SPDX-License-Identifier: EUPL-1.2
"""Entities stage → layer `entities`.

Rule recognisers only (no statistical model is bundled):
- identifiers by pattern with check digits from python-stdnum (AFM, AMKA, IBAN) or by pattern and a
  preceding scheme label (ADT, GEMI, ADA);
- dates (Greek `dd/mm/yyyy`, English and Greek long form) and amounts with a currency marker;
- person, organisation, place and document number from the value next to a known label, the issuing
  organisation from header lines, and «quoted» organisation names in running text.
Where two rules find the same type over overlapping text, the higher confidence wins.
"""

import re
from typing import Any

from stdnum import iban as std_iban
from stdnum.gr import amka as std_amka
from stdnum.gr import vat as std_vat

from ai4evidence import __version__
from ai4evidence.normalize import (
    AMOUNT_EL,
    AMOUNT_EN,
    LONG_DATE,
    NUMERIC_DATE,
    REPAIRED_DATE,
    collapse,
    compact,
    id_card,
    parse_amount,
    parse_date,
    parse_repaired_date,
)
from ai4evidence.stagekit import Context
from ai4evidence.textview import Page, clean_text, clean_tokens, config_dir, norm, pages, similar
from ai4evidence.thresholds import Thresholds, status

STAGE = "entities"
REQUIRES = ("text",)
COMPONENT = "rules"

DIGITS = {
    "AFM": re.compile(r"(?<![\w/.])(\d{9})(?![\w/])"),
    "AMKA": re.compile(r"(?<![\w/.])(\d{11})(?![\w/])"),
    "GEMI": re.compile(r"(?<![\w/.])(\d{12})(?![\w/])"),
}
IBAN = re.compile(r"(?<![A-Z0-9])([A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]){11,30})(?![A-Z0-9])")
ADT = re.compile(r"(?<![^\W\d_])([A-ZΑ-Ω]{1,2})\s?(\d{6})(?!\d)")
ADA = re.compile(r"(?<![\wΑ-Ω])([0-9Α-Ω]{10}-[0-9Α-Ω]{3})(?![\w])")
QUOTED = re.compile(r"«([^»\n]{2,120})»")
CHECKERS = {"AFM": std_vat.is_valid, "AMKA": std_amka.is_valid}


class Finder:
    def __init__(self, cfg: dict[str, Any]):
        self.cfg = cfg
        self.tiers = cfg.get("tiers", {})
        self.ocr_weight = float(cfg.get("ocr_weight", 0.3))
        self.ctx_chars = int(cfg.get("context_chars", 40))
        self.ctx_labels = {k: [norm(x) for x in v] for k, v in (cfg.get("context_labels") or {}).items()}
        self.anchored: list[tuple[str, dict[str, Any]]] = []
        for rule in cfg.get("anchored", []):
            for lab in rule["labels"]:
                self.anchored.append((norm(lab), rule))
        self.anchored.sort(key=lambda t: -len(t[0]))
        self.found: list[dict[str, Any]] = []

    # -- helpers -----------------------------------------------------------------------------------
    def conf(self, tier: str, page: Page, words: list[dict[str, Any]]) -> float:
        c = float(self.tiers.get(tier, 0.5))
        ocr = page.ocr_confidence(words)
        if ocr is not None:
            c *= 1 - self.ocr_weight + self.ocr_weight * ocr
        return round(c, 4)

    def has_context(self, page: Page, start: int, scheme: str) -> bool:
        ls = page.text.rfind("\n", 0, start) + 1
        if not norm(page.text[ls:start]) and ls > 0:  # value starts its line: the label may end the previous one
            ls = page.text.rfind("\n", 0, ls - 1) + 1
        before = norm(page.text[max(ls, start - self.ctx_chars) : start])
        return any(lab and lab in before for lab in self.ctx_labels.get(scheme, []))

    def add(
        self,
        page: Page,
        start: int,
        end: int,
        etype: str,
        normalized: Any,
        tier: str,
        scheme: str | None = None,
        component: str = "rules",
        currency: str | None = None,
    ) -> None:
        words = page.words_in_span(start, end)
        if not words:
            return
        ent: dict[str, Any] = {
            "type": etype,
            "text": page.text[start:end],
            "normalized_value": normalized,
            "confidence": self.conf(tier, page, words),
            "_span": (page.no, start, end),
            "_component": component,
            "_region": page.region(words, (start, end)),
        }
        if scheme:
            ent["scheme"] = scheme
        if currency:
            ent["currency"] = currency
        self.found.append(ent)

    # -- recognisers -------------------------------------------------------------------------------
    def identifiers(self, page: Page) -> None:
        for scheme, pat in DIGITS.items():
            for m in pat.finditer(page.text):
                ctx = self.has_context(page, m.start(1), scheme)
                check = CHECKERS.get(scheme)
                if check is None:
                    if ctx:
                        self.add(page, m.start(1), m.end(1), "IDENTIFIER", m.group(1), "pattern_context", scheme)
                    continue
                if check(m.group(1)):
                    self.add(
                        page,
                        m.start(1),
                        m.end(1),
                        "IDENTIFIER",
                        m.group(1),
                        "check_digit_context" if ctx else "check_digit",
                        scheme,
                    )
                elif ctx:
                    self.add(page, m.start(1), m.end(1), "IDENTIFIER", m.group(1), "check_digit_failed", scheme)
        for m in IBAN.finditer(page.text):
            value = compact(m.group(1))
            ok = std_iban.is_valid(value)
            if ok or self.has_context(page, m.start(1), "IBAN"):
                self.add(
                    page,
                    m.start(1),
                    m.end(1),
                    "IDENTIFIER",
                    value,
                    "check_digit_context" if ok else "check_digit_failed",
                    "IBAN",
                )
        for m in ADT.finditer(page.text):
            if self.has_context(page, m.start(), "ADT"):
                self.add(page, m.start(), m.end(), "IDENTIFIER", id_card(m.group(0)), "pattern_context", "ADT")
        for m in ADA.finditer(page.text):
            if self.has_context(page, m.start(1), "ADA"):
                self.add(page, m.start(1), m.end(1), "DOCUMENT_NUMBER", m.group(1), "pattern_context", "ADA")

    def dates(self, page: Page) -> None:
        for pat in (NUMERIC_DATE, LONG_DATE):
            for m in pat.finditer(page.text):
                iso = parse_date(m.group(0))
                if iso:
                    self.add(page, m.start(), m.end(), "DATE", iso, "date")
        for m in REPAIRED_DATE.finditer(page.text):
            iso = parse_repaired_date(m.group(0))
            if iso:
                self.add(page, m.start(), m.end(), "DATE", iso, "date_repaired")

    def amounts(self, page: Page) -> None:
        markers = [norm(x) for x in self.cfg.get("currency_markers", [])] + ["€"]
        for pat in (AMOUNT_EL, AMOUNT_EN):
            for m in pat.finditer(page.text):
                ls = page.text.rfind("\n", 0, m.start()) + 1
                le = page.text.find("\n", m.end())
                line = page.text[ls : le if le >= 0 else len(page.text)]
                if "€" in line or any(mk and mk in norm(line) for mk in markers):
                    value = parse_amount(m.group(0))
                    if value:
                        self.add(page, m.start(), m.end(), "MONETARY_AMOUNT", value, "amount", currency="EUR")

    def label_values(self, page: Page) -> None:
        for line in page.lines:
            words = [w for w in line if w["text"]]
            hit = self.match_label(words)
            if hit is None:
                continue
            k, rule = hit
            if not rule.get("type"):
                continue
            value_words = clean_tokens(words[k:])
            if not value_words:
                continue
            text = clean_text(value_words)
            if not text:
                continue
            start = value_words[0]["span"]["start"]
            end = value_words[-1]["span"]["end"]
            etype, scheme = rule["type"], rule.get("scheme")
            if etype == "DOCUMENT_NUMBER":
                tok = next((w for w in value_words if re.search(r"\d", w["text"])), None)
                if tok is None:
                    continue
                value = tok["text"].strip(".,;:")
                self.add(
                    page,
                    tok["span"]["start"],
                    tok["span"]["start"] + len(value),
                    etype,
                    value,
                    "label_anchored",
                    scheme,
                    "rules-label",
                )
            elif etype == "IDENTIFIER" and scheme == "ADT":
                self.add(page, start, end, etype, id_card(text), "label_anchored", scheme, "rules-label")
            else:
                s = page.text.find(text, start)
                s = s if 0 <= s < end else start
                self.add(page, s, s + len(text), etype, collapse(text), "label_anchored", None, "rules-label")

    def match_label(self, words: list[dict[str, Any]]) -> tuple[int, dict[str, Any]] | None:
        """Longest known label at the start of the line → (number of label words, rule)."""
        acc = ""
        best: tuple[int, dict[str, Any]] | None = None
        best_len, best_score = 0, 0.0
        for k, w in enumerate(words[:6], start=1):
            acc += norm(w["text"])
            for lab, rule in self.anchored:
                if len(lab) < best_len or not acc:
                    continue
                score = 1.0 if acc == lab else (similar(acc, lab) if len(lab) >= 6 else 0.0)
                if score >= 0.88 and (len(lab) > best_len or score > best_score):
                    best, best_len, best_score = (k, rule), len(lab), score
        return best

    def header_orgs(self, page: Page) -> None:
        h = self.cfg.get("header", {}) or {}
        if page.no != 1:
            return
        limit = page.height * float(h.get("top_share", 0.3))
        keys = [norm(k) for k in h.get("keywords", [])]
        for line in page.lines:
            if not line or line[0]["bbox"][1] > limit or self.match_label(line):
                continue
            line = clean_tokens(line)
            if not line:
                continue
            text = " ".join(w["text"] for w in line)
            letters = [c for c in text if c.isalpha()]
            if not letters or sum(c.isupper() for c in letters) / len(letters) < 0.5:
                continue
            if any(k and k in norm(text) for k in keys):
                start, end = line[0]["span"]["start"], line[-1]["span"]["end"]
                self.add(
                    page, start, end, "ORGANIZATION", collapse(page.text[start:end]), "header", None, "rules-header"
                )

    def quoted_orgs(self, page: Page) -> None:
        for m in QUOTED.finditer(page.text):
            self.add(page, m.start(1), m.end(1), "ORGANIZATION", collapse(m.group(1)), "quoted", None, "rules-quoted")

    # -- result ------------------------------------------------------------------------------------
    def resolve(self) -> list[dict[str, Any]]:
        """Same type over overlapping text: keep the higher confidence (earlier on ties)."""
        kept: list[dict[str, Any]] = []
        for e in sorted(self.found, key=lambda e: -e["confidence"]):
            p, s, t = e["_span"]
            clash = any(
                k["type"] == e["type"] and k["_span"][0] == p and k["_span"][1] < t and s < k["_span"][2] for k in kept
            )
            if not clash:
                kept.append(e)
        kept.sort(key=lambda e: e["_span"])
        return kept


def run(ctx: Context) -> dict[str, Any]:
    th = Thresholds.load(config_dir(ctx.config_path))
    f = Finder(ctx.config)
    for page in pages(ctx.layer("text")):
        f.identifiers(page)
        f.dates(page)
        f.amounts(page)
        f.label_values(page)
        f.header_orgs(page)
        f.quoted_orgs(page)
    out = []
    for i, e in enumerate(f.resolve(), start=1):
        ent = {
            "element_id": f"e-{i}",
            "type": e["type"],
            **({"scheme": e["scheme"]} if "scheme" in e else {}),
            "text": e["text"],
            "normalized_value": e["normalized_value"],
            **({"currency": e["currency"]} if "currency" in e else {}),
            "confidence": e["confidence"],
            "status": status(e["confidence"], th.entity(e["type"], e.get("scheme"))),
            "provenance": {
                "stage": STAGE,
                "component": e["_component"],
                "regions": [e["_region"]],
                "basis": "extracted",
            },
        }
        out.append(ent)
    return {"entities": out, "meta": {"stage": STAGE, "component": COMPONENT, "version": __version__}}
