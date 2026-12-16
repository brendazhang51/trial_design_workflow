"""Skill code routing: every code comes from the pinned CT subset or a supplied external code."""

import csv
import json
from pathlib import Path

import pytest
from ts_codes import CodeLookupError, Dictionaries
from ts_reference import REFERENCE, load_cards

FIXTURE = Path(__file__).parent / "fixtures/skill/params-synthetic.json"
CARDS = {c.tsparmcd: c for c in load_cards(REFERENCE / "parameters.yaml")}


@pytest.fixture(scope="module")
def dictionaries():
    return Dictionaries()


def pinned_rows():
    sources = json.loads((REFERENCE / "sources.json").read_text())
    with (REFERENCE / sources["ct"]["file"]).open(newline="") as f:
        return {(r["codelist"], r["submission_value"]): r["code"] for r in csv.DictReader(f)}


def test_reference_files_match_recorded_hashes():
    from ts_reference import sha256_file

    sources = json.loads((REFERENCE / "sources.json").read_text())
    assert sha256_file(REFERENCE / sources["ct"]["file"]) == sources["ct"]["sha256"]
    assert sha256_file(REFERENCE / sources["countries"]["file"]) == sources["countries"]["sha256"]


def test_every_synthetic_value_resolves_from_pinned_files(dictionaries):
    rows = pinned_rows()
    values = json.loads(FIXTURE.read_text())["values"]
    coded_cards = {
        c for c, card in CARDS.items() if card.value_type in {"codelist", "yn", "external"}
    }
    assert coded_cards <= {v["tsparmcd"] for v in values}
    for value in values:
        card = CARDS[value["tsparmcd"]]
        options = {k: value[k] for k in ("external_code", "reference", "version") if k in value}
        coded = dictionaries.code(card, value["tsval"], **options)
        assert coded.tsval.strip() == coded.tsval
        if card.value_type in {"codelist", "yn"}:
            assert coded.tsvalcd == rows[(card.codelist, coded.tsval)]
            assert (coded.tsvcdref, coded.tsvcdver) == ("CDISC CT", dictionaries.release)
        if coded.tsvcdref not in {None, "ISO 8601"}:
            assert ("C66788", coded.tsvcdref) in rows


def test_lookup_order_and_routing(dictionaries):
    assert dictionaries.code(CARDS["DOSFRQ"], "Twice per day").match == "synonym"
    assert dictionaries.code(CARDS["TBLIND"], "double blind").tsval == "DOUBLE BLIND"
    country = dictionaries.code(CARDS["FCNTRY"], "canada")
    assert (country.tsval, country.tsvalcd, country.tsvcdref) == ("CAN", None, "ISO 3166")
    registry = dictionaries.code(CARDS["REGID"], "NCT00000000")
    assert (registry.tsvalcd, registry.tsvcdref) == ("NCT00000000", "ClinicalTrials.gov")
    age = dictionaries.code(CARDS["AGEMIN"], "P18Y")
    assert (age.tsvalcd, age.tsvcdref) == (None, "ISO 8601")
    plan = dictionaries.code(CARDS["PLANSUB"], "120")
    assert (plan.tsvalcd, plan.tsvcdref, plan.tsvcdver) == (None, None, None)
    assert dictionaries.code(CARDS["TRT"], "Drug").flags == ("EXTERNAL_CODE_NOT_VERIFIED",)
    assert dictionaries.code(CARDS["EGLEADPR"], "II").flags == ("NO_RESPONSE_TERMINOLOGY",)


@pytest.mark.parametrize(
    ("tsparmcd", "tsval", "options", "message"),
    [
        ("TBLIND", "PLACEBO", {}, "not a term in codelist C66735"),
        ("TBLIND", "DOUBLE BLND", {}, "not a term"),
        ("FCNTRY", "Atlantis", {}, "not in the pinned ISO 3166"),
        ("REGID", "ABC-1", {}, "registry for"),
        ("REGID", "ABC-1", {"reference": "Registry X"}, "not a DICTNAM"),
        ("TRT", "Drug", {"external_code": "lower-case"}, "not a valid UNII"),
        ("SPONSOR", "Sponsor", {"external_code": "12345"}, "not a valid D-U-N-S"),
    ],
)
def test_values_that_cannot_be_coded_fail(dictionaries, tsparmcd, tsval, options, message):
    with pytest.raises(CodeLookupError, match=message):
        dictionaries.code(CARDS[tsparmcd], tsval, **options)


def test_ct_subset_builder_is_deterministic_and_complete(tmp_path):
    from build_ct_subset import ct_rows
    from openpyxl import Workbook

    book = Workbook()
    sheet = book.active
    sheet.title = "Terminology"
    sheet.append(
        ["Code", "Codelist Code", "Codelist Extensible (Yes/No)", "Codelist Name",
         "CDISC Submission Value", "CDISC Synonym(s)", "CDISC Definition",
         "NCI Preferred Term", "Standard and Date"]
    )  # fmt: skip
    sheet.append(["C1", None, "No", "Yes No", "NY", None, None, None, "SDTM CT X"])
    sheet.append(["C3", "C1", None, "Yes No", "Y", "Yes", None, "Yes", "SDTM CT X"])
    sheet.append(["C2", "C1", None, "Yes No", "N", "No", None, "No", "SDTM CT X"])
    book.save(tmp_path / "ct.xlsx")
    release, rows = ct_rows(tmp_path / "ct.xlsx", {"C1"})
    assert release == "X"
    assert [(r["submission_value"], r["code"], r["extensible"]) for r in rows] == [
        ("N", "C2", "No"),
        ("Y", "C3", "No"),
    ]
    with pytest.raises(ValueError, match="codelists not in CT source: C9"):
        ct_rows(tmp_path / "ct.xlsx", {"C1", "C9"})
