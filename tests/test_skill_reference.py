"""Skill reference data: regulatory profile and parameter cards, with synthetic sources."""

import importlib.util
import json
from pathlib import Path

import pytest
import yaml
from openpyxl import Workbook
from pydantic import ValidationError
from ts_reference import (
    REFERENCE,
    ParameterCard,
    RegulatoryProfile,
    check_cards,
    check_regulatory,
    load_cards,
    load_regulatory,
    read_codetable,
    read_nci_terminology,
    tsparm_labels,
)

ROOT = Path(__file__).resolve().parents[1]
HASH = "0" * 64


def profile(*rows):
    return RegulatoryProfile.model_validate(
        {
            "schema_version": "1",
            "profile_id": "synthetic-guide",
            "source": {
                "title": "Synthetic guide",
                "version": "1",
                "date": "2026-01",
                "locator": "Appendix",
                "filename": "guide.pdf",
                "url": "https://example.org/guide.pdf",
                "sha256": HASH,
            },
            "ct_release": "2026-09-25",
            "ct_sha256": HASH,
            "parameters": [
                {
                    "tsparmcd": code,
                    "tsparm": f"Label {code}",
                    "flag": flag,
                    "fda_notes": None,
                    "multiple_rows": False,
                    "page": 7,
                    "pdf_page_index": 9,
                }
                for code, flag in rows
            ],
        }
    )


def card(code, tier, **changes):
    values = {
        "tsparmcd": code,
        "tsparm": f"Label {code}",
        "tier": tier,
        "tier_source": "synthetic-guide p.7" if tier < 3 else None,
        "source": "protocol",
        "section": ["synopsis"],
        "value_type": "yn",
        "codelist": "C66742",
        "guidance": "Synthetic guidance.",
        "multiple": False,
    }
    return ParameterCard.model_validate(values | changes)


def codes(findings):
    return sorted((f.code, f.subject) for f in findings)


def test_committed_reference_validates_without_local_sources():
    regulatory = load_regulatory(REFERENCE / "fda-sdtcg-v6.3-clinical.json")
    cards = load_cards(REFERENCE / "parameters.yaml")
    assert [p.flag for p in regulatory.parameters].count("Y") == 38
    assert [p.flag for p in regulatory.parameters].count("Conditional") == 25
    assert all(p.page in {76, 77, 78} for p in regulatory.parameters)
    findings = check_cards(cards, regulatory, None, None)
    assert [f.severity for f in findings] == ["warning"]
    assert {c.tsparmcd for c in cards if c.tier < 3} == {p.tsparmcd for p in regulatory.parameters}


def test_profile_rejects_duplicates_bad_flag_and_missing_page():
    with pytest.raises(ValidationError, match="duplicate TSPARMCD"):
        profile(("AAA", "Y"), ("AAA", "Conditional"))
    with pytest.raises(ValidationError):
        profile(("AAA", "Maybe"))
    raw = profile(("AAA", "Y")).model_dump()
    del raw["parameters"][0]["page"]
    with pytest.raises(ValidationError):
        RegulatoryProfile.model_validate(raw)


def test_regulatory_codes_and_labels_checked_against_ct(tmp_path):
    regulatory = profile(("AAA", "Y"), ("BBB", "Conditional"))
    labels = {"AAA": "Wrong label"}
    findings = check_regulatory(regulatory, labels, tmp_path / "absent.pdf")
    assert codes(findings) == [
        ("SOURCE_NOT_LOCAL", "guide.pdf"),
        ("TSPARMCD_NOT_IN_CT", "BBB"),
        ("TSPARM_MISMATCH", "AAA"),
    ]
    pdf = tmp_path / "guide.pdf"
    pdf.write_bytes(b"changed")
    assert ("SOURCE_HASH_MISMATCH", "guide.pdf") in codes(check_regulatory(regulatory, {}, pdf))


def test_card_contract():
    with pytest.raises(ValidationError, match="NY codelist"):
        card("AAA", 1, codelist="C99999")
    with pytest.raises(ValidationError, match="codelist is required only"):
        card("AAA", 1, value_type="text")
    with pytest.raises(ValidationError, match="dictionary is required only"):
        card("AAA", 1, value_type="external", codelist=None)
    with pytest.raises(ValidationError, match="tier_source"):
        card("AAA", 3, tier_source="synthetic-guide p.7")
    with pytest.raises(ValidationError):
        card("AAA", 1, section=["appendix"])


