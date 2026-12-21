"""ClinicalTrials.gov record -> proposed TS values and cross-checks. No network."""

import copy
import json
from pathlib import Path

import pytest
import registry
from registry import RegistryError, disagreement, match_org_id, ongoing, propose
from ts_codes import Dictionaries

FIXTURE = Path(__file__).parent / "fixtures/registry/NCT04074161.json"
DICTIONARIES = Dictionaries()


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*_args, **_kwargs):
        raise OSError("network is off in tests")

    monkeypatch.setattr(registry.urllib.request, "urlopen", refuse)


def record(**modules):
    study = json.loads(FIXTURE.read_text())
    for name, changes in modules.items():
        study["protocolSection"][name] = study["protocolSection"][name] | changes
    return study


def proposed(study):
    result = propose(study, "retrieved 2026-12-21", DICTIONARIES)
    values = {}
    for value in result["values"]:
        values.setdefault(value["tsparmcd"], []).append(value["tsval"])
    return values, result


def test_real_record():
    values, result = proposed(record())
    assert values == {
        "REGID": ["NCT04074161"],
        "FCNTRY": ["USA"],
        "ACTSUB": ["338"],
        "SENDTC": ["2021-05-11"],
        "SSTDTC": ["2019-09-11"],
    }
    assert list(result["flags"]) == ["SSTDTC"] and "RFICDTC" in result["flags"]["SSTDTC"]
    assert result["values"][0]["source"] == (
        "ClinicalTrials.gov NCT04074161, field identificationModule.nctId, retrieved 2026-12-21"
    )
    assert all(v["source"].startswith("ClinicalTrials.gov NCT04074161") for v in result["values"])


def test_estimated_or_partial_facts_are_left_out():
    study = record(
        designModule={"enrollmentInfo": {"count": 300, "type": "ESTIMATED"}},
        statusModule={
            "completionDateStruct": {"date": "2027-05-11", "type": "ESTIMATED"},
            "startDateStruct": {"date": "2026-09", "type": "ACTUAL"},
        },
        contactsLocationsModule={"locations": []},
    )
    values, result = proposed(study)
    assert values == {"REGID": ["NCT04074161"]} and result["flags"] == {}
    assert result["checks"]["PLANSUB"] == {"registry": "300", "accept": ["300"]}


def test_countries_are_unique_and_unknown_names_are_flagged():
    places = [{"country": c} for c in ("Canada", "United States", "Canada", "Atlantis")]
    values, result = proposed(record(contactsLocationsModule={"locations": places}))
    assert values["FCNTRY"] == ["CAN", "USA"]
    assert result["flags"]["FCNTRY"].endswith("list: Atlantis")


def test_other_registry_ids_name_their_registry():
    ids = [
        {"id": "2026-000000-00", "type": "EUDRACT_NUMBER"},
        {"id": "2026-500000-00-00", "type": "CTIS"},
        {"id": "U1111", "type": "OTHER"},
    ]
    _, result = proposed(record(identificationModule={"secondaryIdInfos": ids}))
    found = [(v["tsval"], v["reference"]) for v in result["values"] if v["tsparmcd"] == "REGID"]
    assert found[1:] == [("2026-000000-00", "EudraCT"), ("2026-500000-00-00", "CTIS")]
    assert {name for _, name in found} <= DICTIONARIES.dictnam


def test_check_terms_are_ct_submission_values():
    lists = {
        "C66737": registry.PHASES, "C66735": registry.MASKING, "C99076": registry.MODELS,
        "C66732": registry.SEXES, "C66742": registry.ALLOCATION,
    }  # fmt: skip
    for codelist, mapping in lists.items():
        terms = {t.value for t in DICTIONARIES.terms[codelist]}
        assert {v for accepted in mapping.values() for v in accepted} <= terms


def test_disagreement_is_a_note_only_when_values_differ():
    _, result = proposed(record())
    checks = result["checks"]
    assert disagreement(checks["TPHASE"], ["PHASE IIIB TRIAL"]) is None
    assert disagreement(checks["TPHASE"], ["PHASE II TRIAL"]) == "registry: PHASE3"
    assert disagreement(checks["AGEMAX"], ["PINF"]) is None
    assert disagreement(checks["SPONSOR"], ["novo  nordisk a/s"]) is None
    assert disagreement(checks["NARMS"], ["3"]) == "registry: 4 arm groups"
    assert disagreement(checks["NARMS"], []) is None and disagreement(None, ["3"]) is None


