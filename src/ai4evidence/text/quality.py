# SPDX-License-Identifier: EUPL-1.2
"""Page text-quality signals: character density, letter shares, garbage, mojibake (glossAPI)."""

from typing import Any

try:  # glossAPI's Rust scorers (EUPL-1.2); optional so the pipeline degrades to local signals
    import glossapi_rs_cleaner as _gl_clean
    import glossapi_rs_noise as _gl_noise

    GLOSSAPI = True
except ImportError:  # pragma: no cover
    GLOSSAPI = False


def _is_greek(ch: str) -> bool:
    return "\u0370" <= ch <= "\u03ff" or "\u1f00" <= ch <= "\u1fff"


def _is_latin(ch: str) -> bool:
    return ch.isascii() and ch.isalpha()


def signals(text: str, width: float, height: float) -> dict[str, Any]:
    chars = [c for c in text if not c.isspace()]
    n = len(chars)
    greek = sum(1 for c in chars if _is_greek(c))
    latin = sum(1 for c in chars if _is_latin(c))
    digits = sum(1 for c in chars if c.isdigit())
    replacement = sum(1 for c in chars if c == "\ufffd")
    area_k = max(1.0, width * height / 1000.0)
    sig: dict[str, Any] = {
        "chars": n,
        "chars_per_kpt2": round(n / area_k, 4),
        "greek_share": round(greek / n, 4) if n else 0.0,
        "latin_share": round(latin / n, 4) if n else 0.0,
        "letter_share": round((greek + latin) / n, 4) if n else 0.0,
        "digit_share": round(digits / n, 4) if n else 0.0,
        "garbage_share": round(replacement / n, 4) if n else 0.0,
        "mojibake_share": 0.0,
        "glossapi": GLOSSAPI,
    }
    if GLOSSAPI and n:
        noise = _gl_noise.evaluate_page_character_noise(text)
        charset = _gl_clean.analyze_charset(text)
        sig["garbage_share"] = round(float(noise["bad_char_ratio"]), 4)
        sig["mojibake_share"] = round(float(charset["moji_residue_ratio"]), 4)
    return sig


def language(sig: dict[str, Any]) -> str | None:
    if not sig["chars"]:
        return None
    return "el" if sig["greek_share"] >= sig["latin_share"] else "en"


def passes(sig: dict[str, Any], limits: dict[str, Any]) -> bool:
    return bool(
        sig["chars"] >= limits.get("min_chars", 20)
        and sig["chars_per_kpt2"] >= limits.get("min_chars_per_kpt2", 0.02)
        and sig["letter_share"] >= limits.get("min_letter_share", 0.35)
        and sig["garbage_share"] <= limits.get("max_garbage_share", 0.05)
        and sig["mojibake_share"] <= limits.get("max_mojibake_share", 0.3)
    )
