# SPDX-License-Identifier: EUPL-1.2
"""Unit tests for classification, entities and fields on hand-made text layers."""

import json
from pathlib import Path

import pytest
import yaml

from ai4evidence import paths
from ai4evidence.classify import OTHER, Classifier, dumps, features_text, sha256, train
from ai4evidence.normalize import id_card, parse_amount, parse_date
from ai4evidence.stages import entities as entities_stage
from ai4evidence.stages import fields as fields_stage
from ai4evidence.textview import pages
from ai4evidence.thresholds import Thresholds

ENTITIES_CFG = yaml.safe_load((paths.config_dir() / "stages" / "entities.yaml").read_text(encoding="utf-8"))
TH = Thresholds.load(paths.config_dir())


def text_layer(lines: list[str], conf: float | None = None, height: float = 842.0) -> dict:
    """A one-page text layer: one line per string, words 10 pt apart."""
    words, line_objs, text, pos = [], [], [], 0
    for li, line in enumerate(lines, start=1):
        ids = []
        x = 50.0
        y = 50.0 + 20 * li
        for tok in line.split():
            wid = f"w1-{len(words) + 1}"
            words.append(
                {
                    "id": wid,
                    "text": tok,
                    "bbox": [x, y, x + 6 * len(tok), y + 10],
                    "confidence": conf,
                    "span": {"start": pos, "end": pos + len(tok)},
                    "line": f"l1-{li}",
                }
            )
            ids.append(wid)
            x += 6 * len(tok) + 6
            pos += len(tok) + 1
        line_objs.append({"id": f"l1-{li}", "bbox": [50, y, x, y + 10], "word_ids": ids, "block": "b1-1"})
        text.append(" ".join(line.split()))
    return {
        "pages": [
            {"page": 1, "width": 595.0, "height": height, "text": "\n".join(text), "words": words, "lines": line_objs}
        ]
    }


def entities(layer: dict) -> list[dict]:
    f = entities_stage.Finder(ENTITIES_CFG)
    for p in pages(layer):
        f.identifiers(p)
        f.dates(p)
        f.amounts(p)
        f.label_values(p)
        f.header_orgs(p)
        f.quoted_orgs(p)
    out = []
    for i, e in enumerate(f.resolve(), start=1):
        out.append(
            {
                "element_id": f"e-{i}",
                "type": e["type"],
                "scheme": e.get("scheme"),
                "text": e["text"],
                "normalized_value": e["normalized_value"],
                "confidence": e["confidence"],
                "currency": e.get("currency"),
                "provenance": {"component": e["_component"], "regions": [e["_region"]]},
            }
        )
    return out


@pytest.mark.parametrize(
    ("text", "iso"),
    [
        ("20/11/2026", "2026-11-20"),
        ("1.2.2027", "2027-02-01"),
        ("17 December 2026", "2026-12-17"),
        ("3 Μαΐου 2026", "2026-05-03"),
        ("31/02/2026", None),
    ],
)
def test_parse_date(text: str, iso: str | None) -> None:
    assert parse_date(text) == iso


def test_parse_amount_and_id_card() -> None:
    assert parse_amount("250.000,00") == "250000.00"
    assert parse_amount("1,500.50") == "1500.50"
    assert id_card("AE 492454") == "ΑΕ492454"


def test_afm_tiers_and_wrong_check_digit() -> None:
    ents = entities(text_layer(["Α.Φ.Μ.: 773955035", "Tax ID (AFM) 773955036", "Ref 999999999"]))
    afm = {e["normalized_value"]: e for e in ents if e.get("scheme") == "AFM"}
    assert afm["773955035"]["confidence"] > afm["773955036"]["confidence"]
    assert afm["773955036"]["confidence"] >= TH.entity("IDENTIFIER", "AFM")  # read reliably, fails validation
    misread = entities(text_layer(["Α.Φ.Μ.: 773955036"], conf=0.2))
    assert misread[0]["confidence"] < TH.entity("IDENTIFIER", "AFM")  # an OCR misread falls below
    assert "999999999" not in afm  # no label, check digit fails: not an AFM


