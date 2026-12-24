# SPDX-License-Identifier: EUPL-1.2
"""Fail on dependencies whose licence is AGPL, non-commercial, unknown or not on the allowed list.

Usage: check_licences.py [--from-json FILE] [--allowlist FILE]

Without --from-json the installed environment is inspected with pip-licenses. With --from-json the
file holds a pip-licenses JSON list: [{"Name", "Version", "License"}, ...].
Documented exceptions live in config/licence-allowlist.yaml (package name -> reason).
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
DEFAULT_ALLOWLIST = REPO / "config" / "licence-allowlist.yaml"

FORBIDDEN = [
    (re.compile(r"\bAGPL|Affero", re.I), "AGPL"),
    (re.compile(r"(^|[^A-Za-z])NC([^A-Za-z]|$)|Non-?Commercial", re.I), "non-commercial"),
    (re.compile(r"\bSSPL\b|Server Side Public|Commons Clause|BUSL|Business Source", re.I), "source-available"),
]
# Permissive and weak-copyleft families accepted without an allow-list entry.
ALLOWED = re.compile(
    r"\bMIT\b|\bBSD\b|BSD-|Apache|\bISC\b|\bPSF\b|Python Software Foundation|PSF-2\.0|Python-2\.0|"
    r"\bMPL\b|Mozilla Public|\bLGPL|Lesser General Public|Library General Public|Unlicense|\bCC0\b|"
    r"CC-BY-4\.0|Creative Commons Attribution 4\.0|\bZlib\b|zlib/libpng|\bHPND\b|Historical Permission|"
    r"\bEUPL\b|European Union Public|0BSD|Public Domain|\bCNRI\b|\bOFL\b|Open Font|\bEPL\b|Eclipse Public|"
    r"\bUPL\b|Universal Permissive|\bBSL-1\.0\b|Boost Software|CDLA-Permissive|Expat|X11|\bW3C\b|\bWTFPL\b",
    re.I,
)
UNKNOWN = re.compile(r"^\s*$|^UNKNOWN$|^NOASSERTION$|^Other/Proprietary|^Proprietary|^LicenseRef-", re.I)


def _part_ok(part: str) -> bool:
    part = part.strip().strip("()")
    if " AND " in part:
        return all(_part_ok(p) for p in part.split(" AND "))
    if " OR " in part:
        return any(_part_ok(p) for p in part.split(" OR "))
    return bool(part) and not UNKNOWN.search(part) and bool(ALLOWED.search(part))


def classify(licence: str) -> str | None:
    """Return a reason the licence is not acceptable, or None if it is.

    pip-licenses joins several descriptions of the same licence (trove classifiers, the licence
    field) with "; ". A forbidden term in any description fails; otherwise one acceptable
    description is enough.
    SPDX expressions need every AND operand and at least one OR operand to be acceptable.
    """
    # Some packages put whole licence files (with bundled third-party notices) in the licence field;
    # only the first line of each description names the licence.
    names = [p.strip().split("\n")[0].strip() for p in (licence or "").split(";")]
    names = [n for n in names if n]
    if not names:
        return "unknown"
    for name in names:
        for pattern, reason in FORBIDDEN:
            if pattern.search(name):
                return reason
    if all(UNKNOWN.search(n) for n in names):
        return "unknown"
    if any(_part_ok(n) for n in names):
        return None
    return "not on the allowed list"


def installed() -> list[dict]:
    cmd = [sys.executable, "-m", "piplicenses", "--format=json", "--from=mixed", "--with-system"]
    out = subprocess.run(cmd, check=True, capture_output=True, text=True).stdout
    return json.loads(out)


def load_allowlist(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    entries = data.get("allow", {}) or {}
    return {str(k).lower(): str(v) for k, v in entries.items()}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--from-json", type=Path)
    parser.add_argument("--allowlist", type=Path, default=DEFAULT_ALLOWLIST)
    args = parser.parse_args(argv)
    packages = json.loads(args.from_json.read_text(encoding="utf-8")) if args.from_json else installed()
    allow = load_allowlist(args.allowlist)
    bad = []
    for pkg in packages:
        name = str(pkg.get("Name", ""))
        reason = classify(str(pkg.get("License", "")))
        if reason and name.lower() not in allow:
            bad.append((name, pkg.get("Version", ""), pkg.get("License", ""), reason))
    for name, version, licence, reason in bad:
        print(f"FAIL {name} {version}: {licence!r} ({reason})")
    print(f"checked {len(packages)} package(s): {len(bad)} not acceptable")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
