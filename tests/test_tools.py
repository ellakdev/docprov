# SPDX-License-Identifier: EUPL-1.2
"""Repository tools: forbidden-identifier search, source registry check, fixture lock."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools"


def run(*args, **kw):
    return subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True, check=False, **kw)


def test_no_real_data_catches_planted_identifier_with_separators(tmp_path):
    planted = "123456789"
    f = tmp_path / "leak.txt"
    f.write_text("value: 123 456 789\n", encoding="utf-8")
    hashes = tmp_path / "h.yaml"
    hashes.write_text("sha256:\n  - " + hashlib.sha256(planted.encode()).hexdigest() + "\n")
    r = run(TOOLS / "check_no_real_data.py", "--paths", f, "--hashes", hashes)
    assert r.returncode == 1
    assert "123" not in r.stdout.split("forbidden identifier:")[-1].split(":")[-1]


def test_no_real_data_catches_multiword_name(tmp_path):
    name = "ΔΟΚΙΜΑΣΤΙΚΟ ΟΝΟΜΑ"
    f = tmp_path / "leak.md"
    f.write_text("Signed by Δοκιμαστικό Όνομα today.\n", encoding="utf-8")
    import unicodedata

    norm = unicodedata.normalize("NFC", "Δοκιμαστικό Όνομα").upper().replace(" ", "")
    hashes = tmp_path / "h.yaml"
    hashes.write_text("sha256:\n  - " + hashlib.sha256(norm.encode()).hexdigest() + "\n")
    assert name
    r = run(TOOLS / "check_no_real_data.py", "--paths", f, "--hashes", hashes)
    assert r.returncode == 1


def test_no_real_data_passes_clean_file(tmp_path):
    f = tmp_path / "ok.txt"
    f.write_text("nothing here 42\n")
    hashes = tmp_path / "h.yaml"
    hashes.write_text("sha256:\n  - " + "0" * 64 + "\n")
    assert run(TOOLS / "check_no_real_data.py", "--paths", f, "--hashes", hashes).returncode == 0


def test_check_sources_rejects_unregistered_and_missing(tmp_path):
    (tmp_path / "a.labels.json").write_text(json.dumps({"id": "a", "source_ids": ["gen-ai4e-fixtures"]}))
    assert run(TOOLS / "check_sources.py", tmp_path).returncode == 0
    (tmp_path / "b.labels.json").write_text(json.dumps({"id": "b"}))
    assert run(TOOLS / "check_sources.py", tmp_path).returncode == 1
    (tmp_path / "b.labels.json").write_text(json.dumps({"id": "b", "source_ids": ["nope"]}))
    assert run(TOOLS / "check_sources.py", tmp_path).returncode == 1


def test_every_registry_entry_has_the_full_format():
    import yaml

    data = yaml.safe_load((REPO / "data" / "sources.yaml").read_text(encoding="utf-8"))
    keys = {
        "id",
        "title",
        "origin",
        "date_obtained",
        "method",
        "licence",
        "personal_data",
        "allowed_uses",
        "storage",
        "retention",
        "owner_role",
    }
    for s in data["sources"]:
        assert keys <= set(s), (s.get("id"), keys - set(s))
        assert s["method"] in ("generated", "downloaded", "private")


def test_fixture_lock_freezes_labels_and_digital_pdfs():
    lock = json.loads((REPO / "fixtures" / "manifest.lock.json").read_text(encoding="utf-8"))
    files = lock["files"]
    assert files and all(k.endswith((".labels.json", "_digital.pdf")) for k in files)
    assert set(lock["splits"].values()) == {"dev", "test"}
