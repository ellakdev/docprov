# SPDX-License-Identifier: EUPL-1.2
"""Unit tests for personal data, rules and vocabulary mapping on hand-made layers."""

import datetime as dt
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from ai4evidence import paths
from ai4evidence.stagekit import ContractError
from ai4evidence.stages import mapping as mapping_stage
from ai4evidence.stages import personal_data as personal_data_stage
from ai4evidence.stages import rules as rules_stage

CFG = paths.config_dir() / "stages"
BOX = {"page": 1, "bbox": [10.0, 10.0, 50.0, 20.0]}


def fld(
    name: str,
    value: Any,
    *,
    conf: float = 0.9,
    status: str = "accepted",
    refs: list[str] | None = None,
    required: bool = False,
) -> dict[str, Any]:
    f: dict[str, Any] = {
        "element_id": "f-" + name.replace(".", "-").replace("_", "-"),
        "name": name,
        "value_type": "string",
        "value": value,
        "normalized_value": value,
        "required": required,
        "provenance": {"stage": "fields", "component": "t", "regions": [BOX]},
    }
    if value is not None:
        f.update(confidence=conf, status=status)
    if refs:
        f["entity_refs"] = refs
    return f


def ent(eid: str, etype: str, scheme: str | None = None, conf: float = 0.9) -> dict[str, Any]:
    e: dict[str, Any] = {
        "element_id": eid,
        "type": etype,
        "text": "x",
        "confidence": conf,
        "status": "accepted",
        "provenance": {"stage": "entities", "component": "rules", "regions": [BOX]},
    }
    if scheme:
        e["scheme"] = scheme
    return e


class Ctx(SimpleNamespace):
    def layer(self, name: str) -> Any:
        return self.layers.get(name)


def ctx(stage: str, layers: dict[str, Any], config: dict[str, Any] | None = None, ref: str = "2026-12-17") -> Ctx:
    import yaml

    path = CFG / f"{stage}.yaml"
    cfg = config if config is not None else yaml.safe_load(path.read_text(encoding="utf-8"))
    return Ctx(layers=layers, config=cfg, config_path=path, wd=SimpleNamespace(submission={"reference_date": ref}))


TEXT = {"pages": [{"page": 1, "width": 595.0, "height": 842.0, "text": "", "words": [], "lines": []}]}


def test_personal_data_person_context_marks_and_company_afm_not() -> None:
    layers = {
        "text": TEXT,
        "entities": {
            "entities": [
                ent("e-1", "IDENTIFIER", "AFM"),
                ent("e-2", "IDENTIFIER", "AFM"),
                ent("e-3", "IDENTIFIER", "AMKA", conf=0.3),
                ent("e-4", "PERSON"),
            ]
        },
        "fields_tables": {
            "fields": [
                fld("declarant.tax_id", "123", refs=["e-1"]),
                fld("tax_id", "456", refs=["e-2"]),
                fld("declarant.first_name", "N", refs=["e-4"]),
            ]
        },
    }
    out = personal_data_stage.run(ctx("personal_data", layers))
    by_cat = {m["category"]: m for m in out["marks"]}
    assert set(by_cat) == {"tax_identifier", "name", "social_security_number"}
    assert by_cat["tax_identifier"]["targets"] == ["f-declarant-tax-id", "e-1"]
    assert all("e-2" not in m["targets"] for m in out["marks"])
    assert by_cat["social_security_number"]["status"] == "below_threshold"  # low confidence stays a mark
    assert by_cat["name"]["targets"] == ["f-declarant-first-name", "e-4"]  # PERSON entity not marked twice


def test_personal_data_free_text_email_marks_words() -> None:
    text = {
        "pages": [
            {
                "page": 1,
                "width": 595.0,
                "height": 842.0,
                "text": "mail a.b@example.org",
                "words": [
                    {"id": "w1-1", "text": "mail", "bbox": [1, 1, 5, 5], "span": {"start": 0, "end": 4}},
                    {"id": "w1-2", "text": "a.b@example.org", "bbox": [6, 1, 30, 5], "span": {"start": 5, "end": 20}},
                ],
                "lines": [],
            }
        ]
    }
    out = personal_data_stage.run(
        ctx("personal_data", {"text": text, "entities": {"entities": []}, "fields_tables": {"fields": []}})
    )
    assert [(m["category"], m["targets"]) for m in out["marks"]] == [("contact", ["w1-2"])]
    assert "example" not in str(out)


def rules_layers(doc_type: str = "tax_clearance_certificate", **over: dict[str, Any]) -> dict[str, Any]:
    fields = {
        "tax_id": fld("tax_id", "773955035", required=True),
        "valid_until": fld("valid_until", "2027-01-31", required=True),
        "legal_name": fld("legal_name", "X", required=True),
    }
    fields.update(over)
    return {"classification": {"code": doc_type}, "fields_tables": {"fields": list(fields.values())}}


def results(layers: dict[str, Any], ref: str = "2026-12-17") -> dict[str, str]:
    out = rules_stage.run(ctx("rules", layers, ref=ref))
    return {r["rule_id"]: r["result"] for r in out["results"]}


