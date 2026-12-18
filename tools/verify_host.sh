#!/usr/bin/env bash
# SPDX-License-Identifier: EUPL-1.2
# Host-side release check (needs Docker): build the image, run the reference cases inside it with
# --network none, build again from a fresh clone of HEAD and compare the outputs, apart from timestamps
# and job and document IDs. Writes reports/host-verify.json.
set -euo pipefail

IMAGE="${1:-ai4evidence:local}"
REPO="$(cd "$(dirname "$0")/.." && pwd)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
REPORT="$REPO/reports/host-verify.json"
mkdir -p "$REPO/reports"

image_built=false; demo_network_none=false; fresh_clone_reproduces=false

demo() { # image outdir
    local digest
    digest="$(docker image inspect --format '{{.Id}}' "$1")"
    mkdir -p "$2" && chmod 0777 "$2"
    docker run --rm --network none --user 10001 -e "AI4E_IMAGE_DIGEST=$digest" -v "$2:/out" \
        --entrypoint make "$1" demo DEMO_OUT=/out
}

write_report() {
    printf '{"image": "%s", "image_built": %s, "demo_network_none": %s, "fresh_clone_reproduces": %s}\n' \
        "$IMAGE" "$image_built" "$demo_network_none" "$fresh_clone_reproduces" > "$REPORT"
    cat "$REPORT"
}
trap 'write_report; rm -rf "$WORK"' EXIT

docker build --target release -t "$IMAGE" "$REPO"
image_built=true

demo "$IMAGE" "$WORK/out-a"
demo_network_none=true

git clone --quiet --no-local "$REPO" "$WORK/clone"
docker build --target release -t "$IMAGE-clone" "$WORK/clone"
demo "$IMAGE-clone" "$WORK/out-b"

if python3 - "$WORK/out-a" "$WORK/out-b" <<'PY'
import json, sys
from pathlib import Path

VOLATILE = {"document_id", "job_id", "started_at", "completed_at", "artifact_digest"}

def norm(v):
    if isinstance(v, dict):
        return {k: norm(x) for k, x in v.items() if k not in VOLATILE}
    if isinstance(v, list):
        return [norm(x) for x in v]
    return v

a, b = Path(sys.argv[1]), Path(sys.argv[2])
fa = sorted(p.relative_to(a) for p in a.rglob("*.json"))
fb = sorted(p.relative_to(b) for p in b.rglob("*.json"))
ok = bool(fa) and fa == fb and all(
    norm(json.loads((a / p).read_text(encoding="utf-8"))) == norm(json.loads((b / p).read_text(encoding="utf-8")))
    for p in fa
)
sys.exit(0 if ok else 1)
PY
then
    fresh_clone_reproduces=true
fi
[ "$fresh_clone_reproduces" = true ]
