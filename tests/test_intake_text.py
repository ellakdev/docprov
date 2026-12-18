# SPDX-License-Identifier: EUPL-1.2
"""Intake format detection, image wrapping, quality signals and OCR word clean-up."""

import io

import pytest
from PIL import Image

from ai4evidence.document import IntakeError, open_input, sniff
from ai4evidence.text import quality
from ai4evidence.text.geometry import Word, group_lines
from ai4evidence.text.ocr import clean_word


def _png(w=1240, h=1754):
    buf = io.BytesIO()
    Image.new("L", (w, h), 255).save(buf, format="PNG")
    return buf.getvalue()


def test_sniff_by_bytes_not_name():
    assert sniff(b"%PDF-1.7\n") == "application/pdf"
    assert sniff(b"\xff\xd8\xff\xe0rest") == "image/jpeg"
    assert sniff(_png()) == "image/png"
    assert sniff(b"II*\x00....") == "image/tiff"
    assert sniff(b"hello") is None


@pytest.mark.parametrize(
    "data,code",
    [
        (b"", "FILE-CORRUPT"),
        (b"plain text, not a PDF", "FILE-CORRUPT"),
        (b"PK\x03\x04docx", "FILE-UNSUPPORTED-TYPE"),
        (b"%PDF-1.4\n%truncated", "FILE-CORRUPT"),
    ],
)
def test_bad_inputs_have_reason_codes(data, code):
    with pytest.raises(IntakeError) as exc:
        open_input(data)
    assert exc.value.reason_code == code


def test_png_is_wrapped_as_a4_page():
    doc = open_input(_png())
    assert doc.input_media_type == "image/png" and len(doc.pdf) == 1
    w, h = doc.pdf[0].get_size()
    assert abs(w - 595) < 3 and abs(h - 842) < 4


def test_quality_signals_detect_mojibake():
    good = quality.signals("Βεβαιώνεται ότι ο ανωτέρω φορολογούμενος δεν έχει οφειλές", 595, 842)
    bad = quality.signals("ÂåâáéþíåôáéÞ üôé ï áíùôÝñù öïñïëïãïýìåíïò äåí Ýùåé", 595, 842)
    limits = {"min_chars": 10}
    assert quality.passes(good, limits) and quality.language(good) == "el"
    assert not quality.passes(bad, limits)


def test_empty_page_fails_quality():
    assert not quality.passes(quality.signals("", 595, 842), {})


def test_ocr_word_clean_up():
    assert clean_word("Αριθµός") == "Αριθμός"
    assert clean_word("ΑΦM") == "ΑΦΜ"
    assert clean_word("998877666") == "998877666"


def test_lines_group_by_vertical_overlap():
    ws = [Word("b", [50, 100, 60, 110]), Word("a", [10, 101, 40, 111]), Word("c", [10, 130, 30, 140])]
    lines = group_lines(ws)
    assert [[w.text for w in ln.words] for ln in lines] == [["a", "b"], ["c"]]
