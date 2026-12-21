"""Protocol text + saved registry record + scripted answers -> settings -> ts.xlsx. No network."""

import csv
from pathlib import Path

import build_ts
import make_config
import registry
from openpyxl import load_workbook
from test_skill_ct import OLD, terminology
from test_skill_lists import HEADER, TERM, table

FIXTURES = Path(__file__).parent / "fixtures"
STUDY = FIXTURES / "skill/study-synthetic"
EXPECTED = STUDY / "expected-intake-ts.csv"


def run(folder: Path, uploads: Path) -> bytes:
    """The steps of SKILL.md, with the user's answers as arguments."""
    record, config = folder / "registry.json", folder / "study_config.yaml"
    saved = FIXTURES / "registry/synthetic.json"
    steps = [
        (registry.main, ["--registry-file", saved, "--out", record]),
        (make_config.main, [
            "--out", config, "--studyid", "SYN-001", "--registry", record,
            "--ct-file", uploads / "ct.txt", "--snomed-file", uploads / "snomed.csv",
            "--cutoff-date", "2026-06-30", "--cutoff-desc", "PRIMARY ANALYSIS",
        ]),
        (build_ts.main, [
            "--params", STUDY / "params.json", "--config", config,
            "--text", STUDY / "protocol.txt", "--output", folder / "ts.xlsx",
        ]),
    ]  # fmt: skip
    for script, args in steps:
        assert script([str(a) for a in args]) == 0
    return (folder / "ts.xlsx").read_bytes()


def test_intake_to_workbook(tmp_path, capsys):
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    terminology(uploads / "ct.txt", f"SDTM CT {OLD}", drop=())
    table(uploads / "snomed.csv", HEADER, [TERM, "100000009", "2026-09-01"])
    first = run(tmp_path / "one", uploads)
    assert "protocol 36, registry 7, user 2, default 7" in capsys.readouterr().out
    assert run(tmp_path / "two", uploads) == first
    book = load_workbook(tmp_path / "one/ts.xlsx")
    ts = [["" if c is None else str(c) for c in r] for r in book["TS"].iter_rows(values_only=True)]
    with EXPECTED.open(newline="") as f:
        assert ts == list(csv.reader(f))
    header, *rows = book["Notes"].iter_rows(values_only=True)
    notes = [dict(zip(header, r, strict=True)) for r in rows]
    differences = {n["TSPARMCD"]: n["Registry check"] for n in notes if n["Registry check"]}
    assert differences == {"TPHASE": "registry: PHASE3"}  # the protocol says Phase 2
    flagged = {n["TSPARMCD"] for n in notes if n["Status"] == "FLAG"}
    assert {"SSTDTC", "SENDTC", "PIPIND", "PDPSTIND", "SPONSOR", "TRT"} <= flagged
    status = {n["TSPARMCD"]: n["Status"] for n in notes}
    assert (status["ACTSUB"], status["ONGOSIND"], status["DCUTDTC"]) == (
        "registry", "registry", "user",
    )  # fmt: skip
