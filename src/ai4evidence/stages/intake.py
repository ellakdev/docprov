# SPDX-License-Identifier: EUPL-1.2
"""Intake stage → layer `source`: digest, media type, pages. Never stores the file name."""

import hashlib
from typing import Any

from ai4evidence import __version__
from ai4evidence.document import IntakeError, open_input, page_geometry
from ai4evidence.stagekit import Context, StageFailure

STAGE = "intake"
REQUIRES: tuple[str, ...] = ()
COMPONENT = "intake"
DEFAULT_MAX_BYTES = 50 * 1024 * 1024
DEFAULT_MAX_PAGES = 100


def run(ctx: Context) -> dict[str, Any]:
    data = ctx.input_file().read_bytes()
    digest = {"algorithm": "sha256", "value": hashlib.sha256(data).hexdigest()}
    doc_id = ctx.wd.document_id
    max_bytes = int(ctx.config.get("max_bytes", DEFAULT_MAX_BYTES))
    max_pages = int(ctx.config.get("max_pages", DEFAULT_MAX_PAGES))

    def fail(code: str) -> StageFailure:
        return StageFailure(code, {"failure": {"reason_code": code, "document_id": doc_id, "digest": digest}})

    if len(data) > max_bytes:
        raise fail("FILE-TOO-LARGE")
    try:
        opened = open_input(data)
    except IntakeError as exc:
        raise fail(exc.reason_code) from None
    n = len(opened.pdf)
    if n > max_pages:
        raise fail("FILE-PAGE-LIMIT")
    pages = []
    try:
        for i in range(n):
            w, h, rot = page_geometry(opened.pdf[i])
            pages.append({"page": i + 1, "width": round(w, 2), "height": round(h, 2), "rotation": rot})
    except Exception:
        raise fail("FILE-CORRUPT") from None
    return {
        "document_id": doc_id,
        "digest": digest,
        "media_type": "application/pdf",
        "input_media_type": opened.input_media_type,
        "size_bytes": len(data),
        "encrypted": opened.encrypted,
        "page_count": n,
        "pages": pages,
        "meta": {"stage": STAGE, "component": COMPONENT, "version": __version__},
    }
