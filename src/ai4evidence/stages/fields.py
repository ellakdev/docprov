# SPDX-License-Identifier: EUPL-1.2
"""Fields and tables stage → layer `fields_tables`.

Fills the template of the classified type (`config/templates/<type>.yaml`). A field's value is the text
to the right of its label on the same line; when the template names an entity type, the entity found
there by the entities stage supplies the value and is linked (`entity_refs`, `provenance.derived_from`). Every template
field is written, with `value: null` and `basis: searched` when nothing was found. Type `unknown`: no
fields. Type below its threshold: its template, every field `below_threshold`. Tables are copied from
the `layout` layer with a region per cell.
"""

import re
from typing import Any

from ai4evidence import __version__
from ai4evidence.normalize import collapse, compact, parse_date
from ai4evidence.stagekit import Context
from ai4evidence.textview import Page, clean_text, clean_tokens, config_dir, load_yaml, norm, pages, similar, solid
from ai4evidence.thresholds import Thresholds, status

STAGE = "fields"
REQUIRES = ("text", "layout", "classification", "entities")
COMPONENT = "template"
LABEL_CONFIDENCE = 0.8  # value read next to its label without an entity
FALLBACK_FACTOR = 0.9  # value taken from the best entity anywhere (no label found)
UNPARSED_CONFIDENCE = 0.3


def element_id(prefix: str, name: str) -> str:
    return f"{prefix}-" + re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


class Filler:
    def __init__(self, template: dict[str, Any], pgs: list[Page], entities: list[dict[str, Any]]):
        self.fields = template.get("fields", [])
        self.pages = pgs
        self.entities = entities
        self.labels: list[tuple[str, int]] = []  # (normalised label, field index), longest first
        for i, f in enumerate(self.fields):
            for lab in f.get("labels", []) or []:
                self.labels.append((norm(lab), i))
        self.labels.sort(key=lambda t: -len(t[0]))
        self.hits: dict[int, list[tuple[Page, list[dict[str, Any]], float]]] = {}
        self._scan()

    def _scan(self) -> None:
        """Assign each line to the field whose label (longest match) starts it."""
        for page in self.pages:
            for line in page.lines:
                best: tuple[int, int, float] | None = None  # (label words, field index, score)
                best_len = 0
                acc = ""
                for k, w in enumerate(line[:6], start=1):
                    acc += norm(w["text"])
                    if not acc:
                        continue
                    for lab, idx in self.labels:
                        if len(lab) < best_len:
                            continue
                        score = 1.0 if acc == lab else (similar(acc, lab) if len(lab) >= 6 else 0.0)
                        if score >= 0.88 and (len(lab) > best_len or best is None or score > best[2]):
                            best, best_len = (k, idx, score), len(lab)
                if best:
                    k, idx, score = best
                    self.hits.setdefault(idx, []).append((page, clean_tokens(line[k:]), score))
        # a field with exact label hits ignores its fuzzy ones (a title such as "CERTIFICATE OF ..." is
        # close to the label "Certificate no.")
        for idx, hits in self.hits.items():
            if any(h[2] == 1.0 for h in hits):
                self.hits[idx] = [h for h in hits if h[2] == 1.0]

    def line_entities(self, page: Page, words: list[dict[str, Any]], spec: dict[str, Any]) -> list[dict[str, Any]]:
        if not words:
            return []
        s, e = words[0]["span"]["start"], words[-1]["span"]["end"]
        types = spec.get("type")
        types = types if isinstance(types, list) else [types]
        out = []
        for ent in self.entities:
            if ent["type"] not in types or (spec.get("scheme") and ent.get("scheme") != spec["scheme"]):
                continue
            for r in ent["provenance"]["regions"]:
                sp = r.get("text_span")
                if r["page"] == page.no and sp and sp["start"] < e and sp["end"] > s:
                    out.append(ent)
                    break
        return out

    def best_entity(self, spec: dict[str, Any], component: str | None = None) -> dict[str, Any] | None:
        types = spec.get("type")
        types = types if isinstance(types, list) else [types]
        cands = [
            e
            for e in self.entities
            if e["type"] in types
            and (not spec.get("scheme") or e.get("scheme") == spec["scheme"])
            and (component is None or e["provenance"]["component"] == component)
        ]
        return max(cands, key=lambda e: e["confidence"]) if cands else None

    def paragraph(self, f: dict[str, Any]) -> tuple[Page, list[dict[str, Any]]] | None:
        starts = [norm(s) for s in f.get("starts", [])]
        label_norms = {lab for lab, _ in self.labels}
        for page in self.pages:
            for i, line in enumerate(page.lines):
                if not any(norm(" ".join(w["text"] for w in line)).startswith(s) for s in starts if s):
                    continue
                words = list(line)
                for nxt in page.lines[i + 1 :]:
                    head = norm(nxt[0]["text"]) if nxt else ""
                    if not nxt or head in label_norms or any(norm(w["text"]) in label_norms for w in nxt[:1]):
                        break
                    words += nxt
                return page, words
        return None