def test_ocr_confidence_lowers_tier() -> None:
    clean = entities(text_layer(["Α.Φ.Μ.: 773955035"]))
    noisy = entities(text_layer(["Α.Φ.Μ.: 773955035"], conf=0.5))
    assert noisy[0]["confidence"] < clean[0]["confidence"]


def test_amka_iban_amount_and_labels() -> None:
    layer = text_layer(
        [
            "ΑΝΕΞΑΡΤΗΤΗ ΑΡΧΗ ΔΗΜΟΣΙΩΝ ΕΣΟΔΩΝ",
            "Α.Μ.Κ.Α.: 01098952904",
            "IBAN λογαριασμού: GR16 0110 1250 0000 0001 2300 695",
            "Κεφάλαιο (€) 250.000,00",
            "Επωνυμία: ΔΟΚΙΜΗ ΕΜΠΟΡΙΚΗ Ε.Π.Ε.",
            "Διεύθυνση: ΟΔΟΣ 1, 10000 ΑΘΗΝΑ",
        ]
    )
    ents = entities(layer)
    by = {(e["type"], e.get("scheme")): e for e in ents}
    assert by[("IDENTIFIER", "AMKA")]["normalized_value"] == "01098952904"
    assert by[("IDENTIFIER", "IBAN")]["normalized_value"] == "GR1601101250000000012300695"
    assert by[("MONETARY_AMOUNT", None)]["normalized_value"] == "250000.00"
    assert by[("MONETARY_AMOUNT", None)]["currency"] == "EUR"
    orgs = [e["normalized_value"] for e in ents if e["type"] == "ORGANIZATION"]
    assert orgs == ["ΑΝΕΞΑΡΤΗΤΗ ΑΡΧΗ ΔΗΜΟΣΙΩΝ ΕΣΟΔΩΝ", "ΔΟΚΙΜΗ ΕΜΠΟΡΙΚΗ Ε.Π.Ε."]
    assert by[("LOCATION", None)]["normalized_value"] == "ΟΔΟΣ 1, 10000 ΑΘΗΝΑ"
    for e in ents:
        x0, y0, x1, y1 = e["provenance"]["regions"][0]["bbox"]
        assert x1 > x0 and y1 > y0


def _template(name: str) -> dict:
    return yaml.safe_load((paths.config_dir() / "templates" / f"{name}.yaml").read_text(encoding="utf-8"))


def test_fields_link_entities_and_null_when_missing() -> None:
    layer = text_layer(
        [
            "ΑΝΕΞΑΡΤΗΤΗ ΑΡΧΗ ΔΗΜΟΣΙΩΝ ΕΣΟΔΩΝ",
            "Ημερομηνία έκδοσης: 12/05/2026",
            "Α.Φ.Μ.: 773955035",
            "Επωνυμία: ΔΟΚΙΜΗ Ι.Κ.Ε.",
            "Ισχύει έως:",
        ]
    )
    ents = entities(layer)
    fields = fields_stage.build_fields(
        "tax_clearance_certificate", _template("tax_clearance_certificate"), pages(layer), ents, TH, below=False
    )
    by = {f["name"]: f for f in fields}
    assert set(by) == {f["name"] for f in _template("tax_clearance_certificate")["fields"]}
    assert by["tax_id"]["normalized_value"] == "773955035"
    assert by["tax_id"]["entity_refs"] == by["tax_id"]["provenance"]["derived_from"]
    assert by["issue_date"]["normalized_value"] == "2026-05-12"
    assert by["issuing_authority"]["value"] == "ΑΝΕΞΑΡΤΗΤΗ ΑΡΧΗ ΔΗΜΟΣΙΩΝ ΕΣΟΔΩΝ"
    assert by["valid_until"]["value"] is None
    assert by["valid_until"]["provenance"]["basis"] == "searched"


