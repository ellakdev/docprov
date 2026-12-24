# SPDX-License-Identifier: EUPL-1.2
"""Run the pipeline end to end: the four reference cases (checked against fixtures/reference/expected/)
and every document of the synthetic test split. Writes reports/cases-summary.json (informational).

Usage: run_cases.py [--set fixtures/generated] [--out reports/cases-summary.json] [--workers N]
       run_cases.py --demo DIR   (reference cases only; outputs kept under DIR/<case>/, one PASS/FAIL line each)

Only counts, outcomes and rule results are written, never extracted values.
"""

import argparse
import collections
import json
import os
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
REF = REPO / "fixtures" / "reference"
REF_DATE = "2026-12-17"
HOOK = {"AI4E_TEST_HOOKS": "1", "AI4E_STAGE_OVERRIDE_FIELDS": "ai4evidence.testing.drop_positions:stage"}


def run(src: Path, out: Path, env: dict[str, str] | None = None) -> tuple[int, dict[str, Any] | None]:
    e = {**os.environ, "PYTHONPATH": str(REPO / "src"), **(env or {})}
    r = subprocess.run(
        [sys.executable, "-m", "ai4evidence", "run", str(src), "--reference-date", REF_DATE, "--out", str(out)],
        capture_output=True,
        text=True,
        env=e,
        cwd=REPO,
    )
    for name in ("result.json", "problem.json"):
        if (out / name).exists():
            return r.returncode, json.loads((out / name).read_text(encoding="utf-8"))
    return r.returncode, None


def check_reference(case: str, tmp: Path) -> dict[str, Any]:
    exp = json.loads((REF / "expected" / f"{case}.json").read_text(encoding="utf-8"))
    code, data = run(REF / f"case-{case}.pdf", tmp / case, HOOK if case == "c" else None)
    ok = code == exp["exit_code"] and data is not None
    if ok and data is not None:
        if case in ("a", "b"):
            rules = {v["rule_id"]: v["result"] for v in data["validation"]}
            ok = all(rules.get(k) == v for k, v in exp["expect"]["validation"].items())
            sources = [p.get("text_source") for p in data["document"]["pages"]]
            ok = ok and sources == exp["expect"].get("document.pages.text_source", sources)
        else:
            ok = data.get("outcome") == exp["expect"]["outcome"]
    return {"case": case, "exit_code": code, "expected_exit_code": exp["exit_code"], "ok": ok}


def summarise(set_dir: Path, row: dict[str, Any], tmp: Path) -> dict[str, Any]:
    code, data = run(set_dir / row["file"], tmp / row["id"])
    res: dict[str, Any] = {
        "doc_type": row.get("doc_type") or "unrelated",
        "variant": row.get("variant"),
        "exit_code": code,
    }
    if data and "processing" in data:
        res["type"] = data["document_type"]["code"]
        res["rules"] = {v["rule_id"]: v["result"] for v in data["validation"]}
        res["below_threshold_fields"] = sum(1 for f in data["fields"] if f.get("status") == "below_threshold")
        res["null_fields"] = sum(1 for f in data["fields"] if f.get("value") is None)
    elif data:
        res["outcome"] = data.get("outcome")
        res["reason"] = (data.get("failure") or {}).get("reason_code")
    return res


def demo(out: Path, workers: int) -> int:
    out.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=workers) as ex:
        refs = list(ex.map(lambda c: check_reference(c, out), ["a", "b", "c", "d"]))
    for r in refs:
        verdict = "PASS" if r["ok"] else "FAIL"
        print(f"case {r['case']}: {verdict} (exit {r['exit_code']}, expected {r['expected_exit_code']})")
    return 0 if all(r["ok"] for r in refs) else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", default=str(REPO / "fixtures" / "generated"))
    ap.add_argument("--out", default=str(REPO / "reports" / "cases-summary.json"))
    ap.add_argument("--workers", type=int, default=os.cpu_count() or 2)
    ap.add_argument("--demo", help="run only the reference cases and keep their outputs in this directory")
    a = ap.parse_args()
    if a.demo:
        return demo(Path(a.demo), a.workers)
    set_dir = Path(a.set)
    rows = [
        r
        for r in json.loads((set_dir / "manifest.json").read_text(encoding="utf-8"))["documents"]
        if r.get("split") == "test"
    ]
    with tempfile.TemporaryDirectory() as t, ThreadPoolExecutor(max_workers=a.workers) as ex:
        tmp = Path(t)
        refs = list(ex.map(lambda c: check_reference(c, tmp / "ref"), ["a", "b", "c", "d"]))
        docs = list(ex.map(lambda r: summarise(set_dir, r, tmp / "set"), rows))
    by_exit = collections.Counter(d["exit_code"] for d in docs)
    correct = collections.Counter((d["doc_type"], d.get("type") == d["doc_type"]) for d in docs if "type" in d)
    rules = collections.Counter((rid, res) for d in docs for rid, res in (d.get("rules") or {}).items())
    report = {
        "reference_date": REF_DATE,
        "reference_cases": refs,
        "test_split": {
            "documents": len(docs),
            "exit_codes": {str(k): v for k, v in sorted(by_exit.items())},
            "type_correct": {f"{t}:{'yes' if ok else 'no'}": n for (t, ok), n in sorted(correct.items())},
            "rule_results": {f"{rid}:{res}": n for (rid, res), n in sorted(rules.items())},
            "failures": dict(collections.Counter(d.get("reason") for d in docs if d.get("outcome") == "failed")),
            "below_threshold_fields": sum(d.get("below_threshold_fields", 0) for d in docs),
            "null_fields": sum(d.get("null_fields", 0) for d in docs),
        },
    }
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(refs))
    print(f"wrote {out}")
    return 0 if all(r["ok"] for r in refs) else 1


if __name__ == "__main__":
    sys.exit(main())
