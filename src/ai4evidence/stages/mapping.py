# SPDX-License-Identifier: EUPL-1.2
"""Vocabulary mapping stage → layer `standards_mapping`.

Looks up the document type, every field (by name, with `[n]` indexes folded to `[]`) and every entity
(by type) in `config/mapping.yaml`; vocabulary versions come from `config/vocabularies.yaml`. Each element
gets `mapped`, `no_match`, `not_applicable` or `pending`; all but `mapped` carry a reason.
"""

import re
from typing import Any

from ai4evidence import __version__
from ai4evidence.stagekit import Context, ContractError
from ai4evidence.textview import config_dir, load_yaml

STAGE = "mapping"
REQUIRES = ("classification", "entities", "fields_tables")
COMPONENT = "mapping-table"


def _resolve(entry: dict[str, Any], vocabs: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {"status": entry["status"]}
    if entry["status"] == "mapped":
        maps = []
        for m in entry.get("mappings", []):
            v = vocabs.get(m["vocabulary"])
            if not v:
                raise ContractError("MAPPING-INVALID")
            maps.append(
                {
                    "vocabulary": v.get("title", m["vocabulary"]),
                    "vocabulary_version": str(v["version"]),
                    "term_uri": m["term_uri"],
                    "match_type": m["match_type"],
                    "mapping_ref": m["mapping_ref"],
                }
            )
        if not maps:
            raise ContractError("MAPPING-INVALID")
        out["mappings"] = maps
    else:
        if not entry.get("reason"):
            raise ContractError("MAPPING-INVALID")
        out["reason"] = entry["reason"]
    return out


def run(ctx: Context) -> dict[str, Any]:
    cdir = config_dir(ctx.config_path)
    table = load_yaml(cdir / ctx.config.get("mapping_file", "mapping.yaml"))
    vocabs = load_yaml(cdir / ctx.config.get("vocabularies_file", "vocabularies.yaml")).get("vocabularies", {})
    doc_type = ctx.layer("classification")["code"]
    dts = table.get("document_types", {})
    out_type = _resolve(dts.get(doc_type) or dts["default"], vocabs)
    fmap, emap = table.get("fields", {}), table.get("entities", {})
    elements: list[dict[str, Any]] = []
    for f in ctx.layer("fields_tables")["fields"]:
        key = re.sub(r"\[\d+\]", "[]", f["name"])
        entry = fmap.get(key) or fmap["default"]
        elements.append(
            {"element_ref": f["element_id"], "name": f["name"], "standard_mapping": _resolve(entry, vocabs)}
        )
    for e in ctx.layer("entities")["entities"]:
        entry = emap.get(e["type"]) or emap["default"]
        elements.append({"element_ref": e["element_id"], "standard_mapping": _resolve(entry, vocabs)})
    return {
        "document_type": out_type,
        "elements": elements,
        "meta": {"stage": STAGE, "component": COMPONENT, "version": __version__},
    }