def _normalize(value_type: str, text: str, f: dict[str, Any]) -> Any:
    if value_type == "date":
        return parse_date(text)
    if value_type == "identifier":
        return compact(text)
    if f.get("values"):
        for k, v in f["values"].items():
            if norm(k) == norm(text):
                return v
    return collapse(text)


def build_fields(
    doc_type: str,
    template: dict[str, Any],
    pgs: list[Page],
    entities: list[dict[str, Any]],
    th: Thresholds,
    below: bool,
) -> list[dict[str, Any]]:
    filler = Filler(template, pgs, entities)
    entity_status = {e["element_id"]: e.get("status") for e in entities}
    searched = [{"page": p.no, "bbox": p.box()} for p in pgs] or [{"page": 1, "bbox": [0.0, 0.0, 1.0, 1.0]}]
    out: list[dict[str, Any]] = []

    def emit(name: str, f: dict[str, Any], found: dict[str, Any] | None) -> None:
        fld: dict[str, Any] = {"element_id": element_id("f", name), "name": name, "value_type": f["value_type"]}
        if found is None:
            fld["value"] = None
            fld["required"] = bool(f.get("required", False))
            fld["provenance"] = {"stage": STAGE, "component": COMPONENT, "regions": searched, "basis": "searched"}
            out.append(fld)
            return
        fld["value"] = found["value"]
        fld["normalized_value"] = found["normalized"]
        if found.get("currency"):
            fld["currency"] = found["currency"]
        fld["required"] = bool(f.get("required", False))
        conf = round(found["confidence"], 4)
        fld["confidence"] = conf
        # below threshold if the type is, or if any linked entity is (status propagation)
        weak = any(entity_status.get(r) == "below_threshold" for r in found.get("refs") or [])
        fld["status"] = "below_threshold" if below or weak else status(conf, th.field(doc_type, name))
        prov: dict[str, Any] = {
            "stage": STAGE,
            "component": COMPONENT,
            "regions": found["regions"],
            "basis": "derived" if found.get("refs") else "extracted",
        }
        if found.get("refs"):
            fld["entity_refs"] = found["refs"]
            prov["derived_from"] = found["refs"]
        fld["provenance"] = prov
        out.append(fld)

    def from_hit(f: dict[str, Any], page: Page, words: list[dict[str, Any]], score: float) -> dict[str, Any] | None:
        if not words:
            return None
        # Reading confidence: the value was read next to its label. An entity's own tier (e.g. a failed
        # check digit) says whether the value is valid, which is for validation to judge, so the field
        # takes the higher of the two.
        read = LABEL_CONFIDENCE * score
        ocr = page.ocr_confidence(words)
        if ocr is not None:
            read *= 0.7 + 0.3 * ocr
        spec = f.get("entity")
        if spec:
            ents = filler.line_entities(page, words, spec)
            if ents:
                ent = max(ents, key=lambda e: e["confidence"])
                return {
                    "value": ent["text"],
                    "normalized": ent.get("normalized_value"),
                    "currency": ent.get("currency"),
                    "confidence": max(ent["confidence"] * score, read),
                    "regions": ent["provenance"]["regions"],
                    "refs": [ent["element_id"]],
                }
        text = clean_text(words)
        if not text:
            return None
        normalized = _normalize(f["value_type"], text, f)
        conf = read
        if f["value_type"] in ("date", "monetary_amount") and normalized is None:
            conf = UNPARSED_CONFIDENCE
        return {"value": text, "normalized": normalized, "confidence": conf, "regions": [page.region(words)]}

    for idx, f in enumerate(filler.fields):
        name = f["name"]
        hits = filler.hits.get(idx, [])
        if "[]" in name:
            for n in range(max(1, len(hits))):
                found = from_hit(f, *hits[n]) if n < len(hits) else None
                emit(name.replace("[]", f"[{n}]"), f, found)
            continue
        found = None
        if f.get("kind") == "paragraph":
            para = filler.paragraph(f)
            if para:
                found = from_hit(f, para[0], para[1], 1.0)
        elif hits:
            found = from_hit(f, *hits[0])
        if found is None and not hits and f.get("entity") and (f.get("near") == "header" or f.get("fallback")):
            ent = filler.best_entity(f["entity"], "rules-header" if f.get("near") == "header" else None)
            if ent:
                found = {
                    "value": ent["text"],
                    "normalized": ent.get("normalized_value"),
                    "currency": ent.get("currency"),
                    "confidence": ent["confidence"] * FALLBACK_FACTOR,
                    "regions": ent["provenance"]["regions"],
                    "refs": [ent["element_id"]],
                }
        emit(name, f, found)
    return out


