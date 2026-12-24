# SPDX-License-Identifier: EUPL-1.2
"""Zero-shot span extraction with GLiNER, for the Λ3, Λ4 and Λ6 comparisons. Runs in the candidate
environment (`make eval-env`) and imports nothing from ai4evidence. Offline once the model is cached.

Usage: python zeroshot_worker.py <request.json> <response.jsonl>
  request: {"model": "<hf repo>", "revision": "<commit>", "labels": [...], "threshold": 0.3,
            "docs": [{"id", "pages": [{"page", "text"}]}]}
  response: one JSON line per document {"id", "spans": [{"page", "start", "end", "label", "score"}], "seconds"}

Long pages are split on line boundaries into chunks of at most ~250 words (the model's window is 384 tokens);
span offsets are mapped back to the page text.
"""

import json
import sys
import time
from pathlib import Path

MAX_WORDS = 250


def chunks(text: str) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    start, words, buf_start = 0, 0, 0
    lines = text.splitlines(keepends=True)
    pos = 0
    for line in lines:
        n = len(line.split())
        if words and words + n > MAX_WORDS:
            out.append((buf_start, text[buf_start:pos]))
            buf_start, words = pos, 0
        words += n
        pos += len(line)
    if pos > buf_start:
        out.append((buf_start, text[buf_start:pos]))
    del start
    return out


def main() -> int:
    req = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    import torch
    from gliner import GLiNER

    torch.set_num_threads(int(req.get("threads", 4)))
    model = GLiNER.from_pretrained(req["model"], revision=req.get("revision"))
    labels, thr = req["labels"], float(req.get("threshold", 0.3))
    with Path(sys.argv[2]).open("w", encoding="utf-8") as out:
        for d in req["docs"]:
            t0 = time.monotonic()
            spans = []
            for pg in d["pages"]:
                for off, chunk in chunks(pg["text"]):
                    if not chunk.strip():
                        continue
                    for e in model.predict_entities(chunk, labels, threshold=thr):
                        spans.append(
                            {
                                "page": pg["page"],
                                "start": off + int(e["start"]),
                                "end": off + int(e["end"]),
                                "label": e["label"],
                                "score": round(float(e["score"]), 4),
                            }
                        )
            out.write(json.dumps({"id": d["id"], "spans": spans, "seconds": time.monotonic() - t0}) + "\n")
            out.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main())