def test_below_threshold_type_marks_every_field() -> None:
    layer = text_layer(["Α.Φ.Μ.: 773955035"])
    fields = fields_stage.build_fields(
        "tax_clearance_certificate",
        _template("tax_clearance_certificate"),
        pages(layer),
        entities(layer),
        TH,
        below=True,
    )
    assert all(f["status"] == "below_threshold" for f in fields if f["value"] is not None)


def test_longest_label_wins_and_repeats() -> None:
    layer = text_layer(
        [
            "Ημερομηνία γέννησης: 01/09/1989",
            "Ημερομηνία: 25/11/2026",
        ]
    )
    fields = fields_stage.build_fields(
        "solemn_declaration", _template("solemn_declaration"), pages(layer), entities(layer), TH, below=False
    )
    by = {f["name"]: f for f in fields}
    assert by["declarant.birth_date"]["normalized_value"] == "1989-09-01"
    assert by["declaration_date"]["normalized_value"] == "2026-11-25"
    rep = text_layer(["Ονοματεπώνυμο: Α Β", "Ονοματεπώνυμο: Γ Δ"])
    names = [
        f["value"]
        for f in fields_stage.build_fields(
            "representation_certificate",
            _template("representation_certificate"),
            pages(rep),
            entities(rep),
            TH,
            below=False,
        )
        if f["name"].endswith(".name")
    ]
    assert names == ["Α Β", "Γ Δ"]


def test_classifier_roundtrip_and_footer_dropped(tmp_path: Path) -> None:
    texts = ["αποδεικτικο ενημεροτητας φορολογικη"] * 3 + ["υπευθυνη δηλωση ατομικη ευθυνη"] * 3 + ["invoice total"] * 3
    labels = ["tax"] * 3 + ["decl"] * 3 + [OTHER] * 3
    model = train(texts, labels)
    p = tmp_path / "m.json"
    p.write_bytes(dumps(model))
    clf = Classifier.load(p, sha256(p))
    assert clf.predict("αποδεικτικο ενημεροτητας")[0][0] == "tax"
    assert json.loads(p.read_text(encoding="utf-8"))["format"] == model["format"]
    layer = text_layer(["ΥΠΕΥΘΥΝΗ ΔΗΛΩΣΗ", "ΣΥΝΘΕΤΙΚΟ ΕΓΓΡΑΦΟ"], height=160)
    assert features_text(layer, bottom_margin=50, drop_patterns=["ΣΥΝΘΕΤΙΚ"]) == "ΥΠΕΥΘΥΝΗ ΔΗΛΩΣΗ"
    layer = text_layer(["ΥΠΕΥΘΥΝΗ ΔΗΛΩΣΗ", "ΤΕΛΟΣ"], height=145)  # second line ends at y=100 > 145-50
    assert features_text(layer, bottom_margin=50, drop_patterns=[]) == "ΥΠΕΥΘΥΝΗ ΔΗΛΩΣΗ"


def test_classifier_digest_checked(tmp_path: Path) -> None:
    p = tmp_path / "m.json"
    p.write_bytes(dumps(train(["a b c"] * 2 + ["x y z"] * 2, ["p", "p", "q", "q"])))
    with pytest.raises(Exception, match="digest"):
        Classifier.load(p, "0" * 64)


def test_classifier_model_found_without_source_tree(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The release image sets AI4E_HOME to a folder with config but no src/: the model comes from the package."""
    from ai4evidence.stages import classification as classification_stage

    cfg = yaml.safe_load((paths.config_dir() / "stages" / "classification.yaml").read_text(encoding="utf-8"))
    monkeypatch.setenv("AI4E_HOME", str(tmp_path))
    found = classification_stage._model_path(cfg)
    assert found.is_file() and not found.is_relative_to(tmp_path)
    Classifier.load(found, cfg["model"].get("sha256"))
    assert paths.package_file(Path("config/stages/classification.yaml")) is None
