# SPDX-License-Identifier: EUPL-1.2
"""Working document, stage runner, logging and network guard."""

import json
import subprocess
import sys

import pytest

from ai4evidence import logs, runner
from ai4evidence.workdoc import WorkingDocument


@pytest.fixture
def wd(tmp_path):
    path = tmp_path / "wd.json"
    WorkingDocument.new(path, reference_date="2026-12-17", client_reference="C-1")
    art = tmp_path / "artifacts"
    art.mkdir()
    (art / "input").write_bytes(b"%PDF-1.4\n")
    return path, art


def test_new_and_load_round_trip(wd):
    path, _ = wd
    doc = WorkingDocument.load(path)
    assert doc.submission == {"reference_date": "2026-12-17", "client_reference": "C-1"}
    assert doc.layer("source") is None
    doc.merge_layer("source", {"x": 1})
    doc.save()
    assert WorkingDocument.load(path).layer("source") == {"x": 1}


def test_merge_unknown_layer_refused(wd):
    with pytest.raises(KeyError):
        WorkingDocument.load(wd[0]).merge_layer("nonsense", {})


def test_stub_layer_merged(wd):
    path, art = wd
    res = runner.run_stage("stub", path, art, None, stage_args=["--layer", "validation"])
    assert res.exit_code == 0 and res.merged == ["validation"]
    assert "validation" in json.loads(path.read_text())["layers"]


def test_invalid_layer_exit_2_nothing_merged(wd):
    path, art = wd
    before = path.read_text()
    res = runner.run_stage("stub", path, art, None, stage_args=["--layer", "source", "--invalid"])
    assert res.exit_code == 2 and path.read_text() == before


def test_network_blocked_in_stage(wd):
    path, art = wd
    res = runner.run_stage("stub", path, art, None, stage_args=["--layer", "source", "--open-socket"])
    assert res.exit_code == 3


def test_missing_required_flag_is_contract_error(wd):
    path, _ = wd
    r = subprocess.run(
        [sys.executable, "-m", "ai4evidence", "stage", "stub", "--input", str(path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r.returncode == 2


def test_missing_workdoc_is_contract_error(tmp_path):
    (tmp_path / "a").mkdir()
    r = subprocess.run(
        [
            sys.executable,
            "-m",
            "ai4evidence",
            "stage",
            "stub",
            "--input",
            str(tmp_path / "none.json"),
            "--artifacts",
            str(tmp_path / "a"),
            "--output",
            str(tmp_path / "o.json"),
            "--layer",
            "source",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert r.returncode == 2


def test_isolation_check_passes():
    runner.isolation_check()


def test_log_lines_carry_no_free_text(capsys):
    logs.log(
        "stage_end",
        stage="text",
        document_id="0f8fad5b-d9cb-469f-a165-70867728950e",
        code="FILE-CORRUPT",
        exception="Ονοματεπώνυμο Παπαδόπουλος",
        words=12,
        unknown_key="value",
    )
    line = json.loads(capsys.readouterr().err)
    assert line["code"] == "FILE-CORRUPT" and line["words"] == 12
    assert line["exception"] == "<redacted>" and "unknown_key" not in line
