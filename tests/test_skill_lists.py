"""Uploaded SNOMED, UNII and MED-RT lists: exact terms only, everything else is flagged."""

import csv
from pathlib import Path

import pytest
from openpyxl import Workbook
from pydantic import ValidationError
from test_skill_build import raw_params, run, with_value
from test_skill_config import make, message
from ts_inputs import Params, load_config
from ts_lists import CodeListError, read_list

TERM = "Synthetic disease"  # INDIC and TDIGRP in the synthetic study; every code is fake
HEADER = ["Term", "Concept ID", "Version"]


def table(path: Path, *rows) -> Path:
    if path.suffix == ".xlsx":
        book = Workbook()
        for row in rows:
            book.active.append(list(row))
        book.save(path)
    else:
        with path.open("w", newline="") as f:
            csv.writer(f).writerows(rows)
    return path


def row(file, code="INDIC", params=None, **changes):
    dataset = run(params, snomed_file=file, **changes)
    return next(r for r in dataset.rows if r.tsparmcd == code)


@pytest.mark.parametrize("suffix", [".csv", ".xlsx"])
@pytest.mark.parametrize("term", [TERM, "SYNTHETIC   Disease"])
def test_one_hit_gives_code_version_and_source(tmp_path, suffix, term):
    file = table(tmp_path / f"codes{suffix}", HEADER, [term, "100000009", "2026-09-01"])
    found = row(file)
    assert (found.tsvalcd, found.tsvcdref, found.tsvcdver) == ("100000009", "SNOMED", "2026-09-01")
    assert found.status != "FLAG" and found.rule.endswith(f"code: codes{suffix}")


@pytest.mark.parametrize(
    "rows, code, reason",
    [
        ([["Another disease", "100000009", "1"]], None, f"'{TERM}' is not in codes.csv"),
        ([[TERM, "100000008", "1"], [TERM, "100000009", "1"]], None, "has several codes"),
        ([[TERM, "100000009", ""]], "100000009", "gives no SNOMED version"),
    ],
)
def test_what_the_list_does_not_settle_is_flagged(tmp_path, rows, code, reason):
    found = row(table(tmp_path / "codes.csv", HEADER, *rows))
    assert found.status == "FLAG" and found.tsvalcd == code
    assert any(reason in r for r in found.reasons)


def test_the_users_version_answer_fills_a_missing_column(tmp_path):
    file = table(tmp_path / "codes.csv", HEADER[:2], [TERM, "100000009"])
    assert row(file, snomed_version="2026-09-01").tsvcdver == "2026-09-01"


def test_a_listed_term_must_be_in_the_quote(tmp_path):
    file = table(tmp_path / "codes.csv", HEADER, ["Synth", "100000009", "1"])
    found = row(file, params=with_value("INDIC", tsval="Synth"))
    assert found.status == "FLAG" and "is not in the protocol quote" in found.reasons[0]


def test_a_code_typed_in_the_config_wins(tmp_path):
    file = table(tmp_path / "codes.csv", HEADER, [TERM, "100000009", "1"])
    assert row(file, "TDIGRP").tsvalcd == "100000001"  # external_codes of the synthetic study


def test_unii_list_codes_treatments_but_not_placebo(tmp_path):
    file = table(tmp_path / "unii.csv", ["Name", "UNII"], ["Synthamab", "SYNTH00009"],
                 ["Placebo", "SYNTH00008"])  # fmt: skip
    dataset = run(unii_file=file, external_codes={})
    codes = {r.tsparmcd: (r.tsvalcd, r.tsvcdver) for r in dataset.rows}
    assert codes["TRT"] == ("SYNTH00009", None) and codes["COMPTRT"] == (None, None)


@pytest.mark.parametrize(
    "rows, text",
    [
        ([["Condition", "Number"], [TERM, "100000009"]], "no term or code column"),
        ([["Term", "Code", "SCTID"], [TERM, "1", "2"]], "several code columns"),
        ([HEADER, [TERM, "ABC", "1"]], "row 2: 'ABC'"),
        ([HEADER], "has no terms"),
    ],
)
def test_bad_lists_are_refused(tmp_path, rows, text):
    with pytest.raises(CodeListError, match=text):
        read_list(table(tmp_path / "codes.csv", *rows), "SNOMED")


def test_numbers_excel_may_have_damaged_are_refused(tmp_path):
    good = table(tmp_path / "good.xlsx", HEADER, [TERM, 100000009, "1"])
    assert read_list(good, "SNOMED").find(TERM)[0].code == "100000009"
    bad = table(tmp_path / "bad.xlsx", HEADER, [TERM, 1234567890123456789, "1"])
    with pytest.raises(CodeListError, match="as text"):
        read_list(bad, "SNOMED")


def test_codes_in_params_are_refused():
    params = raw_params()
    params["values"][0] |= {"external_code": "100000009", "code_source": "memory"}
    with pytest.raises(ValidationError, match="codes are not accepted in params.json"):
        Params.model_validate(params)


def test_make_config_checks_and_records_the_list(tmp_path, capsys):
    out = tmp_path / "study/study_config.yaml"
    bad = table(tmp_path / "bad.csv", ["A", "B"], ["x", "y"])
    assert make(out, "--snomed-file", bad) == 2 and "no term or code" in message(capsys)
    file = table(tmp_path / "codes.csv", HEADER[:2], [TERM, "100000009"])
    assert make(out, "--snomed-file", file, "--snomed-version", "2026-09-01") == 0
    config = load_config(out)
    assert config.snomed_file.resolve() == file.resolve() and "snomed_file" in config.file_sha256
    file.write_text(file.read_text() + "Other,100000010\n")
    with pytest.raises(ValueError, match="codes.csv changed"):
        load_config(out)
