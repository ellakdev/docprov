# SPDX-License-Identifier: EUPL-1.2
"""Evaluate classification, entities and fields on the test split: per-type classification accuracy and
per-field exact match, digital and scanned separately. Informational: no threshold is enforced.

Usage: eval_extract.py [--set fixtures/generated] [--out reports/eval.json]

A field matches when its normalized value equals the label's normalized value, or its value equals the
label's printed value (whitespace collapsed). Field names are mapped by tests/cases/field_map.yaml.
"""

import argparse
import json
import re
import sys
import tempfile
from collections import defaultdict
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "tools"))

import yaml  # noqa: E402

import textcache  # noqa: E402


def _c(v: Any) -> str | None:
    return None if v is None else " ".join(str(v).split())


def map_name(fmap: dict[str, str], name: str) -> str | None:
    if name in fmap:
        return fmap[name]
    for k, v in fmap.items():
        if "[*]" in k:
            m = re.fullmatch(re.escape(k).replace(r"\[\*\]", r"\[(\d+)\]"), name)
            if m:
                return v.replace("[*]", f"[{m.group(1)}]")
    return None


def evaluate(set_dir: Path, row: dict[str, Any]) -> dict[str, Any] | None:
    src = set_dir / row["file"]
    wd0 = textcache.text_workdoc(src)
    if wd0 is None:
        return None
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "workdoc.json").write_text(json.dumps(wd0, ensure_ascii=False), encoding="utf-8")
        wd, _, codes = textcache.run_upto(src, ["classification", "entities", "fields"], work)
        if any(c != 0 for c in codes.values()):
            return {"row": row, "failed": codes}
        layers = json.loads(wd.read_text(encoding="utf-8"))["layers"]
    return {"row": row, "code": layers["classification"]["code"], "fields": layers["fields_tables"]["fields"]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", default=str(REPO / "fixtures" / "generated"))
    ap.add_argument("--out", default=str(REPO / "reports" / "eval.json"))
    a = ap.parse_args()
    set_dir = Path(a.set)
    fmaps = yaml.safe_load((REPO / "tests" / "cases" / "field_map.yaml").read_text(encoding="utf-8"))
    rows = [
        r
        for r in textcache.manifest(set_dir)
        if r.get("split") == "test" and (r["file"].startswith("core/") or r["file"].startswith("unrelated/"))
    ]
    results = [r for r in textcache.map_parallel(lambda r: evaluate(set_dir, r), rows) if r]
    cls: dict[str, dict[str, dict[str, int]]] = defaultdict(lambda: defaultdict(lambda: {"n": 0, "correct": 0}))
    fld: dict[str, dict[str, dict[str, dict[str, int]]]] = defaultdict(
        lambda: defaultdict(lambda: defaultdict(lambda: {"n": 0, "exact": 0}))
    )
    failures = 0
    for res in results:
        row = res["row"]
        if "failed" in res:
            failures += 1
            continue
        unrelated = row["file"].startswith("unrelated/")
        want = "unknown" if unrelated else row["doc_type"]
        variant = row.get("variant", "digital")
        key = "unrelated" if unrelated else want
        cls[variant][key]["n"] += 1
        cls[variant][key]["correct"] += int(res["code"] == want)
        if unrelated:
            continue
        labels = json.loads((set_dir / row["file"]).with_suffix(".labels.json").read_text(encoding="utf-8"))
        got = {f["name"]: f for f in res["fields"]}
        for lf in labels.get("fields", []):
            name = map_name(fmaps.get(want, {}), lf["name"])
            if not name:
                continue
            generic = re.sub(r"\[\d+\]", "[]", name)
            f = got.get(name, {})
            ok = f.get("value") is not None and (
                _c(f.get("normalized_value")) == _c(lf.get("normalized")) or _c(f.get("value")) == _c(lf.get("value"))
            )
            cell = fld[variant][want][generic]
            cell["n"] += 1
            cell["exact"] += int(ok)

    def rate(d: dict[str, int], k: str) -> dict[str, Any]:
        return {**d, "rate": round(d[k] / d["n"], 4) if d["n"] else None}

    report = {
        "split": "test",
        "documents": len(results),
        "stage_failures": failures,
        "classification": {
            v: {t: rate(d, "correct") for t, d in sorted(per.items())} for v, per in sorted(cls.items())
        },
        "fields": {
            v: {t: {n: rate(d, "exact") for n, d in sorted(fs.items())} for t, fs in sorted(per.items())}
            for v, per in sorted(fld.items())
        },
    }
    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    for v, per in report["classification"].items():
        print(v, {t: d["rate"] for t, d in per.items()})
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
