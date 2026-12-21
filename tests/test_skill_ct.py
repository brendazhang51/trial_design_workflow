"""CT releases other than the bundled one: read from the file the user uploads."""

import csv
import json
import socket
from pathlib import Path

import pytest
from build_ts import main
from openpyxl import Workbook, load_workbook
from ts_build import BuildError, build
from ts_ct import CT_COLUMNS, STANDARD, CTFileError, load_ct, write_subset
from ts_inputs import Params, StudyConfig, load_config
from ts_reference import REFERENCE, load_cards, sha256_file

STUDY = Path(__file__).parent / "fixtures/skill/study-synthetic"
OLD = "2025-03-28"
DROPPED = "C160926"  # FDA technical specifications: pretend the old release lacks it
CODELISTS = {c.codelist for c in load_cards(REFERENCE / "parameters.yaml") if c.codelist}
HEADER = [
    "Code", "Codelist Code", "Codelist Extensible (Yes/No)", "Codelist Name",
    "CDISC Submission Value", "CDISC Synonym(s)", "CDISC Definition", "NCI Preferred Term",
]  # fmt: skip


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*_args, **_kwargs):
        raise AssertionError("CT handling must not use the network")

    monkeypatch.setattr(socket, "socket", refuse)


def bundled_rows():
    sources = json.loads((REFERENCE / "sources.json").read_text())
    with (REFERENCE / sources["ct"]["file"]).open(newline="") as f:
        return list(csv.DictReader(f))


def terminology(path: Path, standard=None, drop=(DROPPED,), change=lambda row: row) -> Path:
    """A synthetic file in the NCI EVS layout: a row per codelist, then its terms."""
    rows = [change(dict(r)) for r in bundled_rows() if r["codelist"] not in drop]
    rows = [r for r in rows if r]
    heads = {r["codelist"]: r for r in rows}
    table = [
        [code, "", r["extensible"], r["codelist_name"], code, "", "", r["codelist_name"]]
        for code, r in heads.items()
    ]
    table += [
        [r["code"], r["codelist"], "", r["codelist_name"], r["submission_value"], r["synonyms"],
         'A "quoted" definition', r["preferred_term"]]
        for r in rows
    ]  # fmt: skip
    header = HEADER + ([STANDARD] if standard else [])
    table = [header, *(row + ([standard] if standard else []) for row in table)]
    if path.suffix == ".xlsx":
        book = Workbook()
        book.active.title = "Terminology"
        for row in table:
            book.active.append([cell or None for cell in row])
        book.save(path)
    else:
        path.write_text("".join("\t".join(row) + "\n" for row in table), encoding="utf-8")
    return path


def run(ct_file, **changes):
    base = load_config(STUDY / "study_config.yaml").model_dump()
    config = StudyConfig.model_validate(base | {"ct_release": None, "ct_file": ct_file} | changes)
    params = Params.model_validate(json.loads((STUDY / "params.json").read_text()))
    return build(params, config)


def rows_of(dataset, code):
    return [r for r in dataset.rows if r.tsparmcd == code]


@pytest.mark.parametrize("suffix", [".txt", ".xlsx"])
def test_build_uses_the_uploaded_release(tmp_path, suffix):
    file = terminology(tmp_path / f"upload{suffix}", f"SDTM CT {OLD}")
    output = tmp_path / "out/ts.xlsx"
    args = ["--params", str(STUDY / "params.json"), "--text", str(STUDY / "protocol.txt")]
    config = tmp_path / "study_config.yaml"
    config.write_text(
        (STUDY / "study_config.yaml").read_text().replace("2026-09-25", OLD)
        + f"ct_file: upload{suffix}\n"  # relative to the config, not the current folder
    )
    args += ["--config", str(config), "--output", str(output)]
    assert main(args) == 0
    first = output.read_bytes()
    assert main(args) == 0 and output.read_bytes() == first
    book = load_workbook(output)
    header, *rows = book["TS"].iter_rows(values_only=True)
    records = [dict(zip(header, r, strict=True)) for r in rows]
    versions = {r["TSVCDVER"] for r in records if r["TSVCDREF"] == "CDISC CT"}
    assert versions == {OLD}
    about = list(book["Notes"].iter_rows(values_only=True))[-1]
    assert about[5] == f"Codes from CDISC CT {OLD} (upload{suffix}, release stated in the file)"
    manifest = json.loads((tmp_path / f"out/ct/sdtm-ct-{OLD}.json").read_text())
    assert manifest["source_sha256"] == sha256_file(file)
    assert manifest["sha256"] == sha256_file(tmp_path / "out/ct" / manifest["file"])


def test_no_file_uses_the_bundled_release_and_says_so():
    assert run(None).ct == (
        "CDISC CT 2026-09-25 (bundled with the skill; no CT file was given)"
    )  # fmt: skip


