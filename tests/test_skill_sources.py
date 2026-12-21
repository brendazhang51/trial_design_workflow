"""Where each row's value came from, which source wins, and the registry check."""

import json

import pytest
from build_ts import main
from openpyxl import load_workbook
from test_skill_build import STUDY, config, raw_params, run, with_value
from ts_build import build
from ts_inputs import Params

REGISTRY = "ClinicalTrials.gov NCT00000000, field x, retrieved 2026-12-21"


def rows(dataset, code):
    return [r for r in dataset.rows if r.tsparmcd == code]


@pytest.mark.parametrize(
    "source, status",
    [("user answer", "user"), (REGISTRY, "registry"), (None, "config"), ("default", "default")],
)
def test_status_names_the_source(source, status):
    dataset = run(sources={"actsub": source} if source else {})
    assert rows(dataset, "ACTSUB")[0].status == status


def test_registry_keeps_other_protocol_ids_and_the_quote_of_its_own():
    params = raw_params()
    entry = next(v for v in params["values"] if v["tsparmcd"] == "REGID")
    params["values"].append(entry | {"tsval": "2026-000000-00", "reference": "EudraCT"})
    ids = [{"id": "NCT00000000", "reference": "ClinicalTrials.gov"}]
    found = rows(run(params, regid=ids, sources={"regid": REGISTRY}), "REGID")
    assert [(r.tsval, r.tsvcdref, r.status) for r in found] == [
        ("NCT00000000", "ClinicalTrials.gov", "registry"),
        ("2026-000000-00", "EudraCT", "ok"),
    ]
    assert found[0].quote == entry["quote"] and found[0].rule == REGISTRY


def test_a_replaced_protocol_value_is_named():
    params = raw_params()
    params["values"].append(
        {"tsparmcd": "ACTSUB", "tsval": "99", "status": "derived", "rule": "stated"}
    )
    row = rows(run(params, sources={"actsub": "user answer"}), "ACTSUB")[0]
    assert (row.tsval, row.rule) == ("118", "user answer; replaces protocol value 99")


def test_a_default_setting_does_not_replace_the_protocol():
    params = raw_params()
    params["values"].append(
        {"tsparmcd": "SDTIGVER", "tsval": "3.3", "status": "derived", "rule": "stated"}
    )
    dataset = run(params, sdtigver="3.4", sources={"sdtigver": "default"})
    assert [r.tsval for r in rows(dataset, "SDTIGVER")] == ["3.3"]


def test_config_flags_reach_their_rows():
    dataset = run(flags={"sstdtc": "confirm the date"})
    assert rows(dataset, "SSTDTC")[0].reasons == ["confirm the date"]
    assert rows(dataset, "SSTDTC")[0].tsval == "2026-01-12"


def test_registry_check_notes_differences_without_flagging(tmp_path):
    record = tmp_path / "registry.json"
    checks = {
        "TPHASE": {"registry": "PHASE3", "accept": ["PHASE III TRIAL"]},
        "TBLIND": {"registry": "QUADRUPLE", "accept": ["DOUBLE BLIND"]},
    }
    record.write_text(json.dumps({"checks": checks}))
    dataset = run(registry_file=record)
    phase, blind = rows(dataset, "TPHASE")[0], rows(dataset, "TBLIND")[0]
    assert (phase.registry_check, phase.status, phase.tsval) == (
        "registry: PHASE3", "ok", "PHASE II TRIAL",
    )  # fmt: skip
    assert blind.registry_check is None
    assert dataset.flags == run().flags


def test_summary_and_notes_show_the_sources(tmp_path, capsys):
    output = tmp_path / "ts.xlsx"
    args = ["--params", STUDY / "params.json", "--config", STUDY / "study_config.yaml"]
    args += ["--text", STUDY / "protocol.txt", "--output", output]
    assert main([str(a) for a in args]) == 0
    assert "Sources: protocol " in capsys.readouterr().out
    header = next(load_workbook(output)["Notes"].iter_rows(values_only=True))
    assert header[-1] == "Registry check"


def test_flagged_protocol_values_still_count_as_protocol():
    params = with_value("TPHASE", status="flag", flag_reason="conflict")
    before, after = run(), build(Params.model_validate(params), config())
    assert before.sources == after.sources
