"""make_config.py: answers + registry record -> study_config.yaml with a source per value."""

import json
from pathlib import Path

import pytest
import registry
import yaml
from make_config import DEFAULT_KEYS, main
from test_skill_ct import OLD, terminology
from ts_inputs import StudyConfig, load_config
from ts_reference import REFERENCE

FIXTURE = Path(__file__).parent / "fixtures/registry/NCT04074161.json"
CUTOFF = ["--cutoff-date", "2021-05-01", "--cutoff-desc", "PRIMARY ANALYSIS"]


@pytest.fixture
def out(tmp_path):
    return tmp_path / "study/study_config.yaml"


@pytest.fixture
def record(tmp_path):
    path = tmp_path / "study/registry.json"
    assert registry.main(["--registry-file", str(FIXTURE), "--out", str(path)]) == 0
    return path


def make(out, *args):
    return main(["--out", str(out), *map(str, args)])


def message(capsys):
    return json.loads(capsys.readouterr().out)["errors"][0]["message"]


def test_answers_registry_and_defaults_each_name_their_source(out, record):
    assert make(out, "--studyid", "S-1", "--registry", record, "--duns", "123456789") == 0
    config = load_config(out)
    assert (config.studyid, config.sponsor_duns) == ("S-1", "123456789")
    assert (config.actsub, config.fcntry, config.ongosind) == (338, ["USA"], "N")
    assert (config.sdtmver, config.sdtigver, config.ct_release) == ("2.0", "3.4", "2026-09-25")
    assert config.regid[0].id == "NCT04074161"
    assert config.pipind is None and config.pdpstind is None
    assert config.sources["sponsor_duns"] == "user answer"
    assert config.sources["actsub"].startswith("ClinicalTrials.gov NCT04074161, field design")
    assert all(config.sources[key] == "default" for key in DEFAULT_KEYS)
    assert list(config.flags) == ["sstdtc"]
    for line in out.read_text().splitlines()[2:]:
        if not line.startswith((" ", "file_sha256", "sources", "flags")):
            assert "  # " in line, line


def test_same_inputs_give_the_same_bytes_and_a_rerun_changes_nothing(out, record):
    args = ["--studyid", "S-1", "--registry", record, *CUTOFF]
    assert make(out, *args) == 0
    first = out.read_bytes()
    assert make(out) == 0 and out.read_bytes() == first
    out.unlink()
    assert make(out, *args) == 0 and out.read_bytes() == first


def test_no_answers_at_all(out):
    assert make(out) == 0
    config = load_config(out)
    assert config.studyid is None and config.regid == [] and config.external_codes == {}


def test_existing_values_stay_unless_the_user_answers_again(out, record, capsys):
    out.parent.mkdir(exist_ok=True)
    codes = {"INDIC": [{"tsval": "X", "code": "100000001"}]}
    written = {"studyid": "S-1", "actsub": 300, "pipind": "N", "external_codes": codes}
    out.write_text("# my note\n" + yaml.safe_dump(written))
    assert make(out, "--registry", record) == 0
    config = load_config(out)
    assert (config.actsub, config.pipind, config.sendtc) == (300, "N", "2021-05-11")
    assert config.external_codes["INDIC"][0].code == "100000001"
    assert config.sources["actsub"] == "existing study_config.yaml"
    assert "# my note" in out.with_suffix(".yaml.bak").read_text()
    capsys.readouterr()
    assert make(out, "--studyid", "S-2") == 0
    assert "Changed studyid: S-1 -> S-2" in capsys.readouterr().out


def test_a_new_cutoff_updates_ongosind_and_flags_a_later_end_date(out, record):
    assert make(out, "--registry", record) == 0
    assert load_config(out).ongosind == "N"
    assert make(out, *CUTOFF) == 0
    config = load_config(out)
    assert config.ongosind == "Y" and "after the data cutoff" in config.flags["sendtc"]
    assert make(out, "--cutoff-date", "2021-06-01") == 0
    config = load_config(out)
    assert config.ongosind == "N" and "sendtc" not in config.flags


@pytest.mark.parametrize("suffix", [".txt", ".xlsx"])
def test_uploaded_ct(out, tmp_path, suffix):
    file = terminology(tmp_path / f"upload{suffix}", f"SDTM CT {OLD}")
    assert make(out, "--ct-file", file) == 0
    config = load_config(out)
    assert config.ct_release == OLD and config.ct_file.resolve() == file.resolve()
    assert config.sources["ct_release"] == f"upload{suffix}, release stated in the file"
    assert (out.parent / f"ct/sdtm-ct-{OLD}.csv").exists()


def test_a_changed_or_missing_file_stops(out, tmp_path, capsys):
    file = terminology(tmp_path / f"{OLD}.txt")
    assert make(out, "--ct-file", file) == 0
    file.write_text(file.read_text() + "\n")
    with pytest.raises(ValueError, match=f"{OLD}.txt changed"):
        load_config(out)
    capsys.readouterr()
    assert make(out) == 2 and f"{OLD}.txt changed" in message(capsys)
    assert make(out, "--ct-file", file) == 0  # giving the file again accepts it
    file.unlink()
    with pytest.raises(ValueError, match="is missing"):
        load_config(out)


@pytest.mark.parametrize(
    "args, text",
    [
        (["--duns", "12"], "not 9 digits"),
        (["--cutoff-date", "2026-02-30"], "not a date"),
        (["--sdtigver", "3.5"], "sdtigver: '3.5' is not a term"),
        (["--ct-release", OLD], "is not bundled"),
        (["--ct-file", "none.txt"], "does not exist"),
        (["--tier3", "DOSE,TITLE"], "TITLE has no Tier 3 card"),
    ],
)
def test_invalid_answers_write_nothing(out, capsys, args, text):
    assert make(out, *args) == 2
    assert text in message(capsys) and not out.exists()


def test_every_invalid_answer_is_listed(out, capsys):
    assert make(out, "--duns", "12", "--cutoff-date", "May") == 2
    text = message(capsys)
    assert "9 digits" in text and "May" in text


def test_intake_questions_match_the_script(capsys):
    questions = yaml.safe_load((REFERENCE / "intake.yaml").read_text())
    with pytest.raises(SystemExit):
        main(["--help"])
    options = capsys.readouterr().out
    assert len({q["id"] for q in questions}) == len(questions)
    for question in questions:
        assert {"id", "ask", "default", "upload", "option"} <= set(question)
        assert all(option in options for option in question["option"]), question["id"]


def test_template_documents_every_field():
    template = yaml.safe_load((REFERENCE.parent / "templates/study_config.yaml").read_text())
    assert set(template) == set(StudyConfig.model_fields)
