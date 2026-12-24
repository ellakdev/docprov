# SPDX-License-Identifier: EUPL-1.2
"""Release tooling: SBOM completion and reproducible problem reports."""

import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "tools"))

import sbom  # noqa: E402
from ai4evidence import problem  # noqa: E402


def _scan(*names: str) -> dict:
    return {
        "packages": [
            {
                "name": n,
                "SPDXID": f"SPDXRef-{n}",
                "versionInfo": "1",
                "licenseConcluded": "NOASSERTION",
                "licenseDeclared": "NOASSERTION",
                "externalRefs": [{"referenceType": "purl", "referenceLocator": f"pkg:pypi/{n}@1"}],
            }
            for n in names
        ]
    }


def test_sbom_fills_licences_and_lists_models() -> None:
    doc, skipped = sbom.build(_scan("PyYAML", "jsonschema", "pywin32-not-here"), REPO / "models.lock", "0.0.0")
    by = {p["name"]: p for p in doc["packages"]}
    assert doc["spdxVersion"] == "SPDX-2.3"
    assert by["PyYAML"]["licenseDeclared"] == "MIT"
    assert by["grnet-ai4evidence"]["licenseDeclared"] == "EUPL-1.2"
    assert skipped == ["pywin32-not-here"]
    tess = by["tessdata_best"]
    assert tess["licenseDeclared"] == "Apache-2.0" and "code licence" in tess["comment"]
    assert not sbom.problems(doc, {})


def test_sbom_flags_unknown_and_forbidden() -> None:
    doc = {"packages": [{"name": "x", "licenseDeclared": "NOASSERTION"}, {"name": "y", "licenseDeclared": "AGPL-3.0"}]}
    assert len(sbom.problems(doc, {})) == 2
    assert len(sbom.problems(doc, {"x": "documented"})) == 1


def test_problem_reports_carry_no_volatile_fields() -> None:
    ids = {"document_id": "d", "job_id": "j"}
    for p in (problem.failed(ids, "intake", "FILE-CORRUPT"), problem.rejected(ids, [])):
        assert "occurred_at" not in p and "instance" not in p
