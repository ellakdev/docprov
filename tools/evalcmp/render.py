# SPDX-License-Identifier: EUPL-1.2
"""Render the interim evaluation report (Markdown) from the frozen result files. Deterministic: the same
results give the same bytes. Every number and table comes from the results; the prose around them is fixed."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

CAPS = [
    ("L1", "l1_classification", "Λ1", ["accuracy", "macro_f1"]),
    ("L2", "l2_text", "Λ2", ["cer", "wer"]),
    ("L3", "l3_fields", "Λ3", ["f1"]),
    ("L4", "l4_entities", "Λ4", ["f1_strict"]),
    ("L5", "l5_rules", "Λ5", ["correct_gold_input", "correct_pipeline_input"]),
    ("L6", "l6_personal_data", "Λ6", ["recall", "precision"]),
    ("L7", "l7_provenance", "Λ7", ["region_iou_pass_share", "page_correct_share"]),
    ("L8", "l8_mapping", "Λ8", ["field_coverage", "decided_share"]),
]
EXTRA_KEYS = {"field": "Field", "entity_type": "Entity type", "category": "Category", "rule_id": "Rule"}
STRATA = ("language", "level", "text_source", "layout")
COUNT_METRICS = {"missed", "tables_detected"}
# Notes printed under a capability's whole-split results table
TABLE_NOTES = {
    "Λ4": "Note: `normalized_value_accuracy` counts a match as correct when the predicted normalised value or the "
    "predicted printed text equals the label's normalised or printed value (`tools/evalcmp/l4_entities.py`). "
    "A value the recogniser printed correctly but did not normalise therefore still counts as correct.",
}
# Simplifications relative to Π1, one line of justification each
SIMPLIFICATIONS = [
    "Only layout Δ1 is implemented: it runs every stage, so the whole pipeline could be delivered and measured "
    "first; Δ2 is simulated on Δ1's outputs and Δ3 is not built (section 6).",
    "No public documents (level 1): no public set of the five document types was available; the `realism` "
    "stratum stands in for it (section 3).",
    "Text is measured per document, not per page: the glossAPI baseline returns one Markdown file per "
    "document, so a per-page comparison against it is not possible (section 5.2).",
    "No table metric: the synthetic set has no table-structure annotations (cells, spans); table annotation is "
    "part of the annotation work deferred to Π3 (section 5.3).",
    "No consistency rule: the rules engine supports cross-field checks, but the catalogue ships validity and "
    "completeness rules only, since most field templates are still drafts (section 5.5).",
    "Two fields are mapped: only `tax_id` and `legal_name` have a reviewed mapping to Core Business; the "
    "others have no matching property or wait for verified vocabulary versions (section 5.8).",
    "Four field templates are drafts: only the tax clearance template follows a published field list; the "
    "other four are drafted from document layouts and await confirmation.",
]
PLAIN_METRICS = {"region_iou_mean"}


# -- formatting -------------------------------------------------------------------------------------------
def fmt(metric: str, v: Any) -> str:
    if v is None:
        return "–"
    if isinstance(v, bool):
        return "yes" if v else "no"
    if metric in COUNT_METRICS:
        return str(v)
    if "seconds" in metric:
        return f"{float(v):.2f}"
    if metric in PLAIN_METRICS:
        return f"{float(v):.3f}"
    return f"{100 * float(v):.1f}%"


def cell(s: Any) -> str:
    return str(s).replace("|", "\\|").replace("\n", " ")


def table(head: list[str], rows: list[list[Any]]) -> str:
    if not rows:
        return "_No rows._\n"
    out = ["| " + " | ".join(cell(h) for h in head) + " |", "|" + "|".join("---" for _ in head) + "|"]
    out += ["| " + " | ".join(cell(c) for c in r) + " |" for r in rows]
    return "\n".join(out) + "\n"


def is_overall(m: dict[str, Any]) -> bool:
    return all(v == "all" for v in m["stratum"].values()) and not any(k in m for k in EXTRA_KEYS)


def measured(res: dict[str, Any]) -> list[dict[str, Any]]:
    return [c for c in res.get("candidates", []) if c.get("status") == "measured"]


def value(res: dict[str, Any], cand: str, metric: str, **extra: Any) -> tuple[Any, Any]:
    for m in res.get("metrics", []):
        if (
            m["candidate"] == cand
            and m["metric"] == metric
            and all(v == "all" for v in m["stratum"].values())
            and all(m.get(k) == v for k, v in extra.items())
            and not any(k in m for k in EXTRA_KEYS if k not in extra)
        ):
            return m["value"], m["n"]
    return None, None


def vn(res: dict[str, Any], cand: str, metric: str, **extra: Any) -> str:
    v, n = value(res, cand, metric, **extra)
    return "–" if v is None else f"{fmt(metric, v)} (n={n})"


def metric_names(res: dict[str, Any]) -> list[str]:
    seen: list[str] = []
    for m in res.get("metrics", []):
        if is_overall(m) and m["metric"] not in seen:
            seen.append(m["metric"])
    return seen


# -- sections ---------------------------------------------------------------------------------------------
def candidates_table(res: dict[str, Any]) -> str:
    rows = []
    for c in res.get("candidates", []):
        lic = c.get("licences", {})
        status = "measured" if c["status"] == "measured" else f"not measured: {c.get('reason', '')}"
        rows.append(
            [
                f"`{c['id']}`" + (" ✔" if c.get("selected") else ""),
                c["name"],
                c.get("role", ""),
                lic.get("code", ""),
                lic.get("weights", ""),
                c.get("coverage", ""),
                status,
            ]
        )
    return table(
        ["Candidate", "Description", "Role", "Code (SPDX)", "Weights (SPDX)", "Functional coverage", "Status"], rows
    )


def overall_table(res: dict[str, Any]) -> str:
    cands = [c["id"] for c in measured(res)]
    rows = [[m] + [vn(res, c, m) for c in cands] for m in metric_names(res)]
    return table(["Metric"] + [f"`{c}`" for c in cands], rows)


def strata_table(res: dict[str, Any], metrics: list[str]) -> str:
    cands = [c["id"] for c in measured(res)]
    idx: dict[tuple[str, str, str, str], tuple[Any, int]] = {}
    keys: set[tuple[str, str]] = set()
    for m in res.get("metrics", []):
        if any(k in m for k in EXTRA_KEYS) or m["metric"] not in metrics:
            continue
        split = [(k, v) for k, v in m["stratum"].items() if v != "all"]
        if len(split) != 1:
            continue
        k, v = split[0]
        keys.add((k, v))
        idx[(m["candidate"], m["metric"], k, v)] = (m["value"], m["n"])
    rows = []
    for k, v in sorted(keys, key=lambda kv: (STRATA.index(kv[0]) if kv[0] in STRATA else 9, kv[1])):
        for met in metrics:
            r: list[Any] = [k.replace("_", " "), v, met]
            for c in cands:
                x = idx.get((c, met, k, v))
                r.append("–" if x is None or x[0] is None else f"{fmt(met, x[0])} (n={x[1]})")
            rows.append(r)
    note = ""
    na = res.get("strata_not_applicable") or {}
    if na:
        note = "".join(f"\n_{k.replace('_', ' ').capitalize()}: not split. {v}_\n" for k, v in sorted(na.items()))
    return table(["Stratum", "Value", "Metric"] + [f"`{c}`" for c in cands], rows) + note


def extra_table(res: dict[str, Any], key: str, metrics: list[str]) -> str:
    cands = [c["id"] for c in measured(res)]
    vals = sorted({m[key] for m in res.get("metrics", []) if key in m})
    if not vals:
        return ""
    present = [met for met in metrics if any(m["metric"] == met and key in m for m in res["metrics"])]
    rows = []
    for v in vals:
        for met in present:
            r: list[Any] = [v, met] + [vn(res, c, met, **{key: v}) for c in cands]
            if any(x != "–" for x in r[2:]):
                rows.append(r)
    return f"\n**By {EXTRA_KEYS[key].lower()}.**\n\n" + table(
        [EXTRA_KEYS[key], "Metric"] + [f"`{c}`" for c in cands], rows
    )


def not_measured(res: dict[str, Any]) -> str:
    nm = res.get("not_measured_metrics") or []
    if not nm:
        return ""
    return "\n**Metrics not measured.**\n\n" + "".join(f"- `{x['metric']}`: {x['reason']}\n" for x in nm)


def capability_section(res: dict[str, Any], sym: str, primary: list[str], num: int) -> str:
    title = res.get("title", sym)
    parts = [f"### 5.{num} {title}\n"]
    if res.get("unit"):
        parts.append(f"Unit of measurement: {res['unit']}. Split: {res['meta']['dataset']['split']}.\n")
    if res.get("excluded_unreadable"):
        parts.append(
            f"{res['excluded_unreadable']} test documents that intake rejects (corrupt or encrypted files) are "
            "excluded here: they test rejection, not text extraction.\n"
        )
    for k in ("gold", "reference"):
        if res.get(k):
            parts.append(f"{'Gold standard' if k == 'gold' else 'Reference'}: {res[k]}\n")
    if res.get("acceptance_criterion"):
        ac = res["acceptance_criterion"]
        parts.append(
            f"Acceptance criterion: region on the labelled page with IoU ≥ {ac['iou_min']} "
            f"(fixed {ac.get('fixed', 'before measurement')}).\n"
        )
    parts.append("\n**Candidates, coverage and licences.**\n\n" + candidates_table(res))
    if res.get("single_candidate_reason"):
        parts.append(f"\nOnly one candidate: {res['single_candidate_reason']}\n")
    parts.append("\n**Results (whole split).**\n\n" + overall_table(res))
    if sym in TABLE_NOTES:
        parts.append(f"\n{TABLE_NOTES[sym]}")
    parts.append("\n**Results by stratum.**\n\n" + strata_table(res, primary))
    for key in EXTRA_KEYS:
        parts.append(extra_table(res, key, primary + (["normalized_value_accuracy"] if key == "entity_type" else [])))
    parts.append(specials(res))
    parts.append(not_measured(res))
    sel = res.get("selection", {})
    parts.append(
        f"\n**Selection and justification.** Selected: `{sel.get('selected')}`. {sel.get('justification', '')}\n"
    )
    return "\n".join(p for p in parts if p)


def specials(res: dict[str, Any]) -> str:
    out = ""
    cms = res.get("confusion_matrices") or {}
    sel = res.get("selection", {}).get("selected")
    if sel in cms:
        cm = cms[sel]
        cols = sorted({p for row in cm.values() for p in row})
        out += f"\n**Confusion matrix of `{sel}` (rows: expected, columns: predicted).**\n\n" + table(
            ["expected \\ predicted"] + cols, [[e] + [cm[e].get(p, 0) for p in cols] for e in sorted(cm)]
        )
    if res.get("cases"):
        rows = [
            [rid] + [v.get(k, 0) for k in ("positive", "negative", "controlled_positive", "controlled_negative")]
            for rid, v in sorted(res["cases"].items())
        ]
        out += "\n**Cases per rule.**\n\n" + table(
            ["Rule", "Positive", "Negative", "Controlled +", "Controlled −"], rows
        )
    if res.get("status_counts"):
        rows = [[k] + [f"{s}: {n}" for s, n in v.items()] for k, v in res["status_counts"].items()]
        w = max(len(r) for r in rows)
        out += "\n**Mapping status per element (test split).**\n\n" + table(
            ["Element"] + [f"status {i}" for i in range(1, w)], [r + [""] * (w - len(r)) for r in rows]
        )
    if res.get("errors_summary"):
        out += "\n" + str(res["errors_summary"]) + "\n"
    return out


def summary_section(R: dict[str, dict[str, Any]]) -> str:
    rows = []
    for _, name, sym, primary in CAPS:
        res = R[name]
        sel = res["selection"]["selected"]
        c = next(c for c in res["candidates"] if c["id"] == sel)
        others = [x["id"] for x in measured(res) if x["id"] != sel]
        alt = "; ".join(f"`{o}` {fmt(primary[0], value(res, o, primary[0])[0])}" for o in others) or "–"
        rows.append(
            [
                sym,
                res["title"].split(" ", 1)[1],
                f"`{sel}`",
                f"{primary[0]} {fmt(primary[0], value(res, sel, primary[0])[0])}",
                alt,
                f"{c['licences']['code']} / {c['licences']['weights']}",
            ]
        )
    return table(
        ["", "Capability", "Selected", "Main metric", "Alternatives (same metric)", "Licence code / weights"], rows
    )


def layouts_section(res: dict[str, Any]) -> str:
    ga = res["gate_activations"]
    rows = [[g, v["documents"], fmt("share", v["share"])] for g, v in ga.items()]
    gp = res.get("gate_parameters", {})
    return "\n".join(
        [
            "Π1 §3.1 describes three layouts: Δ1 sequential, Δ2 with gates between stages (§3.8) and Δ3 routed. "
            "The shipped pipeline is Δ1. Δ2 is simulated on Δ1's stage outputs and timings, so its quality can "
            "only be equal or lower; what it changes is time per document and how many documents go to human "
            "review early.\n",
            "**Candidates.**\n\n" + candidates_table(res),
            "\n**Gate activations on the test split** (how often each gate fires, as §3.8 asks).\n\n"
            + table(["Gate", "Documents", "Share"], rows),
            f"\nGate parameters: OCR page confidence minimum {gp.get('s1_ocr_confidence_min')}; field thresholds from "
            f"{gp.get('s4')}; types for which Σ3 is not needed: "
            f"{', '.join(gp.get('s3_entity_free_types') or []) or 'none'}.\n",
            "\n**Results.**\n\n" + overall_table(res),
            "\n**By stratum.**\n\n" + strata_table(res, ["seconds_per_document", "field_f1"]),
            f"\n**Selection and justification.** Selected: `{res['selection']['selected']}`. "
            f"{res['selection']['justification']}\n",
        ]
    )


def thresholds_section(th: dict[str, Any]) -> str:
    rule = th["rule"]
    targets = ", ".join(f"{k} {fmt('p', v)}" for k, v in sorted(rule["target_precision"].items()))
    rows = []
    for p in th["proposed"]:
        rows.append(
            [
                p["kind"],
                p["current"],
                fmt("p", p["current_accepted_precision"]),
                fmt("p", p["current_below_threshold_share"]),
                p["value"],
                fmt("p", p["accepted_precision"]),
                fmt("p", p["below_threshold_share"]),
                p["n"],
                ("yes" if p["target_reached"] else "no") + f" ({p.get('basis', '').replace('_', ' ')})",
            ]
        )
    notes = "".join(f"- {n}\n" for n in th.get("notes", []))
    return "\n".join(
        [
            "Π1 §1.3 and §6 leave the threshold values open and require them to be set on the development split "
            f"only (§6.2, §6.5). The sweep uses {len(th['document_ids'])} development documents and never reads the "
            f"test split. Grid: {rule['grid']}. Rule: {rule['choice']}, with at least {rule['min_accepted']} accepted "
            f"elements. Target accepted precision: {targets}. For the document type no value below "
            "`unknown_below` is proposed, since below it the type is `unknown` whatever the threshold. When no "
            "threshold reaches the target, the remaining errors are confident ones and the current value is kept.\n",
            table(
                [
                    "Element kind",
                    "Current",
                    "Accepted precision (current)",
                    "Below threshold (current)",
                    "Proposed",
                    "Accepted precision (proposed)",
                    "Below threshold (proposed)",
                    "n (dev)",
                    "Target reached (basis)",
                ],
                rows,
            ),
            "\n" + notes,
            "For Π2 the values already in `config/thresholds.yaml` apply; the proposed values are examined in Π3. "
            "The target precision per kind is a policy choice (how much below-threshold review is acceptable for "
            "how much accepted precision), not a measurement.\n",
        ]
    )


def real_section(real: dict[str, Any]) -> str:
    if real.get("status") != "run":
        return (
            "The private set of real documents was not available to this run "
            f"(`{real.get('reason', 'not_run')}`); no level-3 figures are reported.\n"
        )
    pt = real["per_type"]
    keys = [
        "files",
        "completed",
        "problem",
        "pages",
        "pages_embedded",
        "pages_ocr",
        "fields_returned",
        "fields_accepted",
        "required_missing",
        "entities",
        "personal_data_marks",
        "elements_without_region",
    ]
    rows = [[t] + [pt[t].get(k, 0) for k in keys] for t in sorted(pt)]
    cls = real["classification"]
    crow = []
    for t in sorted(pt):
        r: list[Any] = [t]
        for cid in sorted(cls):
            c = cls[cid].get(t, {})
            r.append(
                f"{c.get('correct', 0)}/{c.get('n', 0)} (accepted {c.get('accepted', 0)}, "
                f"accepted correct {c.get('accepted_correct', 0)})"
            )
        crow.append(r)
    vrows = [[k] + [f"{s}: {n}" for s, n in v.items()] for k, v in sorted(real.get("validation", {}).items())]
    w = max((len(r) for r in vrows), default=1)
    prows = [[k, v] for k, v in sorted(real.get("problems", {}).items())]
    return "\n".join(
        [
            f"Level 3 is represented by a private set of {real['documents']} real documents: certificates and "
            "declarations of the five types, plus unrelated documents expected as `unknown`. The documents and "
            "every output stay outside the repository; this section reports counts only. There are no labels "
            "for these documents, so only classification (type known from how the set is organised) and pipeline "
            "health are scored. "
            "Synthetic scores overstate quality on real documents; both are reported for that reason.\n",
            "**Pipeline health per expected type.**\n\n"
            + table(["Expected type"] + [k.replace("_", " ") for k in keys], rows),
            "\n**Classification per candidate (correct/total).**\n\n"
            + table(["Expected type"] + [f"`{c}`" for c in sorted(cls)], crow),
            "\n**Validation results.**\n\n"
            + table(["Rule"] + [f"result {i}" for i in range(1, w)], [r + [""] * (w - len(r)) for r in vrows]),
            "\n**Problems returned.**\n\n" + table(["Problem code", "Documents"], prows),
        ]
    )


def licences_section(lic: dict[str, Any]) -> str:
    rows = [
        [c["component"], " ".join(c["capabilities"]), c["licences"]["code"], c["licences"]["weights"], c["source"]]
        for c in lic["components"]
    ]
    ex = [[e["component"], e["licence"], e["reason"]] for e in lic["excluded"]]
    return "\n".join(
        [
            "Every candidate's licences are given in its capability section; this is the full component list, "
            "with code and weights licensed separately. Rules: " + " ".join(lic["rules"]) + "\n",
            table(["Component", "Capabilities", "Code (SPDX)", "Weights (SPDX)", "Source"], rows),
            "\n**Excluded (Annex Β.9 and Β.1).** None of these is a candidate or a dependency.\n\n"
            + table(["Component", "Licence", "Reason"], ex),
        ]
    )


def gamma3_section(R: dict[str, dict[str, Any]]) -> str:
    meta = R["l2_text"]["meta"]
    hw = meta["hardware"]
    ds = meta["dataset"]
    mods = meta["modules"]
    rows = [[k, v.get("version", ""), v.get("revision", ""), v.get("source", "")] for k, v in sorted(mods.items())]
    extra: dict[str, dict[str, Any]] = {}
    for _, name, _, _ in CAPS:
        for k, v in R[name]["meta"]["modules"].items():
            if k not in mods:
                extra[k] = v
    rows += [[k, v.get("version", ""), v.get("revision", ""), v.get("source", "")] for k, v in sorted(extra.items())]
    return "\n".join(
        [
            "Every result file records the dataset version, the configuration digest, the module ids and the "
            "hardware (Γ.3). For this run:\n",
            table(
                ["Item", "Value"],
                [
                    ["synthetic set lock (SHA-256)", f"`{ds['manifest_lock_sha256']}`"],
                    ["configuration digest", f"`{meta['config_digest']}`"],
                    ["reference date", ds["reference_date"]],
                    ["CPU", f"{hw['cpu']} ({hw['cores']} cores)"],
                    ["RAM", f"{hw['ram_gb']} GB"],
                    ["GPU", hw["gpu"]],
                    ["OS", hw["os"]],
                    ["Python (product)", hw["python"]],
                ],
            ),
            "\n" + table(["Module", "Version", "Revision", "Source"], rows),
        ]
    )


def dataset_section(R: dict[str, dict[str, Any]]) -> str:
    comp = R["l1_classification"]["dataset_composition"]
    rows = []
    for key in ("level", "text_source", "language", "document_type"):
        vals = sorted(set(comp["dev"][key]) | set(comp["test"][key]))
        for v in vals:
            rows.append([key.replace("_", " "), v, comp["dev"][key].get(v, 0), comp["test"][key].get(v, 0)])
    rows.append(["total", "", comp["dev"]["documents"], comp["test"]["documents"]])
    return "\n".join(
        [
            "Annex Γ.1 defines three levels. **Level 1 (public documents) is not assembled**: no public set of the "
            "five document types was provided. In its place, the synthetic set contains a `realism` stratum whose "
            "layouts are modelled on the structure of public and real documents (labels, field order, wording; "
            "never values); it is reported as a separate stratum. **Level 2 (synthetic)** is the project's generated "
            "set: `synthetic-core` (the five types, Greek and English, digital and scanned), `synthetic-edge` "
            "(rotations, low resolution, images, mixed and multi-page documents), `synthetic-reference` (the four "
            "reference cases) and `unrelated` documents expected as `unknown`. **Level 3 (real documents)** is outside "
            "the scope of Π2; a small private set is used for counts only (section 8).\n",
            f"The set is frozen by its lock file and split into development and test documents before any "
            f"measurement; {comp['invalid_excluded']} deliberately invalid files are excluded from scoring (they test "
            "rejection, not extraction). Models and thresholds are fitted on the development split only; every "
            "comparison is reported on the test split.\n",
            table(["Dimension", "Value", "Development", "Test"], rows),
            "\nLabels give, per field, the printed value, the normalised value, the page and the box, and whether it "
            "is personal data. They do not give page transcriptions, table cells or free-text entity spans; the "
            "text reference and the entity gold standard are derived as described per capability.\n",
        ]
    )


def render_text(R: dict[str, dict[str, Any]]) -> str:
    th, lay, lic, real = R["thresholds"], R["layouts"], R["licences"], R["real_set"]
    quick = any(R[n]["meta"]["dataset"].get("quick") for _, n, _, _ in CAPS)
    parts = [
        # REUSE-IgnoreStart
        "<!-- SPDX-License-Identifier: CC-BY-4.0 -->",
        # REUSE-IgnoreEnd
        "<!-- Generated by `make eval-report` from docs/evaluation/results/*.json. Do not edit by hand. -->\n",
        "# AI4Evidence: interim evaluation and validation report (Π2)\n",
        "Pilot 7 of Govtech4all. Interim report on the comparative evaluation of open-source components for "
        "capabilities Λ1–Λ8, with the selection of the components used in the software of Π2."
        + (" **Quick run: a few documents per group; figures are not representative.**" if quick else "")
        + "\n",
        "## 1. Summary\n",
        "For each capability, candidate open-source components or approaches were compared on functional "
        "coverage, measured performance on the frozen synthetic test split and licence (SPDX), against glossAPI "
        "where it offers a reusable component. One candidate is selected per capability, with its justification "
        "in section 5.\n",
        "### 1.1 Selection and justification per capability\n",
        summary_section(R),
        f"\nLayouts: `{lay['selection']['selected']}` is kept (section 6). Thresholds: proposed values for every "
        "element kind are derived from the development split (section 7). Real documents: section 8.\n",
        "## 2. Scope and status quo\n",
        "This report measures the status quo. The evaluation method, metrics, candidates and layouts come from "
        "Π1; the final evaluation follows in Π3. The components measured are those of the software delivered "
        "in Π2, at the version recorded in section 4.3.\n",
        "### 2.1 Simplifications relative to Π1\n",
        "".join(f"- {x}\n" for x in SIMPLIFICATIONS),
        "Out of scope here and deferred: human annotation (guidelines, annotation tool, double annotation and "
        "agreement) is deferred to Π3, so every gold standard in this report is derived from the generator's "
        "labels. Λ8 mapping correctness is deferred until the contracting authority provides the reference "
        "mapping table; only Λ8 coverage is measured. GPU timings are not measured: the work runs on CPU only, "
        "so every time in this report is CPU time on the hardware in section 4.3.\n",
        "## 3. Dataset\n",
        dataset_section(R),
        "## 4. Method\n",
        "### 4.1 Metrics and strata\n",
        "Metrics follow Annex Γ.2 per capability; each section names its unit. Every metric is reported on the "
        "whole test split and split by language, level (`synthetic-core`, `synthetic-edge`, "
        "`synthetic-reference`, `realism`), text source (`digital`, `scanned`, `image`) and layout; where a split "
        "does not apply the section says why. Each figure carries its count n. Rates are micro-averaged over the "
        "unit named in the section.\n",
        "### 4.2 Candidates and runs\n",
        "Candidates are those of Annex Β plus glossAPI as the baseline for text extraction. Each candidate runs "
        "on the same documents and, from Λ3 on, the same Σ1 text, so differences come from the candidate. "
        "Candidates that need libraries incompatible with the product environment run in a separate, pinned "
        "candidate environment (`tools/evalcmp/requirements-candidates.txt`). A candidate that would not install "
        "or run is listed as not measured, with the reason. Models are pinned by revision.\n",
        "### 4.3 Recorded configuration (Γ.3)\n",
        gamma3_section(R),
        "## 5. Results per capability\n",
    ]
    for i, (_, name, sym, primary) in enumerate(CAPS, start=1):
        parts.append(capability_section(R[name], sym, primary, i))
    parts += [
        "## 6. Layouts\n",
        layouts_section(lay),
        "## 7. Thresholds\n",
        thresholds_section(th),
        "## 8. Real documents\n",
        real_section(real),
        "## 9. Licences\n",
        licences_section(lic),
        "## 10. Limitations and deferred items\n",
        limitations(R),
        "## 11. Reproduction\n",
        reproduction(),
    ]
    return "\n".join(parts).rstrip() + "\n"


def limitations(R: dict[str, dict[str, Any]]) -> str:
    items = [
        "Synthetic data. Every test-split figure comes from generated documents whose layouts the shipped "
        "components were built against; scores overstate quality on real documents. The real-document counts "
        "in section 8 are the only check outside the generator.",
        "Level 1 (public documents) is not assembled; the `realism` stratum stands in for it and is small.",
        "Gold standards are derived from generator labels: the Λ2 reference is the text layer of each scanned "
        "document's digital twin; Λ4 and Λ6 gold covers labelled template fields only, so correct detections "
        "of unlabelled values count as errors and precision is a lower bound.",
        "Human annotation (guidelines, tool, double annotation and agreement) is deferred to Π3, together with "
        "table-structure annotation for Λ3 cell metrics.",
        "Λ8 mapping correctness is deferred until the reference mapping table is provided; only coverage is measured.",
        "GPU timings are not measured (CPU only). Times were measured with several documents processed in "
        "parallel on a 4-core machine, so absolute seconds are higher than on an idle machine; candidates are "
        "comparable with each other.",
        "Layout Δ2 is simulated on Δ1 outputs; Δ3 is not built (section 6).",
        "Proposed thresholds are not applied: for Π2 the values in `config/thresholds.yaml` apply, and the "
        "proposals are examined in Π3. Final measurements with human-annotated data follow in Π3.",
    ]
    nm = []
    for _, name, sym, _ in CAPS:
        for c in R[name]["candidates"]:
            if c["status"] != "measured":
                nm.append(f"{sym} `{c['id']}`: {c.get('reason', '')}")
    out = "".join(f"- {x}\n" for x in items)
    if nm:
        out += "\nCandidates not measured:\n\n" + "".join(f"- {x}\n" for x in nm)
    return out


def reproduction() -> str:
    return "\n".join(
        [
            "From a checkout of the repository, with the product environment installed (`make sync`, `make models`):\n",
            "```sh",
            "make eval-env          # candidate environment (Python 3.14) and pinned candidate models",
            "make eval-compare      # all comparisons → reports/eval-compare/*.json",
            "make eval-report       # freeze them in docs/evaluation/results/ and render this report",
            "make eval-report-pdf   # PDF export → reports/eval-compare/interim-report.pdf",
            "```\n",
            "`make eval-compare EVALCMP_ARGS=--quick` runs a few documents per group in minutes. "
            '`EVALCMP_ARGS="--only l2_text,l3_fields"` runs selected capabilities. The real-document counts need '
            "`AI4E_PRIVATE_SET` pointing at the private set; without it that section reports that it was not run. "
            "Intermediate results are cached under `build/cache/evalcmp/`, keyed by input, code and configuration, "
            "so a repeated run only recomputes what changed.\n",
        ]
    )


def load(results: Path) -> dict[str, dict[str, Any]]:
    names = [n for _, n, _, _ in CAPS] + ["layouts", "thresholds", "licences", "real_set"]
    return {n: json.loads((results / f"{n}.json").read_text(encoding="utf-8")) for n in names}


def render(results: Path, out: Path) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_text(load(results)), encoding="utf-8")
