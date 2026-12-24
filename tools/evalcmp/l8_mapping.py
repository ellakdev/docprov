# SPDX-License-Identifier: EUPL-1.2
"""Λ8 · Mapping to standard vocabularies, on the test split: coverage only.

Correctness of each mapping needs the reference mapping table that the contracting authority has not yet
provided, so it is not measured here. Coverage is measured from the Σ7 layer the pipeline actually wrote:
the share of output elements (fields, entity types) whose mapping status is `mapped`, and the share with any
reviewed decision (`mapped`, `no_match`, `not_applicable`) as opposed to `pending`.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

from tools.evalcmp import common as C

CAP = "L8"
NAME = "l8_mapping"
DECIDED = {"mapped", "no_match", "not_applicable"}


def elements(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    items = []
    for r in rows:
        layer = C.pipeline(C.SET_DIR / r["file"])["layers"].get("standards_mapping") or {}
        for e in layer.get("elements", []):
            st = (e.get("standard_mapping") or {}).get("status", "missing")
            kind = "entity" if str(e.get("element_ref", "")).startswith("e-") else "field"
            items.append({"stratum": C.stratum(r), "status": st, "kind": kind, "name": e.get("name", "")})
        if layer:
            items.append(
                {
                    "stratum": C.stratum(r),
                    "status": (layer.get("document_type") or {}).get("status", "missing"),
                    "kind": "document_type",
                    "name": "document_type",
                }
            )
    return items


def compute(items: list[dict[str, Any]]) -> dict[str, tuple[Any, int]]:
    n = len(items)
    f = [i for i in items if i["kind"] == "field"]
    e = [i for i in items if i["kind"] == "entity"]
    return {
        "element_coverage": (C.ratio(sum(i["status"] == "mapped" for i in items), n), n),
        "field_coverage": (C.ratio(sum(i["status"] == "mapped" for i in f), len(f)), len(f)),
        "entity_type_coverage": (C.ratio(sum(i["status"] == "mapped" for i in e), len(e)), len(e)),
        "decided_share": (C.ratio(sum(i["status"] in DECIDED for i in items), n), n),
    }


def table_inventory() -> dict[str, Any]:
    import yaml

    cfg = yaml.safe_load((C.REPO / "config" / "mapping.yaml").read_text(encoding="utf-8"))
    tsv = (C.REPO / "config" / "mapping.sssom.tsv").read_text(encoding="utf-8").splitlines()
    rows = [ln for ln in tsv if ln and not ln.startswith("#")][1:]
    st: Counter[str] = Counter()
    for sect in ("fields", "entities"):
        for k, v in (cfg.get(sect) or {}).items():
            if k != "default":
                st[f"{sect}.{v.get('status')}"] += 1
    return {"sssom_rows": len(rows), "configured": dict(sorted(st.items()))}


def run(out_dir: Path, quick: bool = False) -> dict[str, Any]:
    rows = [r for r in C.split_rows("test", quick=quick) if not C.is_unrelated(r)]
    items = elements(rows)
    metrics = C.rows_by_strata("sssom-table", items, compute)
    by_name: dict[str, list[dict[str, Any]]] = {}
    for i in items:
        by_name.setdefault(f"{i['kind']}:{i['name']}", []).append(i)
    status_counts = {k: dict(sorted(Counter(i["status"] for i in v).items())) for k, v in sorted(by_name.items())}
    v = C.overall(metrics, "sssom-table", "field_coverage")
    inv = table_inventory()
    return {
        "capability": CAP,
        "title": "Λ8 Mapping to standard vocabularies",
        "unit": "output element",
        "meta": C.meta("test", quick=quick),
        "candidates": [
            C.candidate(
                "sssom-table",
                "Reviewed SSSOM mapping table applied by Σ7 (shipped)",
                "shipped",
                "EUPL-1.2",
                "CC-BY-4.0",
                component="ai4evidence",
                selected=True,
                coverage="Fields and entity types; every element gets mapped, no_match, not_applicable or pending "
                "with a reason; SEMIC Core Business 2.2.0 verified, Core Person and Core Location pending.",
            )
        ],
        "single_candidate_reason": (
            "Annex Β.8 lists no automatic mapping component that could be licensed and run offline; automatic "
            "suggestion (embedding similarity to vocabulary labels) needs the reference table to score it, which "
            "is not yet provided. The curated table is therefore the only candidate."
        ),
        "metrics": metrics,
        "status_counts": status_counts,
        "table": inv,
        "not_measured_metrics": [
            {
                "metric": "mapping_correctness",
                "reason": "Deferred: the reference mapping table from the contracting authority is not yet available.",
            },
        ],
        "selection": {
            "selected": "sssom-table",
            "justification": f"Only candidate. It maps {C.pct(v)} of the fields returned on the test split "
            f"({inv['sssom_rows']} reviewed SSSOM rows); everything else is recorded "
            "as no_match or pending with a reason, never guessed.",
        },
    }
