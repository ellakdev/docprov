# SPDX-License-Identifier: EUPL-1.2
"""Checks on the private realism set. Skipped unless AI4E_PRIVATE_SET points at it.

These tests report counts only; they never print document text or values.
"""

import os
from pathlib import Path

import pytest

pytestmark = pytest.mark.private_set

TYPES = [
    "tax_clearance_certificate",
    "social_security_clearance_certificate",
    "gemi_general_certificate",
    "representation_certificate",
    "solemn_declaration",
    "other",
]


def _root() -> Path:
    return Path(os.environ["AI4E_PRIVATE_SET"])


def test_private_set_is_grouped_by_document_type():
    root = _root()
    found = {t: len(list((root / t).glob("*.pdf"))) for t in TYPES if (root / t).is_dir()}
    assert found and sum(found.values()) > 0


def test_private_set_files_are_pdfs():
    bad = [p for p in _root().rglob("*.pdf") if not p.read_bytes()[:5].startswith(b"%PDF")]
    assert not bad, f"{len(bad)} file(s) are not PDFs"
