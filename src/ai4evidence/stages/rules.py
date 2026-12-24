# SPDX-License-Identifier: EUPL-1.2
"""Rules stage → layer `validation`.

Rules come from the stage config (`rules:` inline or `rules_file:`) and are validated against
`schemas/rules.schema.json` before the working document is read; an unknown check type exits 2.
Checks form a closed set: required, pattern, check_digit, date_order, date_within, equals.
A missing or below-threshold input makes a validity or consistency rule `inconclusive`; a completeness
rule fails when an input is missing. Messages never repeat a value.
"""

import datetime as dt
import json
import re
from pathlib import Path
from typing import Any

import jsonschema
from stdnum import iban as std_iban
from stdnum.gr import amka as std_amka
from stdnum.gr import vat as std_vat

from ai4evidence import __version__, paths
from ai4evidence.stagekit import Context, ContractError
from ai4evidence.textview import config_dir, load_yaml

STAGE = "rules"
REQUIRES = ("classification", "fields_tables")
COMPONENT = "rules"
CHECK_DIGITS = {"AFM": std_vat.is_valid, "AMKA": std_amka.is_valid, "IBAN": std_iban.is_valid}


def load_rules(config: dict[str, Any], cfg_path: Path | None) -> dict[str, Any]:
    if "rules" in config:
        data = {"rules": config["rules"], **({"version": config["version"]} if "version" in config else {})}
    else:
        data = load_yaml(config_dir(cfg_path) / config.get("rules_file", "rules.yaml"))
    schema = json.loads((paths.schemas_dir() / "rules.schema.json").read_text(encoding="utf-8"))
    try:
        jsonschema.Draft202012Validator(schema).validate(data)
    except jsonschema.ValidationError:
        raise ContractError("RULES-INVALID") from None
    return data


def check_config(config: dict[str, Any], cfg_path: Path | None) -> None:
    try:
        load_rules(config, cfg_path)
    except OSError:
        raise ContractError("RULES-MISSING") from None


def _date(v: Any) -> dt.date | None:
    try:
        return dt.date.fromisoformat(str(v))
    except ValueError:
        return None


def evaluate(
    rule: dict[str, Any], doc_type: str, fields: dict[str, dict[str, Any]], required: list[str], ref: dt.date
) -> tuple[str, list[str]]:
    if doc_type not in rule["applies_to"]:
        return "not_applicable", []
    names: list[str] = []
    for n in rule["inputs"]:
        names += required if n == "*required" else [n]
    present = [fields[n] for n in names if n in fields and fields[n].get("value") is not None]
    refs = [fields[n]["element_id"] for n in names if n in fields]
    missing = len(present) < len(names)
    low = any(f.get("status") == "below_threshold" for f in present)
    check = rule["check"]
    if check["type"] == "required" or rule["kind"] == "completeness":
        if missing:
            return "fail", refs
        if low:
            return "inconclusive", refs
        if check["type"] == "required":
            return "pass", refs
    elif missing or low:
        return "inconclusive", refs
    values = [f.get("normalized_value", f.get("value")) for f in present]
    t = check["type"]
    if t == "pattern":
        ok = all(re.fullmatch(check["regex"], str(v)) for v in values)
    elif t == "check_digit":
        ok = all(CHECK_DIGITS[check["scheme"]](str(v)) for v in values)
    elif t in ("date_order", "date_within"):
        dates = [_date(v) for v in values]
        if any(d is None for d in dates):
            return "inconclusive", refs
        ds = [d for d in dates if d is not None]
        if t == "date_order":
            pairs = list(zip(ds, ds[1:], strict=False))
            ok = all((a < b) if check.get("strict") else (a <= b) for a, b in pairs)
        else:
            lo, hi = check.get("min_days"), check.get("max_days")
            ok = all((lo is None or (d - ref).days >= lo) and (hi is None or (d - ref).days <= hi) for d in ds)
    elif t == "equals":
        target = check.get("value", values[0] if values else None)
        ok = all(str(v) == str(target) for v in values)
    else:  # unreachable: the schema closes the set
        return "error", refs
    return ("pass" if ok else "fail"), refs


def run(ctx: Context) -> dict[str, Any]:
    rules = load_rules(ctx.config, ctx.config_path)["rules"]
    doc_type = ctx.layer("classification")["code"]
    fields = {f["name"]: f for f in ctx.layer("fields_tables")["fields"]}
    required = [n for n, f in fields.items() if f.get("required")]
    ref_s = (ctx.wd.submission or {}).get("reference_date") or dt.date.today().isoformat()
    ref = dt.date.fromisoformat(ref_s)
    results = []
    for rule in rules:
        try:
            result, refs = evaluate(rule, doc_type, fields, required, ref)
        except Exception:  # a broken rule is reported, not fatal
            result, refs = "error", []
        r: dict[str, Any] = {
            "rule_id": rule["rule_id"],
            "rule_version": rule["version"],
            "kind": rule["kind"],
            "result": result,
            "severity": rule["severity"],
            "element_refs": refs,
        }
        if result == "fail" and rule.get("message"):
            r["message"] = rule["message"]
        results.append(r)
    return {
        "reference_date": ref.isoformat(),
        "results": results,
        "meta": {"stage": STAGE, "component": COMPONENT, "version": __version__},
    }
