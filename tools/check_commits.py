# SPDX-License-Identifier: EUPL-1.2
"""Check commit messages: one-line Conventional Commits, and a DCO sign-off.

Usage: check_commits.py [--repo PATH] [--range A..B]

Every commit in the range (default: all commits) must have a single-line message matching the
Conventional Commits pattern below. A message body is allowed only for `Signed-off-by:` trailers.
A missing `Signed-off-by` is a warning, or an error when the environment sets `DCO_STRICT=1`.
"""

import argparse
import os
import re
import subprocess
import sys

SUBJECT = re.compile(r"^(build|chore|ci|docs|feat|fix|perf|refactor|test)(\([a-z0-9-]+\))?: .{1,72}$")
SIGNOFF = re.compile(r"^Signed-off-by: .+ <[^>]+>$")
SEP = "\x1e"


def commits(repo: str, rng: str | None) -> list[tuple[str, str]]:
    args = ["git", "-C", repo, "log", f"--format=%H%x1f%B{SEP}"]
    if rng:
        args.append(rng)
    out = subprocess.run(args, check=True, capture_output=True, text=True).stdout
    result = []
    for chunk in out.split(SEP):
        chunk = chunk.strip("\n")
        if not chunk:
            continue
        sha, _, message = chunk.partition("\x1f")
        result.append((sha, message.strip("\n")))
    return result


def check(sha: str, message: str, strict: bool) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    lines = message.split("\n")
    subject = lines[0]
    rest = [line for line in lines[1:] if line.strip()]
    if not SUBJECT.match(subject):
        errors.append(f"{sha[:10]}: subject is not a Conventional Commit: {subject!r}")
    body = [line for line in rest if not SIGNOFF.match(line)]
    if body:
        errors.append(f"{sha[:10]}: message must be a single line (found a body)")
    if not any(SIGNOFF.match(line) for line in rest):
        (errors if strict else warnings).append(f"{sha[:10]}: missing Signed-off-by (DCO)")
    return errors, warnings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", default=".")
    parser.add_argument("--range", dest="rng", default=None, help="git revision range, e.g. A..HEAD")
    args = parser.parse_args(argv)
    strict = os.environ.get("DCO_STRICT") == "1"
    try:
        found = commits(args.repo, args.rng)
    except subprocess.CalledProcessError as exc:
        print(f"error: git log failed: {exc.stderr.strip()}", file=sys.stderr)
        return 2
    errors: list[str] = []
    warnings: list[str] = []
    for sha, message in found:
        e, w = check(sha, message, strict)
        errors += e
        warnings += w
    for w in warnings:
        print(f"warning: {w}")
    for e in errors:
        print(f"error: {e}")
    print(f"checked {len(found)} commit(s): {len(errors)} error(s), {len(warnings)} warning(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
