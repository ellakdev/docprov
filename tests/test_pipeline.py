# SPDX-License-Identifier: EUPL-1.2
"""Unit tests for the orchestrator's layout check, config digest, provenance rule and problem reports."""

import json
import shutil
import uuid
from pathlib import Path

import pytest
import yaml

from ai4evidence import orchestrator, paths, problem, provenance, schemas
from ai4evidence.normalize import parse_repaired_date
from ai4evidence.thresholds import Thresholds

PROBLEM_SCHEMA = "ai4evidence-problem.schema.0.1.0.json"


def layout(tmp: Path, stages: list[dict]) -> Path:
    p = tmp / "pipeline.yaml"
    p.write_text(yaml.safe_dump({"arrangement": "sequential", "stages": stages}), encoding="utf-8")
    return p


def test_bundled_layout_order() -> None:
    arrangement, order = orchestrator.load_layout(paths.config_dir() / "pipeline.yaml")
    assert arrangement == "sequential"
    assert order == [
        "intake",
        "text",
        "classification",
        "entities",
        "fields",
        "personal_data",
        "rules",
        "mapping",
        "assembly",
    ]


@pytest.mark.parametrize(
    "stages",
    [
        [
            {"id": "intake"},
            {"id": "classification", "after": ["intake"]},
        ],  # classification needs `text`, nobody makes it
        [{"id": "intake"}, {"id": "text", "after": ["intake"]}, {"id": "ocr", "after": ["text"]}],  # unknown stage
        [{"id": "intake", "after": ["text"]}, {"id": "text", "after": ["intake"]}],  # cycle
        [
            {"id": "intake"},
            {"id": "text", "after": ["intake"]},
            {"id": "classification", "after": ["text"]},
            {"id": "fields", "after": ["classification"]},
        ],
    ],
)
def test_layout_refused(tmp_path: Path, stages: list[dict]) -> None:
    with pytest.raises(orchestrator.LayoutError):
        orchestrator.load_layout(layout(tmp_path, stages))


def test_run_refuses_bad_layout_with_exit_6(tmp_path: Path) -> None:
    cfg = tmp_path / "config"
    shutil.copytree(paths.config_dir(), cfg)
    layout(cfg, [{"id": "intake"}, {"id": "classification", "after": ["intake"]}])
    src = tmp_path / "in.pdf"
    src.write_bytes(b"%PDF-1.4\n")
    assert orchestrator.run(str(src), str(tmp_path / "out"), config=str(cfg)) == 6
    assert not (tmp_path / "out").exists()


def test_config_digest_changes_with_any_value(tmp_path: Path) -> None:
    cfg = tmp_path / "config"
    shutil.copytree(paths.config_dir(), cfg)
    before = orchestrator.config_digest(cfg)
    assert orchestrator.config_digest(cfg) == before
    p = cfg / "stages" / "entities.yaml"
    p.write_text(p.read_text(encoding="utf-8").replace("date: 0.95", "date: 0.94"), encoding="utf-8")
    assert orchestrator.config_digest(cfg) != before


def test_missing_threshold_sections() -> None:
    assert Thresholds.load(paths.config_dir()).missing() == []
    assert Thresholds({"entities": {}, "fields": {}, "tables": {}}).missing() == ["document_type", "personal_data"]


def ids() -> dict:
    return {
        "document_id": str(uuid.uuid4()),
        "job_id": str(uuid.uuid4()),
        "digest": {"algorithm": "sha256", "value": "0" * 64},
        "config_digest": "sha256:" + "0" * 64,
    }


def test_provenance_violation_rejects() -> None:
    region = {"page": 1, "bbox": [1.0, 1.0, 2.0, 2.0]}
    out = {
        "fields": [
            {
                "element_id": "f-a",
                "name": "a",
                "provenance": {"stage": "fields", "component": "template", "regions": [region]},
            },
            {
                "element_id": "f-b",
                "name": "b",
                "provenance": {"stage": "fields", "component": "template", "regions": []},
            },
        ],
        "entities": [
            {
                "element_id": "e-1",
                "provenance": {
                    "stage": "entities",
                    "component": "rules",
                    "regions": [{"page": 1, "bbox": [5.0, 5.0, 5.0, 9.0]}],
                },
            }
        ],
        "tables": [
            {
                "element_id": "t-1",
                "provenance": {"stage": "fields", "component": "x", "regions": [region]},
                "cells": [{"element_id": "t-1-c0-0"}],
            }
        ],
    }
    out["tables"][0]["cells"].append({"element_id": "t-1-c0-1", "provenance": {"component": "docling", "regions": []}})
    bad = provenance.violations(out, "assembly", {"fields": ("template", "0.2.0"), "entities": ("rules", "0.2.0")})
    assert [v["element_path"] for v in bad] == ["/fields/1", "/tables/0/cells/0", "/tables/0/cells/1", "/entities/0"]
    assert [v["stage"] for v in bad] == ["S4", "S8", "S8", "S3"]
    # the stage component comes with its version; another component named by the element comes without one
    assert [v["component"] for v in bad] == ["template 0.2.0", "unknown", "docling", "rules 0.2.0"]
    assert bad[0]["message"]["el"] and bad[0]["message"]["en"]
    doc = problem.rejected(ids(), bad)
    assert not schemas.validate_file(PROBLEM_SCHEMA, doc)
    assert doc["status"] == 422 and doc["outcome"] == "rejected"


