# SPDX-License-Identifier: EUPL-1.2
"""Freeze or check the generated fixture set against fixtures/manifest.lock.json.

Usage: fixtures_lock.py <generated-dir> (--write | --check) [--lock fixtures/manifest.lock.json]

The lock maps every label file and every digital PDF (relative path) to its SHA-256 under "files",
and every document id to its split under "splits". Scanned files depend on OpenCV and JPEG library
versions, so only their labels are frozen, not their bytes.
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
DEFAULT_LOCK = REPO / "fixtures" / "manifest.lock.json"


def digest_set(out: Path) -> dict[str, str]:
    files = sorted([*out.rglob("*.labels.json"), *out.rglob("*_digital.pdf")])
    return {str(p.relative_to(out)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}


def build_lock(out: Path) -> dict:
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    splits = {row["id"]: row["split"] for row in manifest["documents"]}
    return {
        "schema": "ai4e-fixture-lock/0.1",
        "seed": manifest.get("seed"),
        "reference_date": manifest.get("reference_date"),
        "documents": len(manifest["documents"]),
        "splits": dict(sorted(splits.items())),
        "files": digest_set(out),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("generated", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write", action="store_true")
    mode.add_argument("--check", action="store_true")
    parser.add_argument("--lock", type=Path, default=DEFAULT_LOCK)
    args = parser.parse_args(argv)
    fresh = build_lock(args.generated)
    if args.write:
        args.lock.write_text(json.dumps(fresh, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"wrote {args.lock} ({len(fresh['files'])} files)")
        return 0
    if not args.lock.exists():
        print(f"missing {args.lock}")
        return 1
    locked = json.loads(args.lock.read_text(encoding="utf-8"))
    diff = sorted(set(locked["files"].items()) ^ set(fresh["files"].items()))
    split_diff = sorted(set(locked["splits"].items()) ^ set(fresh["splits"].items()))
    for path, _ in diff[:20]:
        print(f"differs from lock: {path}")
    for doc_id, _ in split_diff[:20]:
        print(f"split differs from lock: {doc_id}")
    print(
        f"lock check: {len(fresh['files'])} files, {len(diff)} file difference(s), "
        f"{len(split_diff)} split difference(s)"
    )
    return 1 if diff or split_diff else 0


if __name__ == "__main__":
    sys.exit(main())
