"""build_ts.py on a synthetic study: expected TS, byte stability, XPT, and QC errors."""

import copy
import csv
import io
import json
from pathlib import Path

import pandas as pd
import pytest
from openpyxl import load_workbook
from pydantic import ValidationError
from ts_build import BuildError, Finding, Row, build, qc_rows
from ts_codes import Dictionaries
from ts_inputs import Params, StudyConfig, load_config
from ts_output import ibm_float, xlsx_bytes, xpt_bytes
from ts_reference import REFERENCE, load_cards

STUDY = Path(__file__).parent / "fixtures/skill/study-synthetic"
CARDS = {c.tsparmcd: c for c in load_cards(REFERENCE / "parameters.yaml")}


def raw_params():
    return json.loads((STUDY / "params.json").read_text())


def config(**changes):
    base = load_config(STUDY / "study_config.yaml").model_dump()
    return StudyConfig.model_validate(base | changes)


def run(params=None, **config_changes):
    return build(Params.model_validate(params or raw_params()), config(**config_changes))


def with_value(code, **changes):
    params = raw_params()
    for value in params["values"]:
        if value["tsparmcd"] == code:
            value.update(changes)
    return params


def without(code):
    params = raw_params()
    params["values"] = [v for v in params["values"] if v["tsparmcd"] != code]
    return params


def errors(params=None, **config_changes):
    with pytest.raises(BuildError) as caught:
        run(params, **config_changes)
    return {(f.code, f.tsparmcd) for f in caught.value.findings}


def flags(dataset):
    return {(r.tsparmcd, "; ".join(r.reasons)) for r in dataset.rows if r.status == "FLAG"}


def test_synthetic_study_matches_expected_ts_and_is_byte_stable():
    dataset = run()
    content = xlsx_bytes(dataset)
    assert content == xlsx_bytes(run())
    sheet = load_workbook(io.BytesIO(content))["TS"]
    actual = [
        ["" if v is None else str(v) for v in row] for row in sheet.iter_rows(values_only=True)
    ]
    with (STUDY / "expected-ts.csv").open(newline="") as f:
        assert actual == list(csv.reader(f))
    assert (dataset.tier1_covered, dataset.tier1_total) == (37, 38)
    assert flags(dataset) == {
        ("SENDTC", "Missing from study_config.yaml"),
        ("INDIC", "SNOMED code not verified"),
    }
    notes = load_workbook(io.BytesIO(content))["Notes"]
    assert [r[2] for r in notes.iter_rows(min_row=2, max_row=3, values_only=True)] == ["FLAG"] * 2


def test_xpt_reads_back_with_an_independent_reader(tmp_path):
    dataset = run()
    path = tmp_path / "ts.xpt"
    path.write_bytes(xpt_bytes(dataset))
    assert xpt_bytes(dataset) == path.read_bytes()
    frame = pd.read_sas(path, format="xport", encoding="utf-8")
    sheet = load_workbook(io.BytesIO(xlsx_bytes(dataset)))["TS"]
    rows = list(sheet.iter_rows(values_only=True))
    assert list(frame.columns) == list(rows[0])
    for (_, record), expected in zip(frame.iterrows(), rows[1:], strict=True):
        for name, value in zip(rows[0], expected, strict=True):
            actual = record[name]
            assert (int(actual) if name == "TSSEQ" else actual or None) == value


@pytest.mark.parametrize(
    ("value", "encoded"),
    [(1.0, "4110000000000000"), (2.0, "4120000000000000"), (0.5, "4080000000000000"),
     (-1.0, "C110000000000000"), (0.0, "0000000000000000")],
)  # fmt: skip
def test_ibm_float(value, encoded):
    assert ibm_float(value).hex().upper() == encoded


def test_long_text_splits_between_words_without_edge_blanks():
    from ts_build import split_text

    text = " ".join(["word"] * 120)  # 599 characters
    parts = split_text(text)
    assert [len(p) for p in parts] == [199, 199, 199]
    assert all(p == p.strip() for p in parts)
    assert " ".join(parts) == text
    assert split_text("short") == ("short",)
    with pytest.raises(ValueError, match="no word boundary"):
        split_text("x" * 201)