@pytest.mark.parametrize("code", ["FILE-CORRUPT", "FILE-ENCRYPTED", "STAGE-ERROR", "SOMETHING-ELSE"])
def test_failure_problem_validates(code: str) -> None:
    doc = problem.failed(ids(), "intake", code)
    assert not schemas.validate_file(PROBLEM_SCHEMA, doc)
    assert doc["failure"]["reason_code"] in problem.FAILURE_MESSAGES and doc["failure"]["stage"] == "S0"


@pytest.mark.parametrize(
    ("text", "iso"),
    [("0702/2027", "2027-02-07"), ("07/022027", "2027-02-07"), ("4174/2013", None), ("07/02/2027", None)],
)
def test_repaired_date(text: str, iso: str | None) -> None:
    assert parse_repaired_date(text) == iso


def test_output_pages_carry_text_source() -> None:
    """Every output page says where its text came from: the page's own text layer or OCR (Π1 Annex A)."""
    from ai4evidence.stages.assembly import output_pages

    src = [{"page": 1, "width": 595.0, "height": 842.0}, {"page": 2, "width": 595.0, "height": 842.0}]
    text = [
        {"page": 1, "text_source": "embedded", "language": None, "quality": {}, "ocr_confidence": None},
        {"page": 2, "text_source": "ocr", "language": "el", "quality": {"chars": 9}, "ocr_confidence": 0.91},
    ]
    pages = output_pages(src, text)
    assert [p["text_source"] for p in pages] == ["text_layer", "ocr"]
    assert pages[0] == {"number": 1, "width": 595.0, "height": 842.0, "text_source": "text_layer"}
    assert pages[1]["language"] == "el" and pages[1]["quality"] == {"chars": 9, "ocr_mean_word_confidence": 0.91}

    schema = json.loads((paths.schemas_dir() / "ai4evidence-output.schema.0.2.0.json").read_text(encoding="utf-8"))
    page_schema = schema["properties"]["document"]["properties"]["pages"]["items"]
    assert page_schema["required"] == ["number", "text_source"]
    assert page_schema["properties"]["text_source"]["enum"] == ["text_layer", "ocr", "mixed"]


def test_to_output_converts_working_names() -> None:
    """The output has stage codes, D1, a list of model revisions and rule messages as text."""
    from ai4evidence.stages.assembly import to_output

    def el(stage: str) -> dict:
        return {"provenance": {"stage": stage, "component": "x", "regions": []}}

    doc = {
        "processing": {
            "arrangement": "sequential",
            "components": [{"stage": "text", "model_revisions": {"m2": "r2", "m1": "r1"}}, {"stage": "assembly"}],
            "stage_runs": [{"stage": "intake", "outcome": "executed"}],
        },
        "document_type": el("classification"),
        "fields": [{**el("fields"), "required": True, "currency": "EUR"}],
        "entities": [{**el("entities"), "currency": "EUR"}],
        "personal_data": [el("personal_data")],
        "tables": [{**el("fields"), "cells": [el("fields")]}],
        "validation": [{"rule_id": "R-A", "message": {"el": "Μήνυμα", "en": "Message"}}, {"rule_id": "R-B"}],
    }
    before = json.dumps(doc)
    out = to_output(doc)
    assert json.dumps(doc) == before
    proc = out["processing"]
    assert proc["arrangement"] == "D1"
    assert proc["components"][0] == {
        "stage": "S1",
        "model_revisions": [{"model": "m1", "revision": "r1"}, {"model": "m2", "revision": "r2"}],
    }
    assert proc["stage_runs"][0]["stage"] == "S0"
    assert set(out["fields"][0]) == set(out["entities"][0]) == {"provenance"}
    table = out["tables"][0]
    marked = [
        out["document_type"],
        out["entities"][0],
        out["fields"][0],
        out["personal_data"][0],
        table,
        table["cells"][0],
    ]
    assert [e["provenance"]["stage"] for e in marked] == ["S2", "S3", "S4", "S5", "S4", "S4"]
    assert out["validation"] == [{"rule_id": "R-A", "message": "Μήνυμα"}, {"rule_id": "R-B"}]