def test_cards_checked_against_profile_ct_and_codetable():
    regulatory = profile(("AAA", "Y"), ("BBB", "Conditional"), ("CCC", "Y"))
    cards = [
        card("AAA", 2, tier_source="synthetic-guide p.7"),
        card("BBB", 2, tier_source="synthetic-guide p.8"),
        card("DDD", 3, tsparm="Other"),
    ]
    labels = {"AAA": "Label AAA", "BBB": "Label BBB", "DDD": "Label DDD"}
    codetable = {"AAA": {"C66742"}, "BBB": {"C11111"}, "DDD": {"C66742"}}
    assert codes(check_cards(cards, regulatory, labels, codetable)) == [
        ("CARD_MISSING", "CCC"),
        ("CODELIST_MISMATCH", "BBB"),
        ("TIER_MISMATCH", "AAA"),
        ("TIER_SOURCE_MISMATCH", "BBB"),
        ("TSPARM_MISMATCH", "DDD"),
    ]


def test_duplicate_cards_rejected(tmp_path):
    path = tmp_path / "cards.yaml"
    entry = card("AAA", 3).model_dump(mode="json")
    path.write_text(yaml.safe_dump([entry, entry]))
    with pytest.raises(ValueError, match="duplicate cards"):
        load_cards(path)


def test_nci_terminology_and_codetable_readers(tmp_path):
    ct = Workbook()
    sheet = ct.active
    sheet.title = "Terminology"
    sheet.append(
        ["Code", "Codelist Code", "Codelist Extensible (Yes/No)", "Codelist Name",
         "CDISC Submission Value", "CDISC Synonym(s)", "CDISC Definition",
         "NCI Preferred Term", "Standard and Date"]
    )  # fmt: skip
    sheet.append(["C1", "C66738", None, "TSPARMCD", "AAA", None, None, None, "SDTM CT X"])
    sheet.append(["C1", "C67152", None, "TSPARM", "Label AAA", None, None, None, "SDTM CT X"])
    sheet.append(["C2", "C66738", None, "TSPARMCD", "BBB", None, None, None, "SDTM CT X"])
    ct.save(tmp_path / "ct.xlsx")
    terms = read_nci_terminology(tmp_path / "ct.xlsx", {"C66738", "C67152"})
    assert tsparm_labels(terms) == {"AAA": "Label AAA"}

    table = Workbook()
    rows = table.active
    rows.append(
        ["C-code", "TSPARMCD", "TSPARM", None, "C-code", "NY (codelist code = C66742)", None,
         "Additional Response Codelists"]
    )  # fmt: skip
    rows.append(["C1", "AAA", "Label AAA", None, "C49488", "Y", None, None])
    rows.append(["C2", "BBB", "Label BBB", None, None, None, None, "UNIT (C71620)"])
    rows.append(["C3", "CCC", "Label CCC", None, None, None, None, None])
    table.save(tmp_path / "codetable.xlsx")
    assert read_codetable(tmp_path / "codetable.xlsx") == {
        "AAA": {"C66742"},
        "BBB": {"C71620"},
        "CCC": set(),
    }


class Page:
    def __init__(self, text):
        self.text = text

    def extract_text(self):
        return self.text


def test_appendix_parser_keeps_page_numbers_and_wrapped_rows():
    spec = importlib.util.spec_from_file_location(
        "build_regulatory_profile", ROOT / "tools/build_regulatory_profile.py"
    )
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    header = "www.example  Page {} of 9 Oct\n"
    pages = [
        Page("Front matter"),
        Page(
            header.format(4) + builder.START + " - Clinical\nTSPARMCD TSPARM FDA Notes\n"
            "Y AAA Label AAA\nConditional BBB\nLabel\nBBB If applicable."
        ),
        Page(header.format(5) + "TSPARMCD TSPARM FDA Notes\nY CCC Label CCC Use as many"),
        Page(builder.STOP),
    ]
    rows = list(builder.appendix_rows(type("Reader", (), {"pages": pages})))
    assert [(r["flag"], r["tsparmcd"], r["page"], r["pdf_page_index"]) for r in rows] == [
        ("Y", "AAA", 4, 1),
        ("Conditional", "BBB", 4, 1),
        ("Y", "CCC", 5, 2),
    ]
    assert " ".join(" ".join(rows[1]["text"]).split()) == "Label BBB If applicable."
    assert json.dumps(rows)