def test_codes_from_the_wrong_codelist_or_params_are_rejected():
    assert ("CODE_LOOKUP", "TBLIND") in errors(with_value("TBLIND", tsval="PLACEBO"))
    params = with_value("THERAREA", external_code="C49656", code_source="memory")
    assert ("CODE_NOT_EXTERNAL", "THERAREA") in errors(params)


def test_whitespace_is_trimmed_at_input_and_rejected_in_rows():
    params = Params.model_validate(with_value("TBLIND", tsval=" DOUBLE BLIND\n"))
    assert [v.tsval for v in params.values if v.tsparmcd == "TBLIND"] == ["DOUBLE BLIND"]
    found: list[Finding] = []
    rows = [Row("TBLIND", "Trial Blinding Schema", 1, "DOUBLE BLIND", tsvalcd="C15228",
                tsvcdref="CDISC CT", tsgrpid="A ")]  # fmt: skip
    qc_rows(rows, CARDS, Params(schema_version="1", values=[]), Dictionaries(), found)
    assert [f.code for f in found] == ["WHITESPACE"]


def test_coded_value_without_code_or_from_another_codelist():
    found: list[Finding] = []
    rows = [
        Row("TBLIND", "Trial Blinding Schema", 1, "DOUBLE BLIND"),
        Row("TCNTRL", "Control Type", 1, "PLACEBO", tsvalcd="C49656", tsvcdref="CDISC CT"),
    ]
    qc_rows(rows, CARDS, Params(schema_version="1", values=[]), Dictionaries(), found)
    assert [(f.code, f.tsparmcd) for f in found] == [
        ("CODED_WITHOUT_CODE", "TBLIND"),
        ("CODELIST", "TCNTRL"),
    ]


def test_narms_must_match_listed_arms():
    params = raw_params()
    params["arms"].append("Synthamab 20 mg")
    assert ("NARMS", "NARMS") in errors(params)


def test_actsub_far_above_plansub_is_flagged():
    assert ("ACTSUB", "ACTSUB 500 is far above PLANSUB 120") in flags(run(actsub=500))


def test_missing_tier1_and_dependencies_become_flag_rows():
    dataset = run(without("TBLIND"))
    assert ("TBLIND", "Tier 1 parameter not supplied in params.json") in flags(dataset)
    dataset = run(without("TRT"))
    assert ("TRT", "Required because STYPE = INTERVENTIONAL") in flags(dataset)
    params = without("TDIGRP")
    assert ("TDIGRP", "Required because HLTSUBJI = N") in flags(run(params))


def test_input_contract_errors():
    assert ("PARAMETER_NOT_ALLOWED", "DOSE") in errors(tier3=["RANDOM"])
    assert ("NULL_FLAVOR", "AGEMIN") in errors(with_value("AGEMIN", tsval=None, tsvalnf="NI"))
    assert ("FORMAT", "AGEMIN") in errors(with_value("AGEMIN", tsval="18 years"))
    assert ("FORMAT", "SSTDTC") in errors(sstdtc="2026-02-30")
    assert ("DEFAULT", "SEXPOP") in errors(with_value("SEXPOP", tsval="F"))
    assert ("CT_RELEASE", "") in errors(ct_release="2025-09-26")  # no file given for it
    params = raw_params()
    params["values"].append(copy.deepcopy(params["values"][4]))  # second TPHASE
    assert ("NOT_MULTIPLE", "TPHASE") in errors(params)
    assert ("LONG_TEXT", "OBJPRIM") in errors(with_value("OBJPRIM", tsval="X" * 201))
    with pytest.raises(ValidationError, match="page and quote"):
        Params.model_validate(with_value("TBLIND", quote=None))


def test_cli_writes_nothing_on_error(tmp_path, capsys):
    from build_ts import main

    params = tmp_path / "params.json"
    params.write_text(json.dumps(with_value("TBLIND", tsval="PLACEBO")))
    output = tmp_path / "ts.xlsx"
    code = main(["--params", str(params), "--config", str(STUDY / "study_config.yaml"),
                 "--text", str(STUDY / "protocol.txt"), "--output", str(output)])  # fmt: skip
    assert code == 2 and not output.exists()
    assert json.loads(capsys.readouterr().out)["errors"][0]["code"] == "CODE_LOOKUP"
