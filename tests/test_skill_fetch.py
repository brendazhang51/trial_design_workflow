"""CT releases other than the bundled one: download, verify, cache, and build with them.

No network: a synthetic NCI EVS file is served through a file:// URL template.
"""

import csv
import json
from pathlib import Path

import pytest
import ts_fetch
from ts_build import build
from ts_fetch import CTFetchError, ensure_ct
from ts_inputs import Params, StudyConfig, load_config
from ts_reference import REFERENCE

STUDY = Path(__file__).parent / "fixtures/skill/study-synthetic"
OLD = "2025-03-28"
DROPPED = "C160926"  # FDA technical specification codelist: pretend the old release lacks it
EVS_HEADER = [
    "Code",
    "Codelist Code",
    "Codelist Extensible (Yes/No)",
    "Codelist Name",
    "CDISC Submission Value",
    "CDISC Synonym(s)",
    "CDISC Definition",
    "NCI Preferred Term",
]


def bundled_rows():
    sources = json.loads((REFERENCE / "sources.json").read_text())
    with (REFERENCE / sources["ct"]["file"]).open(newline="") as f:
        return list(csv.DictReader(f))


def write_evs_txt(path: Path, drop: str | None = DROPPED) -> Path:
    """A tab-delimited file in the NCI EVS layout: codelist header rows, then terms."""
    rows = [r for r in bundled_rows() if r["codelist"] != drop]
    lines = ["\t".join(EVS_HEADER)]
    for codelist in sorted({r["codelist"] for r in rows}):
        first = next(r for r in rows if r["codelist"] == codelist)
        lines.append("\t".join([codelist, "", first["extensible"], first["codelist_name"],
                                codelist, "", "", first["codelist_name"]]))  # fmt: skip
    for r in rows:
        lines.append("\t".join([r["code"], r["codelist"], "", r["codelist_name"],
                                r["submission_value"], r["synonyms"], "",
                                r["preferred_term"]]))  # fmt: skip
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


@pytest.fixture
def mirror(tmp_path, monkeypatch):
    """A local 'NCI EVS archive' with one dated file, and an empty cache."""
    archive = tmp_path / "archive"
    archive.mkdir()
    write_evs_txt(archive / f"SDTM Terminology {OLD}.txt")
    monkeypatch.setenv("TS_DOMAIN_CT_URL", archive.as_uri() + "/SDTM%20Terminology%20{release}.txt")
    return tmp_path / "cache"


def codelists():
    from ts_reference import load_cards

    return {c.codelist for c in load_cards(REFERENCE / "parameters.yaml") if c.codelist}


def test_download_verifies_and_caches(mirror):
    ct = ensure_ct(OLD, codelists(), cache=mirror)
    assert ct.release == OLD and ct.missing == [DROPPED]
    assert ct.manifest["verified_by"].startswith("dated NCI EVS URL")
    assert (mirror / f"sdtm-ct-{OLD}.json").exists()
    # Second call uses the cache: works even when the source is gone.
    for f in (mirror.parent / "archive").iterdir():
        f.unlink()
    for f in mirror.glob("SDTM Terminology*"):
        f.unlink()
    assert ensure_ct(OLD, codelists(), cache=mirror).csv_path == ct.csv_path


def test_tampered_cache_is_refused(mirror):
    ct = ensure_ct(OLD, codelists(), cache=mirror)
    ct.csv_path.write_text(ct.csv_path.read_text() + "C1,X,No,C9,FAKE,,\n")
    with pytest.raises(CTFetchError, match="does not match its manifest"):
        ensure_ct(OLD, codelists(), cache=mirror)


def test_download_failure_explains_manual_route(tmp_path, monkeypatch):
    monkeypatch.setenv("TS_DOMAIN_CT_URL", (tmp_path / "none").as_uri() + "/{release}.txt")
    with pytest.raises(CTFetchError, match="--ct-file"):
        ensure_ct(OLD, codelists(), cache=tmp_path / "cache")


def test_user_file_needs_a_provable_release(tmp_path, monkeypatch):
    monkeypatch.setattr(ts_fetch, "templates", lambda: ())
    undated = write_evs_txt(tmp_path / "terminology.txt")
    with pytest.raises(CTFetchError, match="Cannot confirm"):
        ensure_ct(OLD, codelists(), ct_file=undated, cache=tmp_path / "cache")
    dated = write_evs_txt(tmp_path / f"SDTM_CT_{OLD}.txt")
    ct = ensure_ct(OLD, codelists(), ct_file=dated, cache=tmp_path / "cache")
    assert ct.manifest["verified_by"] == "release date in the file name"
    wrong = write_evs_txt(tmp_path / "SDTM_CT_2024-12-20.txt")
    with pytest.raises(CTFetchError, match="Cannot confirm"):
        ensure_ct(OLD, codelists(), ct_file=wrong, cache=tmp_path / "cache2")


def test_not_an_evs_file(tmp_path):
    bad = tmp_path / f"notes {OLD}.txt"
    bad.write_text("a\tb\n1\t2\n")
    with pytest.raises(CTFetchError, match="not an NCI EVS"):
        ensure_ct(OLD, codelists(), ct_file=bad, cache=tmp_path / "cache")


def test_bad_release_string(tmp_path):
    with pytest.raises(CTFetchError, match="must be a date"):
        ensure_ct("latest", codelists(), cache=tmp_path)


def test_build_with_older_release(mirror, monkeypatch):
    monkeypatch.setattr(ts_fetch, "CACHE", mirror)
    monkeypatch.setattr(
        ts_fetch, "ensure_ct", lambda r, c, f=None, cache=mirror: ensure_ct(r, c, f, cache)
    )
    import ts_build

    monkeypatch.setattr(ts_build, "ensure_ct", ts_fetch.ensure_ct)
    base = load_config(STUDY / "study_config.yaml").model_dump()
    cfg = StudyConfig.model_validate(base | {"ct_release": OLD, "fdatchsp": ["SDTM"]})
    params = Params.model_validate(json.loads((STUDY / "params.json").read_text()))
    dataset = build(params, cfg)
    coded = [r for r in dataset.rows if r.tsvcdref == "CDISC CT"]
    assert coded and {r.tsvcdver for r in coded} == {OLD}
    fdatchsp = [r for r in dataset.rows if r.tsparmcd == "FDATCHSP"]
    assert fdatchsp and all(r.status == "FLAG" for r in fdatchsp)
    assert "not in CT 2025-03-28" in fdatchsp[0].reasons[0]


def test_bundled_release_needs_no_network(monkeypatch):
    import ts_build

    def boom(*_, **__):
        raise AssertionError("must not fetch the bundled release")

    monkeypatch.setattr(ts_build, "ensure_ct", boom)
    params = Params.model_validate(json.loads((STUDY / "params.json").read_text()))
    build(params, load_config(STUDY / "study_config.yaml"))


def test_unreachable_release_stops_build_with_instructions(tmp_path, monkeypatch):
    import ts_build

    monkeypatch.setenv("TS_DOMAIN_CT_URL", (tmp_path / "none").as_uri() + "/{release}.txt")
    monkeypatch.setattr(
        ts_build, "ensure_ct", lambda r, c, f=None: ensure_ct(r, c, f, cache=tmp_path / "c")
    )
    base = load_config(STUDY / "study_config.yaml").model_dump()
    cfg = StudyConfig.model_validate(base | {"ct_release": OLD})
    params = Params.model_validate(json.loads((STUDY / "params.json").read_text()))
    with pytest.raises(CTFetchError, match="--ct-file"):
        build(params, cfg)
