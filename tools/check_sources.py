# SPDX-License-Identifier: EUPL-1.2
"""Check that every fixture label points to registered sources.

Usage: check_sources.py <generated-dir> [--registry data/sources.yaml]

Exits non-zero if a label file has no `source_ids`, or names an id missing from the registry.
"""

import argparse
import json
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]


def registry_ids(path: Path) -> set[str]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return {str(s["id"]) for s in data.get("sources", []) if isinstance(s, dict) and s.get("id")}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("generated", type=Path)
    parser.add_argument("--registry", type=Path, default=REPO / "data" / "sources.yaml")
    args = parser.parse_args(argv)
    known = registry_ids(args.registry)
    labels = sorted(args.generated.rglob("*.labels.json"))
    problems = []
    for lab_path in labels:
        lab = json.loads(lab_path.read_text(encoding="utf-8"))
        ids = lab.get("source_ids")
        rel = lab_path.relative_to(args.generated)
        if not ids:
            problems.append(f"{rel}: no source_ids")
            continue
        unknown = [i for i in ids if i not in known]
        if unknown:
            problems.append(f"{rel}: unregistered source id(s): {', '.join(unknown)}")
    for p in problems[:50]:
        print(p)
    print(f"checked {len(labels)} label file(s) against {len(known)} registered source(s): {len(problems)} problem(s)")
    return 1 if problems or not labels else 0


if __name__ == "__main__":
    sys.exit(main())