def test_labels_and_codes_come_from_the_uploaded_release(tmp_path):
    def change(row):
        if row["submission_value"] == "Trial Title":
            row["submission_value"] = "Synthetic New Label"
        if (row["codelist"], row["submission_value"]) == ("C66742", "Y"):
            row["code"] = "C99999999"
        return row

    dataset = run(terminology(tmp_path / f"{OLD}.txt", change=change))
    assert rows_of(dataset, "TITLE")[0].tsparm == "Synthetic New Label"
    assert {r.tsvalcd for r in dataset.rows if r.tsval == "Y"} == {"C99999999"}


def test_what_an_older_release_lacks_is_flagged(tmp_path):
    def change(row):
        gone = {("C66738", "HLTSUBJI"), ("C66788", "ISO 3166")}
        return None if (row["codelist"], row["submission_value"]) in gone else row

    dataset = run(terminology(tmp_path / f"{OLD}.txt", change=change), fdatchsp=["SDTM"])
    for code, reason in {
        "FDATCHSP": f"codelist {DROPPED} is not in CT {OLD}",
        "HLTSUBJI": f"TSPARMCD is not in CT {OLD}",
        "FCNTRY": f"TSVCDREF ISO 3166 is not in DICTNAM of CT {OLD}; confirm",
    }.items():
        rows = rows_of(dataset, code)
        assert rows and all(r.status == "FLAG" and reason in r.reasons for r in rows), code


def test_a_term_the_release_lacks_is_an_error(tmp_path):
    file = terminology(
        tmp_path / f"{OLD}.txt",
        change=lambda r: None if (r["codelist"], r["submission_value"]) == ("C66742", "N") else r,
    )
    with pytest.raises(BuildError) as caught:
        run(file)
    assert "CODE_LOOKUP" in {f.code for f in caught.value.findings}


@pytest.mark.parametrize(
    "name, standard, stated_by_user, source",
    [
        ("terms.txt", f"SDTM CT {OLD}", None, "release stated in the file"),
        (f"SDTM Terminology {OLD}.txt", None, None, "release date in the file name"),
        ("terms.txt", None, OLD, "release stated by user"),
    ],
)
def test_how_the_release_is_known(tmp_path, name, standard, stated_by_user, source):
    ct = load_ct(terminology(tmp_path / name, standard), CODELISTS, stated_by_user)
    assert (ct.release, ct.manifest["release_source"]) == (OLD, source)


@pytest.mark.parametrize(
    "name, standard, stated_by_user, message",
    [
        ("terms.txt", None, None, "does not say which CT release"),
        ("terms.txt", f"SDTM CT {OLD}", "2024-12-20", "ct_release is 2024-12-20"),
        (f"SDTM {OLD}.txt", None, "2024-12-20", "ct_release is 2024-12-20"),
        ("terms.txt", f"ADaM CT {OLD}", None, "is not one SDTM CT release"),
        ("terms.csv", None, None, "not a .txt or .xlsx"),
    ],
)
def test_unusable_release_is_refused(tmp_path, name, standard, stated_by_user, message):
    with pytest.raises(CTFileError, match=message):
        load_ct(terminology(tmp_path / name, standard), CODELISTS, stated_by_user)


def test_files_that_are_not_terminology_are_refused(tmp_path):
    notes = tmp_path / f"notes {OLD}.txt"
    notes.write_text("a\tb\n1\t2\n")
    fake = tmp_path / f"web page {OLD}.xlsx"
    fake.write_text("<!doctype html>")
    structural = terminology(tmp_path / f"part {OLD}.txt", drop=("C66738",))
    missing = tmp_path / f"none {OLD}.txt"
    for path, message in [
        (notes, "does not fit the header|not an SDTM Terminology"),
        (fake, "not a readable .xlsx"),
        (structural, "C66738 TSPARMCD"),
        (missing, "does not exist"),
    ]:
        with pytest.raises(CTFileError, match=message) as caught:
            load_ct(path, CODELISTS)
        assert "ownload" not in str(caught.value)


def test_spreadsheet_quoting_in_a_text_file(tmp_path):
    file = terminology(tmp_path / f"{OLD}.txt", drop=())
    plain = load_ct(file, CODELISTS)
    lines = file.read_text().splitlines()
    quoted = [
        "\t".join('"' + c.replace('"', '""') + '"' if c else c for c in line.split("\t"))
        for line in lines
    ]
    file.write_text("\r\n".join(quoted) + "\r\n")
    assert load_ct(file, CODELISTS).rows == plain.rows


def test_subset_of_the_bundled_release_is_the_bundled_file(tmp_path):
    file = terminology(tmp_path / "ct.xlsx", "SDTM CT 2026-09-25", drop=())
    ct = load_ct(file, CODELISTS)
    written = write_subset(ct, tmp_path / "ct")
    assert list(ct.rows[0]) and set(ct.rows[0]) == set(CT_COLUMNS)
    assert written.read_bytes() == (REFERENCE / "ct/sdtm-ct-2026-09-25.csv").read_bytes()