def test_rules_passes_fails_inconclusive() -> None:
    assert set(results(rules_layers()).values()) == {"pass"}
    assert results(rules_layers(tax_id=fld("tax_id", "773955036", required=True)))["R-AFM-CHECKDIGIT"] == "fail"
    low = fld("valid_until", "2027-01-31", conf=0.1, status="below_threshold", required=True)
    assert results(rules_layers(valid_until=low))["R-CERT-VALID-ON-REFDATE"] == "inconclusive"
    assert results(rules_layers(), ref="2027-02-01")["R-CERT-VALID-ON-REFDATE"] == "fail"
    assert results(rules_layers(), ref="2027-01-31")["R-CERT-VALID-ON-REFDATE"] == "pass"
    missing = results(rules_layers(legal_name=fld("legal_name", None, required=True)))
    assert missing["R-REQUIRED-FIELDS"] == "fail"
    assert results(rules_layers("solemn_declaration"))["R-AFM-CHECKDIGIT"] == "not_applicable"


@pytest.mark.parametrize(
    ("check", "values", "want"),
    [
        ({"type": "pattern", "regex": r"\d{9}"}, ["123456789"], "pass"),
        ({"type": "date_order"}, ["2026-01-01", "2026-02-01"], "pass"),
        ({"type": "date_order", "strict": True}, ["2026-02-01", "2026-02-01"], "fail"),
        ({"type": "date_within", "min_days": -30, "max_days": 0}, ["2026-12-01"], "pass"),
        ({"type": "equals"}, ["a", "a"], "pass"),
        ({"type": "equals", "value": "b"}, ["a"], "fail"),
    ],
)
def test_rules_check_types(check: dict[str, Any], values: list[str], want: str) -> None:
    fields = {f"x{i}": fld(f"x{i}", v) for i, v in enumerate(values)}
    rule = {
        "rule_id": "R-T",
        "version": "1",
        "kind": "consistency",
        "applies_to": ["t"],
        "inputs": list(fields),
        "check": check,
        "severity": "warning",
    }
    assert rules_stage.evaluate(rule, "t", fields, [], dt.date(2026, 12, 17))[0] == want


def test_rules_unknown_check_refused() -> None:
    bad = {
        "rules": [
            {
                "rule_id": "R-X",
                "version": "1",
                "kind": "validity",
                "applies_to": ["t"],
                "inputs": ["a"],
                "check": {"type": "frobnicate"},
                "severity": "error",
            }
        ]
    }
    with pytest.raises(ContractError):
        rules_stage.check_config(bad, Path("/nonexistent/rules.yaml"))
    rules_stage.check_config({"rules_file": "rules.yaml"}, CFG / "rules.yaml")  # bundled rules are valid


def test_mapping_statuses_and_reasons() -> None:
    layers = {
        "classification": {"code": "tax_clearance_certificate"},
        "entities": {"entities": [ent("e-1", "DATE"), ent("e-2", "PERSON")]},
        "fields_tables": {
            "fields": [
                fld("tax_id", "1"),
                fld("legal_name", "X"),
                fld("issue_date", "d"),
                fld("valid_until", "d"),
                fld("purpose", "p"),
            ]
        },
    }
    out = mapping_stage.run(ctx("mapping", layers))
    st = {e.get("name", e["element_ref"]): e["standard_mapping"] for e in out["elements"]}
    assert st["tax_id"]["mappings"][0]["vocabulary_version"] == "2.2.0"
    assert st["legal_name"]["mappings"][0]["match_type"] == "exactMatch"
    assert st["issue_date"]["status"] == "no_match" and st["purpose"]["status"] == "pending"
    assert st["e-1"]["status"] == "not_applicable" and st["e-2"]["status"] == "pending"
    assert all(m["status"] == "mapped" or m.get("reason") for m in st.values())
    assert out["document_type"]["status"] == "pending"


def test_mapping_entries_have_only_known_keys() -> None:
    """An unquoted comma in a flow mapping splits a reason into a stray key; every entry must parse whole."""
    import yaml

    table = yaml.safe_load((paths.config_dir() / "mapping.yaml").read_text(encoding="utf-8"))
    for section in ("document_types", "fields", "entities"):
        for name, entry in table[section].items():
            assert set(entry) <= {"status", "mappings", "reason"}, (section, name)


def test_sssom_rows_match_mapping_refs() -> None:
    import yaml

    table = yaml.safe_load((paths.config_dir() / "mapping.yaml").read_text(encoding="utf-8"))
    refs = {m["mapping_ref"] for f in table["fields"].values() for m in f.get("mappings", [])}
    rows = [
        ln.split("\t")
        for ln in (paths.config_dir() / "mapping.sssom.tsv").read_text(encoding="utf-8").splitlines()
        if ln and not ln.startswith("#")
    ]
    header, body = rows[0], rows[1:]
    assert header[0] == "mapping_id" and {r[0] for r in body} == refs
