# SPDX-License-Identifier: EUPL-1.2
"""The provenance rule (PROV-001): every element has provenance with at least one region whose box is
non-empty. Used by the assembly stage on the assembled output and by the orchestrator on a stage layer that the runner
refused, so a component that drops positions leads to a rejection, not a failure."""

from typing import Any

from ai4evidence.stagekit import STAGE_CODES

RULE = "PROV-001"
MESSAGE = {
    "el": "Το στοιχείο δεν έχει περιοχή σελίδας (προέλευση).",
    "en": "The element has no page region (provenance).",
}
LABELS = {
    "document_type": ("Τύπος εγγράφου", "Document type"),
    "field": ("Πεδίο", "Field"),
    "table": ("Πίνακας", "Table"),
    "cell": ("Κελί", "Cell"),
    "entity": ("Οντότητα", "Entity"),
    "personal_data": ("Σήμανση προσωπικών δεδομένων", "Personal-data mark"),
}


def _ok(el: dict[str, Any]) -> bool:
    prov = el.get("provenance")
    if not isinstance(prov, dict):
        return False
    regions = prov.get("regions") or []
    if not regions:
        return False
    for r in regions:
        b = r.get("bbox") if isinstance(r, dict) else None
        if not b or len(b) != 4 or not (b[2] > b[0] and b[3] > b[1]):
            return False
    return True


def elements(output: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
    """(element type, JSON pointer, element) for every element that must carry provenance."""
    out: list[tuple[str, str, dict[str, Any]]] = []
    if isinstance(output.get("document_type"), dict):
        out.append(("document_type", "/document_type", output["document_type"]))
    for i, f in enumerate(output.get("fields") or []):
        out.append(("field", f"/fields/{i}", f))
    for i, t in enumerate(output.get("tables") or []):
        out.append(("table", f"/tables/{i}", t))
        for j, c in enumerate(t.get("cells") or []):
            out.append(("cell", f"/tables/{i}/cells/{j}", c))
    for i, e in enumerate(output.get("entities") or []):
        out.append(("entity", f"/entities/{i}", e))
    for i, m in enumerate(output.get("personal_data") or []):
        out.append(("personal_data", f"/personal_data/{i}", m))
    return out


def violations(
    output: dict[str, Any], default_stage: str, versions: dict[str, tuple[str, str]]
) -> list[dict[str, Any]]:
    """PROV-001 violations, as the problem report lists them. `versions` maps stage → (component, version)
    for elements whose provenance does not name them."""
    found = []
    for etype, path, el in elements(output):
        if _ok(el):
            continue
        raw = el.get("provenance")
        prov: dict[str, Any] = raw if isinstance(raw, dict) else {}
        named = str(prov.get("stage"))
        stage = named if named in STAGE_CODES else default_stage
        stage_comp, ver = versions.get(stage, ("unknown", "unknown"))
        comp = prov.get("component") or stage_comp
        if comp == stage_comp and ver != "unknown":
            comp = f"{comp} {ver}"
        el_label, en_label = LABELS[etype]
        name = el.get("name") or el.get("element_id") or el.get("code") or ""
        found.append(
            {
                "rule_id": RULE,
                "stage": STAGE_CODES[stage],
                "component": comp,
                "element_type": etype,
                "element_label": {"el": f"{el_label} «{name}»"[:500], "en": f'{en_label} "{name}"'[:500]},
                "element_path": path,
                "page": None,
                "message": dict(MESSAGE),
            }
        )
    return found