@pytest.mark.parametrize(
    "status, completion, cutoff, answer",
    [
        ("COMPLETED", {"date": "2021-05-11", "type": "ACTUAL"}, None, "N"),
        ("RECRUITING", {}, None, "Y"),
        ("UNKNOWN", {}, None, None),
        ("SUSPENDED", {}, None, None),
        ("COMPLETED", {"date": "2021-05-11", "type": "ACTUAL"}, "2021-03-01", "Y"),
        ("COMPLETED", {"date": "2021-05-11", "type": "ACTUAL"}, "2021-05-11", "N"),
        ("COMPLETED", {"date": "2021-05", "type": "ACTUAL"}, "2021-05-20", None),
        ("COMPLETED", {"date": "2021-05", "type": "ACTUAL"}, "2021-04-20", "Y"),
        ("COMPLETED", {}, "2021-04-20", None),
        ("RECRUITING", {"date": "2027-05-11", "type": "ESTIMATED"}, "2026-06-30", "Y"),
        ("WITHDRAWN", {}, "2026-06-30", "N"),
    ],
)
def test_ongoing(status, completion, cutoff, answer):
    result = ongoing({"status": status, "completion": completion}, cutoff)
    assert (result and result[0]) == answer


def found(nct, org_id, *secondary):
    ids = {"nctId": nct, "orgStudyIdInfo": {"id": org_id}}
    ids["secondaryIdInfos"] = [{"id": s} for s in secondary]
    return {"protocolSection": {"identificationModule": ids}}


def test_org_id_needs_one_exact_match():
    one, two = found("NCT00000001", "ABC-1"), found("NCT00000002", "ABC-12", "ABC-1X")
    assert match_org_id({"studies": [one, two]}, "ABC-1") == "NCT00000001"
    assert match_org_id({"studies": [one, two]}, "ABC-1X") == "NCT00000002"
    with pytest.raises(RegistryError, match="not found"):
        match_org_id({"studies": [two]}, "ABC-1")
    with pytest.raises(RegistryError, match="ambiguous"):
        match_org_id({"studies": [one, found("NCT00000003", "ABC-1")]}, "ABC-1")
    with pytest.raises(RegistryError, match="ambiguous"):
        match_org_id({"studies": [one], "nextPageToken": "x"}, "ABC-1")


def test_cli_offline(tmp_path, capsys):
    out = tmp_path / "work/registry.json"
    assert registry.main(["--registry-file", str(FIXTURE), "--out", str(out)]) == 0
    first = out.read_bytes()
    assert (out.parent / "registry-raw.json").read_bytes() == FIXTURE.read_bytes()
    assert registry.main(["--registry-file", str(FIXTURE), "--out", str(out)]) == 0
    assert out.read_bytes() == first
    capsys.readouterr()


@pytest.mark.parametrize("content", ["<html>", "[]", "{}", '{"protocolSection": {"x": 1}}'])
def test_unusable_saved_files_are_reported(tmp_path, capsys, content):
    saved, out = tmp_path / "saved.json", tmp_path / "registry.json"
    saved.write_text(content)
    assert registry.main(["--registry-file", str(saved), "--out", str(out)]) == 2
    assert not out.exists() and "--registry-file" in capsys.readouterr().out


def test_unexpected_structure_is_reported_not_raised(tmp_path, capsys):
    study = copy.deepcopy(record())
    study["protocolSection"]["designModule"] = "text"
    saved = tmp_path / "saved.json"
    saved.write_text(json.dumps(study))
    assert registry.main(["--registry-file", str(saved), "--out", str(tmp_path / "r.json")]) == 2
    assert "expected structure" in capsys.readouterr().out


@pytest.mark.parametrize("which", [["--nct", "NCT04074161"], ["--org-id", "ABC-1"]])
def test_no_network_ends_in_the_offline_route(tmp_path, capsys, which):
    assert registry.main([*which, "--out", str(tmp_path / "r.json")]) == 2
    assert "cannot be reached" in capsys.readouterr().out
