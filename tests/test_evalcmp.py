# SPDX-License-Identifier: EUPL-1.2
"""Comparative evaluation harness (tools/evalcmp): metric helpers, gates, threshold rule, rendering."""

import random
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from tools.evalcmp import common as C  # noqa: E402
from tools.evalcmp import l2_text as L2  # noqa: E402
from tools.evalcmp import layouts, render, thresholds  # noqa: E402


def _dp(a, b):
    prev = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        cur = [i]
        for j, y in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x != y)))
        prev = cur
    return prev[-1]


def test_levenshtein_matches_dynamic_programming():
    rnd = random.Random(0)
    alphabet = "αβγδεabc 12"
    for _ in range(300):
        a = "".join(rnd.choice(alphabet) for _ in range(rnd.randint(0, 90)))
        b = "".join(rnd.choice(alphabet) for _ in range(rnd.randint(0, 90)))
        assert C.levenshtein(a, b) == _dp(a, b)
        assert C.levenshtein(a.split(), b.split()) == _dp(a.split(), b.split())


def test_box_and_ratio_helpers():
    assert C.iou([0, 0, 10, 10], [0, 0, 10, 10]) == 1.0
    assert C.iou([0, 0, 10, 10], [20, 20, 30, 30]) == 0.0
    assert abs(C.iou([0, 0, 10, 10], [5, 0, 15, 10]) - 1 / 3) < 1e-9
    assert C.overlaps([0, 0, 10, 10], [9, 9, 12, 12]) and not C.overlaps([0, 0, 1, 1], [2, 2, 3, 3])
    assert C.ratio(1, 0) is None and C.ratio(1, 4) == 0.25
    assert C.norm_value("  ΑΦΜ   123 ") == "αφμ 123" and C.norm_value(None) is None


def test_text_scores_ignore_markup_and_whitespace():
    s = L2.scores("## Τίτλος\n\n**ΑΦΜ**  123", "Τίτλος ΑΦΜ 123")
    assert s["char_edits"] == 0 and s["word_edits"] == 0 and s["word_f1"] == 1.0
    s = L2.scores("", "abc def")
    assert s["ref_chars"] == 7 and s["char_edits"] == 7 and s["word_f1"] == 0.0


def test_rows_by_strata_reports_overall_and_each_stratum():
    items = [
        {"stratum": {"language": "el", "level": "synthetic-core", "text_source": "digital", "layout": "d1"}},
        {"stratum": {"language": "en", "level": "realism", "text_source": "scanned", "layout": "d1"}},
    ]
    rows = C.rows_by_strata("x", items, lambda its: {"n_items": (len(its), len(its))})
    overall = [r for r in rows if all(v == "all" for v in r["stratum"].values())]
    assert overall[0]["value"] == 2
    assert {(r["stratum"]["language"], r["value"]) for r in rows if r["stratum"]["language"] != "all"} == {
        ("el", 1),
        ("en", 1),
    }


def _pipe(conf=0.9, code="tax_clearance_certificate", required_ok=True):
    return {
        "layers": {
            "text": {"pages": [{"text_source": "ocr", "ocr_confidence": conf, "text": "x"}]},
            "classification": {"code": code},
            "fields_tables": {
                "fields": [
                    {
                        "required": True,
                        "value": "1" if required_ok else None,
                        "status": "accepted",
                        "provenance": {"derived_from": ["e-1"]},
                    }
                ]
            },
        },
        "seconds": {"intake": 1.0, "text": 10.0, "classification": 1.0, "entities": 1.0, "fields": 1.0},
    }


def test_gates_fire_in_order_and_cut_time():
    assert layouts.gates_for(_pipe(conf=0.5), set()) == ["GATE-S1-PAGE-QUALITY"]
    assert layouts.gates_for(_pipe(code="unknown"), set()) == ["GATE-S2-UNKNOWN-TYPE"]
    assert layouts.gates_for(_pipe(required_ok=False), set()) == ["GATE-S4-FIELD-LOW"]
    assert layouts.gates_for(_pipe(), {"tax_clearance_certificate"}) == ["GATE-S3-NOT-NEEDED"]
    assert layouts.d2_seconds(_pipe(), ["GATE-S1-PAGE-QUALITY"]) == 11.0
    assert layouts.d2_seconds(_pipe(), ["GATE-S3-NOT-NEEDED"]) == 13.0


def test_amounts_compare_as_numbers_whatever_their_format():
    """Labels keep amounts as printed (Greek format); the pipeline gives decimal strings."""
    assert C.amount("250.000,00") == C.amount("250000.00") == C.amount("250,000.00")
    assert C.amount("250.000,00") != C.amount("25.000,00")
    assert C.amount(None) is None and C.amount("no amount") is None


def test_threshold_rule_picks_smallest_threshold_reaching_target():
    items = [{"confidence": c / 100, "correct": c >= 50} for c in range(0, 100)]
    p = thresholds.propose("fields", items, 0.6, 0.95)
    assert p["target_reached"] and p["value"] == 0.5 and p["accepted_precision"] == 1.0
    assert p["current_accepted_precision"] == 1.0 and p["below_threshold_share"] == 0.5
    bad = thresholds.propose("fields", [{"confidence": 0.9, "correct": False}] * 20, 0.6, 0.95)
    assert not bad["target_reached"]


def test_render_formats_and_tables():
    assert render.fmt("accuracy", 0.98765) == "98.8%"
    assert render.fmt("seconds_per_page", 1.234) == "1.23"
    assert render.fmt("missed", 3) == "3" and render.fmt("x", None) == "–"
    t = render.table(["a", "b"], [["x|y", 1]])
    assert t.splitlines()[0] == "| a | b |" and "x\\|y" in t


@pytest.mark.parametrize("cmd", ["run", "render", "pdf"])
def test_cli_help(cmd):
    r = subprocess.run(
        [sys.executable, "-m", "tools.evalcmp", cmd, "--help"], cwd=REPO, capture_output=True, text=True, timeout=120
    )
    assert r.returncode == 0 and "usage" in r.stdout
