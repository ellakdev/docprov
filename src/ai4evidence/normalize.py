# SPDX-License-Identifier: EUPL-1.2
"""Value normalisation: dates to ISO 8601, amounts to decimal + ISO 4217, identifiers without separators."""

import datetime as dt
import re
from decimal import Decimal, InvalidOperation

from ai4evidence.textview import norm

MONTHS = {
    # English
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6, "july": 7, "august": 8,
    "september": 9, "october": 10, "november": 11, "december": 12,
    # Greek, genitive (as written in dates) and nominative, accents removed by norm()
    "ιανουαριου": 1, "φεβρουαριου": 2, "μαρτιου": 3, "απριλιου": 4, "μαιου": 5, "ιουνιου": 6, "ιουλιου": 7,
    "αυγουστου": 8, "σεπτεμβριου": 9, "οκτωβριου": 10, "νοεμβριου": 11, "δεκεμβριου": 12,
    "ιανουαριος": 1, "φεβρουαριος": 2, "μαρτιος": 3, "απριλιος": 4, "μαιος": 5, "ιουνιος": 6, "ιουλιος": 7,
    "αυγουστος": 8, "σεπτεμβριος": 9, "οκτωβριος": 10, "νοεμβριος": 11, "δεκεμβριος": 12,
}  # fmt: skip

NUMERIC_DATE = re.compile(r"(?<![\d/.])(\d{1,2})\s?([/.\-])\s?(\d{1,2})\s?\2\s?(\d{4})(?![\d/])")
LONG_DATE = re.compile(r"(?<!\d)(\d{1,2})\s+([^\W\d_]{3,12})\.?,?\s+(\d{4})(?!\d)")
# OCR often drops one separator of a numeric date ("0702/2027"): read it, at a lower confidence tier.
REPAIRED_DATE = re.compile(r"(?<![\d/.])(?:(\d{2})(\d{2})[/.\-](\d{4})|(\d{2})[/.\-](\d{2})(\d{4}))(?![\d/])")
AMOUNT_EL = re.compile(r"(?<![\d.,])(\d{1,3}(?:\.\d{3})+|\d+),(\d{2})(?![\d,])")
AMOUNT_EN = re.compile(r"(?<![\d.,])(\d{1,3}(?:,\d{3})+|\d+)\.(\d{2})(?![\d.])")

# Latin capitals that look like Greek ones (Greek ID card letters are always from this set).
LATIN_TO_GREEK = str.maketrans("ABEZHIKMNOPTYX", "ΑΒΕΖΗΙΚΜΝΟΡΤΥΧ")


def iso_date(day: int, month: int, year: int) -> str | None:
    try:
        return dt.date(year, month, day).isoformat()
    except ValueError:
        return None


def parse_date(text: str) -> str | None:
    """`20/11/2026`, `20.11.2026`, `20 November 2026`, `20 Νοεμβρίου 2026` → `2026-11-20`."""
    m = NUMERIC_DATE.search(text)
    if m:
        return iso_date(int(m.group(1)), int(m.group(3)), int(m.group(4)))
    m = LONG_DATE.search(text)
    if m and norm(m.group(2)) in MONTHS:
        return iso_date(int(m.group(1)), MONTHS[norm(m.group(2))], int(m.group(3)))
    return None


def parse_repaired_date(text: str) -> str | None:
    """`0702/2027` or `07/022027` → `2027-02-07`; None if not a valid date."""
    m = REPAIRED_DATE.search(text)
    if not m:
        return None
    g = [x for x in m.groups() if x is not None]
    return iso_date(int(g[0]), int(g[1]), int(g[2]))


def parse_amount(text: str) -> str | None:
    """`250.000,00` or `250,000.00` → `250000.00` (decimal string)."""
    for pat, thousands in ((AMOUNT_EL, "."), (AMOUNT_EN, ",")):
        m = pat.search(text)
        if m:
            try:
                return str(Decimal(m.group(1).replace(thousands, "") + "." + m.group(2)))
            except InvalidOperation:
                return None
    return None


def compact(text: str) -> str:
    """Identifier without spaces, dots, dashes or slashes."""
    return re.sub(r"[\s.\-/]", "", text)


def id_card(text: str) -> str:
    return compact(text).upper().translate(LATIN_TO_GREEK)


def collapse(text: str) -> str:
    return " ".join(text.split())
