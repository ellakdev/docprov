# SPDX-License-Identifier: EUPL-1.2
"""Download the model files pinned in models.lock and verify their SHA-256.

Usage: fetch_models.py [--lock models.lock] [--dest DIR] [--only NAME ...] [--print-hashes]

Files land in DIR (default: $AI4E_MODELS, else ~/.cache/ai4evidence/models) under each entry's `path`.
Existing files with the right hash are kept. Large files are fetched with parallel range requests.
This runs at build time only; pipeline stages never download anything.
"""

import argparse
import hashlib
import os
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))
from ai4evidence.models import default_store  # noqa: E402

CHUNK = 8 * 1024 * 1024


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _https(url: str) -> str:
    if not url.startswith("https://"):
        raise ValueError("models.lock URLs must use https")
    return url


def _size(url: str) -> int | None:
    _https(url)
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "ai4evidence-fetch"})
    with urllib.request.urlopen(req, timeout=60) as r:  # noqa: S310 - pinned https URLs from models.lock
        n = r.headers.get("Content-Length")
        return int(n) if n else None


def _range(url: str, start: int, end: int) -> bytes:
    req = urllib.request.Request(url, headers={"Range": f"bytes={start}-{end}", "User-Agent": "ai4evidence-fetch"})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=120) as r:  # noqa: S310
                data = r.read()
            if len(data) == end - start + 1:
                return data
        except OSError:
            if attempt == 4:
                raise
    raise OSError("short read")


def download(url: str, target: Path) -> None:
    _https(url)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".part")
    size = _size(url)
    if not size or size < 4 * CHUNK:
        req = urllib.request.Request(url, headers={"User-Agent": "ai4evidence-fetch"})
        with urllib.request.urlopen(req, timeout=300) as r:  # noqa: S310
            tmp.write_bytes(r.read())
    else:
        ranges = [(s, min(s + CHUNK, size) - 1) for s in range(0, size, CHUNK)]
        with ThreadPoolExecutor(max_workers=16) as pool:
            parts = list(pool.map(lambda r: _range(url, *r), ranges))
        with tmp.open("wb") as fh:
            for p in parts:
                fh.write(p)
    os.replace(tmp, target)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--lock", type=Path, default=REPO / "models.lock")
    parser.add_argument("--dest", type=Path, default=None)
    parser.add_argument("--only", nargs="*")
    parser.add_argument("--print-hashes", action="store_true", help="print hashes of downloaded files")
    args = parser.parse_args(argv)
    dest = args.dest or default_store()
    lock = yaml.safe_load(args.lock.read_text(encoding="utf-8"))
    bad = 0
    for model in lock["models"]:
        if args.only and model["name"] not in args.only:
            continue
        for f in model["files"]:
            target = dest / f["path"]
            if target.exists() and f.get("sha256") and sha256(target) == f["sha256"]:
                print(f"ok      {f['path']}")
                continue
            print(f"fetch   {f['path']}", flush=True)
            download(f["url"], target)
            got = sha256(target)
            if args.print_hashes:
                print(f"sha256  {f['path']} {got}")
            if f.get("sha256") and got != f["sha256"]:
                print(f"MISMATCH {f['path']}: expected {f['sha256']}, got {got}")
                target.unlink()
                bad += 1
    print(f"models in {dest}: {bad} mismatch(es)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
