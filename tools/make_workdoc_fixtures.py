# SPDX-License-Identifier: EUPL-1.2
"""Write the stage-alone fixture working documents tests/fixtures/workdocs/<stage>-input.json.

Usage: make_workdoc_fixtures.py [--set fixtures/generated]

Source: the first Greek digital tax clearance certificate of the test split (synthetic). Each file holds
the layers up to the stage before; `artifacts/input` is a copy of the source file.
"""

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
sys.path.insert(0, str(REPO / "tools"))

import textcache  # noqa: E402

OUT = REPO / "tests" / "fixtures" / "workdocs"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", default=str(REPO / "fixtures" / "generated"))
    set_dir = Path(ap.parse_args().set)
    row = next(
        r
        for r in textcache.manifest(set_dir)
        if r["file"].startswith("core/")
        and r["doc_type"] == "tax_clearance_certificate"
        and r["language"] == "el"
        and r["variant"] == "digital"
        and r["split"] == "test"
    )
    src = set_dir / row["file"]
    (OUT / "artifacts").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, OUT / "artifacts" / "input")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        wd = work / "workdoc.json"
        steps = (
            ("text", "classification"),
            ("classification", "entities"),
            ("entities", "fields"),
            ("fields", "personal_data"),
            ("personal_data", "rules"),
            ("rules", "mapping"),
        )
        for prev, stage in steps:
            stages = ["intake", "text"] if prev == "text" else [prev]
            _, _, codes = textcache.run_upto(src, stages, work)
            if any(c != 0 for c in codes.values()):
                raise SystemExit(f"stage failed: {codes}")
            data = json.loads(wd.read_text(encoding="utf-8"))
            (OUT / f"{stage}-input.json").write_text(
                json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
            )
    print(f"wrote {OUT.relative_to(REPO)} from {row['id']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
