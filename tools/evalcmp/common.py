# SPDX-License-Identifier: EUPL-1.2
"""Shared pieces of the comparison harness: the dataset and its strata, run metadata (Γ.3), metrics helpers,
cached pipeline runs and the result-file format.

Result file (one per capability)::

    {"capability": "L2", "title": ..., "meta": {...}, "candidates": [...], "metrics": [...],
     "not_measured_metrics": [...], "selection": {...}, ...}

A metric row is ``{"candidate", "metric", "value", "n", "stratum": {language, level, text_source, layout}}``
plus optional keys (``field``, ``entity_type``, ``category``, ``rule_id``). ``"all"`` in a stratum key means
not split on that key.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import sys
import tempfile
import time
from collections import defaultdict
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
for p in (REPO / "src", REPO / "tools"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import yaml  # noqa: E402

import textcache  # noqa: E402

SET_DIR = REPO / "fixtures" / "generated"
CACHE = REPO / "build" / "cache" / "evalcmp"
REF_DATE = textcache.REF_DATE
STRATA = ("language", "level", "text_source", "layout")
DOWNSTREAM = ["classification", "entities", "fields", "personal_data", "rules", "mapping"]

LEVELS = {
    "core": "synthetic-core",
    "unrelated": "synthetic-core",
    "edge": "synthetic-edge",
    "reference": "synthetic-reference",
    "realism": "realism",
}


# -- dataset -----------------------------------------------------------------------------------------------
def manifest_rows(set_dir: Path = SET_DIR) -> list[dict[str, Any]]:
    return textcache.manifest(set_dir)


def split_rows(split: str, set_dir: Path = SET_DIR, *, quick: bool = False, kinds: Iterable[str] | None = None) -> list:
    """Rows of one split (`dev` or `test`) that are PDFs or images; `quick` keeps a few per group."""
    rows = [r for r in manifest_rows(set_dir) if r.get("split") == split and r.get("variant") != "invalid"]
    if kinds is not None:
        ks = set(kinds)
        rows = [r for r in rows if r["file"].split("/")[0] in ks]
    if quick:
        seen: dict[tuple, int] = defaultdict(int)
        keep = []
        for r in rows:
            k = (r["file"].split("/")[0], r.get("doc_type"), text_source(r))
            if seen[k] < 1:
                keep.append(r)
            seen[k] += 1
        rows = keep
    return rows


def level(row: dict[str, Any]) -> str:
    return LEVELS.get(row["file"].split("/")[0], "synthetic-core")


def text_source(row: dict[str, Any]) -> str:
    v = str(row.get("variant", "digital"))
    return "image" if v.startswith("image") else v


def language(row: dict[str, Any]) -> str:
    return str(row.get("language") or "unknown")


def is_unrelated(row: dict[str, Any]) -> bool:
    return row["file"].startswith("unrelated/")


def expected_type(row: dict[str, Any]) -> str:
    return "unknown" if is_unrelated(row) else str(row.get("doc_type") or "unknown")


def labels(row: dict[str, Any], set_dir: Path = SET_DIR) -> dict[str, Any]:
    p = (set_dir / row["file"]).with_suffix(".labels.json")
    if not p.exists():
        return {}
    data: dict[str, Any] = json.loads(p.read_text(encoding="utf-8"))
    return data


def stratum(row: dict[str, Any], layout: str = "d1-sequential") -> dict[str, str]:
    return {"language": language(row), "level": level(row), "text_source": text_source(row), "layout": layout}


def composition() -> dict[str, Any]:
    """Document counts per split by level, text source, language and expected type (invalid files excluded)."""
    out: dict[str, Any] = {}
    for split in ("dev", "test"):
        rows = split_rows(split)
        out[split] = {"documents": len(rows)}
        for key, fn in (
            ("level", level),
            ("text_source", text_source),
            ("language", language),
            ("document_type", expected_type),
        ):
            c: dict[str, int] = defaultdict(int)
            for r in rows:
                c[fn(r)] += 1
            out[split][key] = dict(sorted(c.items()))
    out["invalid_excluded"] = sum(1 for r in manifest_rows() if r.get("variant") == "invalid")
    return out


# -- metadata (Γ.3) ----------------------------------------------------------------------------------------
def sha256_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def config_digest() -> str:
    h = hashlib.sha256()
    for f in sorted((REPO / "config").rglob("*")):
        if f.is_file():
            h.update(str(f.relative_to(REPO)).encode())
            h.update(f.read_bytes())
    return h.hexdigest()


def hardware() -> dict[str, Any]:
    cpu = platform.processor() or "unknown"
    try:
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            if line.startswith("model name"):
                cpu = line.split(":", 1)[1].strip()
                break
    except OSError:
        pass
    ram = 0.0
    try:
        for line in Path("/proc/meminfo").read_text().splitlines():
            if line.startswith("MemTotal"):
                ram = round(int(line.split()[1]) / 1024 / 1024, 1)
    except OSError:
        pass
    return {
        "cpu": cpu,
        "cores": os.cpu_count() or 1,
        "ram_gb": ram,
        "gpu": "none (CPU only)",
        "os": f"{platform.system()} {platform.release()} {platform.machine()}",
        "python": platform.python_version(),
    }


def product_modules() -> dict[str, Any]:
    """Component ids, versions and model revisions of the shipped pipeline."""
    import importlib.metadata as md

    from ai4evidence import __version__

    lock = yaml.safe_load((REPO / "models.lock").read_text(encoding="utf-8"))
    mods: dict[str, Any] = {"ai4evidence": {"version": __version__}}
    for pkg in ("docling", "glossapi", "pypdfium2", "pytesseract", "presidio-analyzer", "scikit-learn", "torch"):
        try:
            mods[pkg] = {"version": md.version(pkg)}
        except md.PackageNotFoundError:
            mods[pkg] = {"version": "not installed"}
    try:
        from ai4evidence.text import ocr

        mods["tesseract"] = {"version": ocr.tesseract_version()}
    except Exception:  # noqa: BLE001
        mods["tesseract"] = {"version": "unknown"}
    for m in lock.get("models", []):
        mods[f"model:{m['name']}"] = {"revision": m["revision"], "source": m["source"]}
    cls = yaml.safe_load((REPO / "config" / "stages" / "classification.yaml").read_text(encoding="utf-8"))
    mods["model:doc-type-classifier"] = {"revision": cls["model"]["sha256"], "version": "tfidf-logreg"}
    return mods


def meta(split: str, modules: dict[str, Any] | None = None, *, set_dir: Path = SET_DIR, quick: bool = False) -> dict:
    lock = REPO / "fixtures" / "manifest.lock.json"
    return {
        "dataset": {
            "set": set_dir.name,
            "manifest_lock_sha256": sha256_file(lock),
            "split": split,
            "reference_date": REF_DATE,
            "quick": quick,
        },
        "config_digest": config_digest(),
        "modules": {**product_modules(), **(modules or {})},
        "hardware": hardware(),
    }


# -- metrics helpers ---------------------------------------------------------------------------------------
def levenshtein(a: list[Any] | str, b: list[Any] | str) -> int:
    """Edit distance between two sequences (bit-parallel, Hyyrö 2003): fast on page-length texts."""
    if len(a) < len(b):
        a, b = b, a
    m = len(b)
    if m == 0:
        return len(a)
    peq: dict[Any, int] = defaultdict(int)
    for i, c in enumerate(b):
        peq[c] |= 1 << i
    mask = (1 << m) - 1
    high = 1 << (m - 1)
    pv, mv, score = mask, 0, m
    for c in a:
        eq = peq.get(c, 0)
        xv = eq | mv
        xh = (((eq & pv) + pv) ^ pv) | eq
        ph = mv | (~(xh | pv) & mask)
        mh = pv & xh
        if ph & high:
            score += 1
        elif mh & high:
            score -= 1
        ph = ((ph << 1) | 1) & mask
        mh = (mh << 1) & mask
        pv = mh | (~(xv | ph) & mask)
        mv = ph & xv
    return score


def iou(a: list[float], b: list[float]) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    ua = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / ua if ua > 0 else 0.0


def overlaps(a: list[float], b: list[float]) -> bool:
    return min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1])


def ratio(num: float, den: float) -> float | None:
    return round(num / den, 4) if den else None


def prf(tp: int, fp: int, fn: int) -> tuple[float | None, float | None, float | None]:
    p = ratio(tp, tp + fp)
    r = ratio(tp, tp + fn)
    f = (
        round(2 * p * r / (p + r), 4)
        if p is not None and r is not None and (p + r)
        else (0.0 if p == 0 or r == 0 else None)
    )
    return p, r, f


def amount(v: Any) -> Decimal | None:
    """A monetary amount as a number, whichever way it is written (`250.000,00`, `250,000.00`, `250000.00`)."""
    if v is None:
        return None
    from ai4evidence.normalize import parse_amount

    parsed = parse_amount(str(v))
    return Decimal(parsed) if parsed is not None else None


def norm_value(v: Any) -> str | None:
    if v is None:
        return None
    import unicodedata

    s = unicodedata.normalize("NFC", str(v))
    return " ".join(s.split()).casefold()


def split_rows_by_strata(
    items: list[dict[str, Any]], key_fn: Callable[[dict[str, Any]], tuple] | None = None
) -> dict[tuple[str, str], list[dict[str, Any]]]:
    """Group items (each with a `stratum`) into the overall group ("all","all") and one group per value of each
    stratum key. Returns {(stratum key, value): items}."""
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for it in items:
        groups[("all", "all")].append(it)
        for k in STRATA:
            groups[(k, it["stratum"][k])].append(it)
    return groups


def stratum_of(key: str, value: str) -> dict[str, str]:
    s = {k: "all" for k in STRATA}
    if key != "all":
        s[key] = value
    return s


def rows_by_strata(
    candidate: str,
    items: list[dict[str, Any]],
    compute: Callable[[list[dict[str, Any]]], dict[str, tuple[Any, int]]],
    extra: dict[str, Any] | None = None,
    skip_keys: Iterable[str] = (),
) -> list[dict[str, Any]]:
    """Metric rows for one candidate: `compute(items)` → {metric: (value, n)}, for all and each stratum value."""
    out = []
    skip = set(skip_keys)
    for (k, v), its in sorted(split_rows_by_strata(items).items()):
        if k in skip:
            continue
        if k != "all" and len({i["stratum"][k] for i in items}) < 2 and k != "layout":
            # a key with one value only repeats the overall numbers; still record it once for traceability
            pass
        for metric, (value, n) in compute(its).items():
            out.append(
                {
                    "candidate": candidate,
                    "metric": metric,
                    "value": value,
                    "n": n,
                    "stratum": stratum_of(k, v),
                    **(extra or {}),
                }
            )
    return out


def candidate(
    cid: str,
    name: str,
    role: str,
    code_licence: str,
    weights_licence: str,
    *,
    component: str = "",
    version: str = "",
    revision: str = "",
    status: str = "measured",
    reason: str = "",
    coverage: str = "",
    selected: bool = False,
) -> dict[str, Any]:
    c: dict[str, Any] = {
        "id": cid,
        "name": name,
        "role": role,
        "component": component,
        "version": version,
        "revision": revision,
        "status": status,
        "licences": {"code": code_licence, "weights": weights_licence},
        "coverage": coverage,
        "selected": selected,
    }
    if reason:
        c["reason"] = reason
    return c


def write_result(out_dir: Path, name: str, data: dict[str, Any]) -> Path:
    out_dir.mkdir(parents=True, exist_ok=True)
    p = out_dir / f"{name}.json"
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=False) + "\n", encoding="utf-8")
    return p


def map_parallel(fn: Callable[[Any], Any], items: list[Any], workers: int | None = None) -> list[Any]:
    with ThreadPoolExecutor(max_workers=workers or max(1, (os.cpu_count() or 2))) as ex:
        return list(ex.map(fn, items))


def log(msg: str) -> None:
    print(f"[evalcmp {time.strftime('%H:%M:%S')}] {msg}", file=sys.stderr, flush=True)


# -- cached pipeline runs ----------------------------------------------------------------------------------
def _code_hash() -> str:
    h = hashlib.sha256()
    for f in sorted((REPO / "src" / "ai4evidence").rglob("*")):
        if f.is_file() and "__pycache__" not in f.parts:
            h.update(f.read_bytes())
    return h.hexdigest()


_CODE_HASH: str | None = None
_CFG_HASH: str | None = None


def _run_key(src: Path, tag: str) -> str:
    global _CODE_HASH, _CFG_HASH
    if _CODE_HASH is None:
        _CODE_HASH = _code_hash()
    if _CFG_HASH is None:
        _CFG_HASH = config_digest()
    h = hashlib.sha256(src.read_bytes())
    h.update(_CODE_HASH.encode())
    h.update(_CFG_HASH.encode())
    h.update(tag.encode())
    return h.hexdigest()


def timed_text(src: Path) -> dict[str, Any] | None:
    """Σ0+Σ1 with the shipped configuration (tables on), timed; cached. Returns
    {"workdoc", "seconds": {"intake", "text"}, "codes"} or None when intake rejects the file."""
    d = CACHE / "s1"
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{_run_key(src, 's1-full')}.json"
    if p.exists():
        data: dict[str, Any] = json.loads(p.read_text(encoding="utf-8"))
        return data
    from ai4evidence import runner, workdoc

    with tempfile.TemporaryDirectory(prefix="evalcmp-") as tmp:
        work = Path(tmp)
        artifacts = work / "artifacts"
        artifacts.mkdir()
        shutil.copyfile(src, artifacts / "input")
        wd = work / "workdoc.json"
        workdoc.WorkingDocument.new(wd, reference_date=REF_DATE)
        secs, codes = {}, {}
        for s in ("intake", "text"):
            res = runner.run_stage(s, wd, artifacts, REPO / "config" / "stages" / f"{s}.yaml")
            secs[s], codes[s] = round(res.duration_s, 3), res.exit_code
            if res.exit_code != 0:
                break
        data = {"workdoc": json.loads(wd.read_text(encoding="utf-8")), "seconds": secs, "codes": codes}
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


def pipeline(src: Path, stages: list[str] | None = None, tag: str = "d1", *, text: str = "timed") -> dict[str, Any]:
    """Σ2..Σ7 (default) on top of the Σ1 result; cached. Returns {"layers", "seconds", "codes"}.
    `text="timed"`: the shipped Σ1 (tables on), timed; seconds include Σ0/Σ1.
    `text="cached"`: the training/evaluation text cache (tables off, untimed): used for the dev split."""
    stages = stages or DOWNSTREAM
    d = CACHE / "pipe"
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{_run_key(src, tag + ':' + text + ':' + ','.join(stages))}.json"
    if p.exists():
        data: dict[str, Any] = json.loads(p.read_text(encoding="utf-8"))
        return data
    if text == "cached":
        wd0 = textcache.text_workdoc(src)
        base = {"workdoc": wd0 or {}, "seconds": {}, "codes": {"text": 0 if wd0 else 3}}
    else:
        base = timed_text(src)  # type: ignore[assignment]
    assert base is not None
    secs = dict(base["seconds"])
    codes = dict(base["codes"])
    if any(c != 0 for c in codes.values()):
        data = {"layers": base["workdoc"].get("layers", {}), "seconds": secs, "codes": codes}
    else:
        from ai4evidence import runner

        with tempfile.TemporaryDirectory(prefix="evalcmp-") as tmp:
            work = Path(tmp)
            artifacts = work / "artifacts"
            artifacts.mkdir()
            shutil.copyfile(src, artifacts / "input")
            wd = work / "workdoc.json"
            wd.write_text(json.dumps(base["workdoc"], ensure_ascii=False), encoding="utf-8")
            for s in stages:
                res = runner.run_stage(s, wd, artifacts, REPO / "config" / "stages" / f"{s}.yaml")
                secs[s], codes[s] = round(res.duration_s, 3), res.exit_code
                if res.exit_code != 0:
                    break
            data = {
                "layers": json.loads(wd.read_text(encoding="utf-8")).get("layers", {}),
                "seconds": secs,
                "codes": codes,
            }
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


def overall(metrics: list[dict[str, Any]], cand: str, metric: str, **extra: Any) -> Any:
    """Value of `metric` for `cand` on the whole set (every stratum key "all")."""
    for m in metrics:
        if (
            m["candidate"] == cand
            and m["metric"] == metric
            and all(v == "all" for v in m["stratum"].values())
            and all(m.get(k) == v for k, v in extra.items())
            and not any(k in m for k in ("field", "entity_type", "category", "rule_id") if k not in extra)
        ):
            return m["value"]
    return None


def pct(v: Any) -> str:
    return "n/a" if v is None else f"{100 * v:.1f}%"


def thresholds_config() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load((REPO / "config" / "thresholds.yaml").read_text(encoding="utf-8"))
    return data
