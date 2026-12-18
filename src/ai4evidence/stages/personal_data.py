# SPDX-License-Identifier: EUPL-1.2
"""Personal-data stage → layer `personal_data`.

Marks, never redacts, and never copies a value: each mark names a category and the IDs of the elements
it covers. Marked: entities that always belong to a person (PERSON, AMKA, ADT, IBAN), fields in a person
context (declarant, representative) with the entities they link (so a natural person's AFM is marked and
a company's is not), and e-mail addresses and phone numbers in free text that nothing else covers
(Presidio pattern recognisers, our own patterns only; no language model is loaded).
"""

import re
from typing import Any

from ai4evidence import __version__
from ai4evidence.stagekit import Context
from ai4evidence.textview import config_dir, load_yaml, pages, solid, union
from ai4evidence.thresholds import status

STAGE = "personal_data"
REQUIRES = ("text", "entities", "fields_tables")
COMPONENT = "personal-data"


def _recognisers(specs: list[dict[str, Any]]) -> list[tuple[dict[str, Any], Any]]:
    from presidio_analyzer import Pattern, PatternRecognizer

    out = []
    for s in specs:
        rec = PatternRecognizer(
            supported_entity=s["name"].upper(),
            supported_language="el",
            patterns=[Pattern(s["name"], s["regex"], float(s.get("score", 0.8)))],
        )
        out.append((s, rec))
    return out


def _overlaps(a: list[float], b: list[float]) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def run(ctx: Context) -> dict[str, Any]:
    cfg = load_yaml(config_dir(ctx.config_path) / ctx.config.get("personal_data_file", "personal_data.yaml"))
    threshold = float(ctx.config.get("mark_threshold", 0.5))
    cats = cfg.get("categories", {})
    entities = {e["element_id"]: e for e in ctx.layer("entities")["entities"]}
    fields = [f for f in ctx.layer("fields_tables")["fields"] if f.get("value") is not None]
    marks: list[dict[str, Any]] = []
    covered: set[str] = set()

    def mark(category: str, targets: list[str], regions: list[dict[str, Any]], conf: float, component: str) -> None:
        conf = round(max(0.0, min(1.0, conf)), 4)
        marks.append(
            {
                "element_id": f"pd-{len(marks) + 1}",
                "category": category,
                "special_category": bool((cats.get(category) or {}).get("special", False)),
                "targets": targets,
                "confidence": conf,
                "status": status(conf, threshold),
                "provenance": {
                    "stage": STAGE,
                    "component": component,
                    "regions": regions,
                    "derived_from": targets,
                    "basis": "derived",
                },
            }
        )
        covered.update(targets)

    # 1. fields in a person context, with their entities
    for rule in cfg.get("person_fields", []):
        pat = re.compile(rule["field"])
        for f in fields:
            if pat.match(f["name"]) and f["element_id"] not in covered:
                refs = [r for r in f.get("entity_refs", []) if r in entities]
                mark(
                    rule["category"],
                    [f["element_id"], *refs],
                    f["provenance"]["regions"],
                    float(f.get("confidence", 0.5)),
                    "person-context",
                )
    # 2. entities that always belong to a person
    for rule in cfg.get("entities", []):
        for e in entities.values():
            if e["element_id"] in covered or e["type"] != rule["type"]:
                continue
            if rule.get("scheme") and e.get("scheme") != rule["scheme"]:
                continue
            mark(rule["category"], [e["element_id"]], e["provenance"]["regions"], float(e["confidence"]), "entity-type")
    # 3. free text nothing else covers
    # skip text already marked or covered by an entity (a company address is a LOCATION entity, not personal)
    marked_boxes = [(r["page"], r["bbox"]) for m in marks for r in m["provenance"]["regions"]]
    marked_boxes += [(r["page"], r["bbox"]) for e in entities.values() for r in e["provenance"]["regions"]]
    specs = cfg.get("free_text", [])
    if specs:
        recs = _recognisers(specs)
        for page in pages(ctx.layer("text")):
            for spec, rec in recs:
                for hit in rec.analyze(page.text, entities=[spec["name"].upper()], nlp_artifacts=None):
                    words = page.words_in_span(hit.start, hit.end)
                    if not words:
                        continue
                    box = solid(union([w["bbox"] for w in words]))
                    if any(p == page.no and _overlaps(box, b) for p, b in marked_boxes):
                        continue
                    target = next(
                        (
                            f["element_id"]
                            for f in fields
                            for r in f["provenance"]["regions"]
                            if r["page"] == page.no and _overlaps(box, r["bbox"])
                        ),
                        None,
                    )
                    targets = [target] if target else [w["id"] for w in words]
                    region = {"page": page.no, "bbox": box, "text_span": {"start": hit.start, "end": hit.end}}
                    mark(spec["category"], targets, [region], float(hit.score), "presidio-patterns")
                    marked_boxes.append((page.no, box))
    return {"marks": marks, "meta": {"stage": STAGE, "component": COMPONENT, "version": __version__}}