def build_tables(layout: dict[str, Any]) -> list[dict[str, Any]]:
    tables = []
    for i, t in enumerate(layout.get("tables", []), start=1):
        tid = f"t-{i}"
        cells = []
        for c in t.get("cells", []):
            cells.append(
                {
                    "element_id": f"{tid}-c{c['row']}-{c['column']}",
                    "row": c["row"],
                    "column": c["column"],
                    "row_span": c.get("row_span", 1),
                    "column_span": c.get("column_span", 1),
                    "is_header": bool(c.get("is_header", False)),
                    "text": c.get("text", ""),
                    "provenance": {
                        "stage": STAGE,
                        "component": t.get("component", "layout"),
                        "regions": [{"page": t["page"], "bbox": solid(list(c["bbox"]))}],
                        "basis": "extracted",
                    },
                }
            )
        tables.append(
            {
                "element_id": tid,
                "row_count": t.get("row_count", 0),
                "column_count": t.get("column_count", 0),
                "cells": cells,
                "provenance": {
                    "stage": STAGE,
                    "component": t.get("component", "layout"),
                    "regions": [{"page": t["page"], "bbox": solid(list(t["bbox"]))}],
                    "basis": "extracted",
                },
            }
        )
    return tables


def run(ctx: Context) -> dict[str, Any]:
    cdir = config_dir(ctx.config_path)
    th = Thresholds.load(cdir)
    cls = ctx.layer("classification")
    doc_type = cls["code"]
    types = load_yaml(cdir / "document_types.yaml").get("types") or {}
    fields: list[dict[str, Any]] = []
    meta: dict[str, Any] = {"stage": STAGE, "component": COMPONENT, "version": __version__}
    if doc_type in types:
        template = load_yaml(cdir / types[doc_type]["template"])
        meta["model_revisions"] = {"template": f"{doc_type}@{template.get('version', '0')}"}
        below = cls.get("status") == "below_threshold"
        fields = build_fields(
            doc_type, template, pages(ctx.layer("text")), ctx.layer("entities")["entities"], th, below
        )
    return {
        "document_type": doc_type,
        "fields": fields,
        "tables": build_tables(ctx.layer("layout") or {}),
        "meta": meta,
    }
