# SPDX-License-Identifier: EUPL-1.2
"""Search files for known real identifiers, stored only as SHA-256 hashes.

Usage: check_no_real_data.py [--paths P ...] [--hashes config/forbidden-identifiers.yaml]

Without --paths, every file tracked by git is searched. Each candidate token (words, digit runs with
separators removed, e-mail addresses, and runs of up to four words) is normalised (NFC, upper case,
no spaces, dots or dashes) and hashed; a hash on the list fails the check. Only the file path and line
number of a hit are printed, never the matched text.
"""

import argparse
import hashlib
import re
import subprocess
import sys
import unicodedata
from collections.abc import Iterator
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
DEFAULT_HASHES = REPO / "config" / "forbidden-identifiers.yaml"
WORD = re.compile(r"[^\W_]+(?:[.'-][^\W_]+)*", re.UNICODE)
DIGITS = re.compile(r"\d[\d .\-/]{3,40}\d")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")


def normalise(text: str) -> str:
    text = unicodedata.normalize("NFC", text).upper()
    return re.sub(r"[\s.\-/]", "", text)


def digest(text: str) -> str:
    return hashlib.sha256(normalise(text).encode("utf-8")).hexdigest()


def candidates(line: str) -> Iterator[str]:
    words = WORD.findall(line)
    yield from words
    for n in (2, 3, 4):
        for i in range(len(words) - n + 1):
            yield " ".join(words[i : i + n])
    yield from DIGITS.findall(line)
    yield from EMAIL.findall(line)


def load_hashes(path: Path) -> set[str]:
    if not path.exists():
        return set()
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return {str(h).lower() for h in (data.get("sha256") or [])}


def tracked_files() -> list[Path]:
    out = subprocess.run(["git", "-C", str(REPO), "ls-files", "-z"], check=True, capture_output=True).stdout
    return [REPO / p for p in out.decode().split("\0") if p]


def scan(path: Path, hashes: set[str]) -> list[int]:
    try:
        data = path.read_bytes()
    except OSError:
        return []
    if b"\0" in data[:4096]:
        return []
    text = data.decode("utf-8", errors="ignore")
    hits = []
    for no, line in enumerate(text.splitlines(), start=1):
        if any(digest(c) in hashes for c in candidates(line)):
            hits.append(no)
    return hits


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--paths", nargs="*", type=Path)
    parser.add_argument("--hashes", type=Path, default=DEFAULT_HASHES)
    args = parser.parse_args(argv)
    hashes = load_hashes(args.hashes)
    files = args.paths if args.paths else tracked_files()
    found = 0
    for f in files:
        for no in scan(f, hashes):
            found += 1
            print(f"forbidden identifier: {f}:{no}")
    print(f"searched {len(files)} file(s) for {len(hashes)} identifier hash(es): {found} hit(s)")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
