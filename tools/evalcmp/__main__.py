# SPDX-License-Identifier: EUPL-1.2
"""Command line: `python -m tools.evalcmp {run,render,pdf}` from the repository root."""

from __future__ import annotations

import argparse
import importlib
import sys
import time
import traceback
from pathlib import Path

from tools.evalcmp import common as C

MODULES = [
    "licences",
    "l1_classification",
    "l2_text",
    "l3_fields",
    "l4_entities",
    "l5_rules",
    "l6_personal_data",
    "l7_provenance",
    "l8_mapping",
    "layouts",
    "thresholds",
    "real_set",
]


def cmd_run(a: argparse.Namespace) -> int:
    out = Path(a.out)
    only = [m.strip() for m in a.only.split(",")] if a.only else MODULES
    failed = []
    for name in MODULES:
        if name not in only:
            continue
        mod = importlib.import_module(f"tools.evalcmp.{name}")
        t0 = time.monotonic()
        C.log(f"{name}: start")
        try:
            res = mod.run(out, quick=a.quick)
        except Exception:  # noqa: BLE001 - one capability failing must not hide the others
            traceback.print_exc()
            failed.append(name)
            continue
        if res is not None:
            C.write_result(out, name, res)
        C.log(f"{name}: done in {time.monotonic() - t0:.0f}s")
    if failed:
        C.log(f"failed: {', '.join(failed)}")
        return 1
    return 0


def cmd_render(a: argparse.Namespace) -> int:
    from tools.evalcmp import render

    render.render(Path(a.results), Path(a.out))
    return 0


def cmd_pdf(a: argparse.Namespace) -> int:
    from tools.evalcmp import pdf

    pdf.export(Path(a.md), Path(a.out))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m tools.evalcmp", description="Comparative evaluation (Π2.2).")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="run the comparison and write one JSON result per capability")
    r.add_argument("--out", default=str(C.REPO / "reports" / "eval-compare"))
    r.add_argument("--only", default="", help=f"comma-separated subset of: {', '.join(MODULES)}")
    r.add_argument("--quick", action="store_true", help="one document per group (smoke run)")
    r.set_defaults(fn=cmd_run)
    d = sub.add_parser("render", help="render the report from frozen results")
    d.add_argument("--results", default=str(C.REPO / "docs" / "evaluation" / "results"))
    d.add_argument("--out", default=str(C.REPO / "docs" / "evaluation" / "interim-report.md"))
    d.set_defaults(fn=cmd_render)
    p = sub.add_parser("pdf", help="export the Markdown report to PDF")
    p.add_argument("--md", default=str(C.REPO / "docs" / "evaluation" / "interim-report.md"))
    p.add_argument("--out", default=str(C.REPO / "reports" / "eval-compare" / "interim-report.pdf"))
    p.set_defaults(fn=cmd_pdf)
    a = ap.parse_args(argv)
    return int(a.fn(a))


if __name__ == "__main__":
    sys.exit(main())
