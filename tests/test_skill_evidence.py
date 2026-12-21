"""Quotes are checked against protocol.txt, and one run reports every input error."""

import json
from pathlib import Path

import pytest
from build_ts import main
from ts_evidence import quote_findings
from ts_inputs import Params

STUDY = Path(__file__).parent / "fixtures/skill/study-synthetic"
TEXT = """=== PDF page 1 (printed n/a) ===
Synthetic study of
once-weekly   Synthamab

=== PDF page 2 (printed 7) ===
Randomized, double-blind study
continues on the next

=== PDF page 3 (printed 8) ===
page without interruption. Randomized, again.
"""


def findings(quote, page, text=TEXT, status="ok"):
    entry = {"tsparmcd": "TITLE", "tsval": "x", "status": status, "page": page, "quote": quote}
    entry |= {"rule": "r", "flag_reason": "f"}
    params = Params.model_validate({"schema_version": "1", "values": [entry]})
    return [(f.code, f.tsparmcd) for f in quote_findings(params, text)]


@pytest.mark.parametrize(
    "quote, page",
    [
        ("Synthetic study of once-weekly Synthamab", "PDF 1"),  # line break and spaces
        ("Synthetic study of\nonce-weekly   Synthamab", "PDF 1"),  # copied with its line break
        ("double-blind study", "7"),
        ("double-blind study", "PDF 2"),
        ("the next page without interruption", "7-8"),  # runs over a page break
        ("Randomized,", "8"),  # on two pages; either may be cited
    ],
)
def test_verbatim_quotes_pass(quote, page):
    assert findings(quote, page) == []


@pytest.mark.parametrize("status", ["ok", "derived", "default", "flag"])
def test_quote_not_in_the_protocol_is_an_error_for_every_status(status):
    assert findings("Randomized, open-label study", "7", status=status) == [
        ("QUOTE_NOT_FOUND", "TITLE")
    ]


def test_quote_on_another_page_is_an_error():
    assert findings("double-blind study", "8") == [("QUOTE_PAGE", "TITLE")]


def test_page_markers_are_not_quotable():
    assert findings("PDF page 2", "7") == [("QUOTE_NOT_FOUND", "TITLE")]


@pytest.mark.parametrize("quote", ["a randomised trial", "is double-blind", "random- ised"])
def test_a_hyphen_at_a_line_end_may_join_or_stay(quote):
    text = "=== PDF page 1 (printed 1) ===\na random-\nised trial that is double-\nblind\n"
    assert findings(quote, "1", text=text) == []
    assert findings("is doubleblinded", "1", text=text)


def test_text_without_page_markers_is_rejected():
    with pytest.raises(ValueError, match="protocol_text.py"):
        findings("anything", "1", text="plain text")


def run_cli(tmp_path, capsys, changes, text=True):
    params = json.loads((STUDY / "params.json").read_text())
    for value in params["values"]:
        value.update(changes.get(value["tsparmcd"], {}))
    (tmp_path / "params.json").write_text(json.dumps(params))
    output = tmp_path / "ts.xlsx"
    args = ["--params", str(tmp_path / "params.json"), "--output", str(output)]
    args += ["--config", str(STUDY / "study_config.yaml")]
    args += ["--text", str(STUDY / "protocol.txt")] if text else []
    code = main(args)
    assert output.exists() == (code == 0)
    out = capsys.readouterr().out
    return code, {(e["code"], e["tsparmcd"]) for e in json.loads(out)["errors"]} if code else out


def test_build_stops_on_a_quote_that_is_not_in_the_protocol(tmp_path, capsys):
    code, errors = run_cli(tmp_path, capsys, {"TPHASE": {"quote": "an invented quote"}})
    assert (code, errors) == (2, {("QUOTE_NOT_FOUND", "TPHASE")})


def test_build_reports_how_many_quotes_were_verified(tmp_path, capsys):
    code, out = run_cli(tmp_path, capsys, {})
    assert code == 0 and "Quotes verified: 33/33" in out


def test_build_requires_the_protocol_text(tmp_path, capsys):
    with pytest.raises(SystemExit):
        run_cli(tmp_path, capsys, {}, text=False)


def test_one_run_reports_schema_quote_and_qc_errors_together(tmp_path, capsys):
    changes = {
        "TITLE": {"page": None},
        "TPHASE": {"quote": "an invented quote"},
        "TBLIND": {"tsval": "PLACEBO"},
    }
    code, errors = run_cli(tmp_path, capsys, changes)
    assert code == 2
    assert errors == {
        ("INVALID_INPUT", "TITLE"),
        ("QUOTE_NOT_FOUND", "TPHASE"),
        ("CODE_LOOKUP", "TBLIND"),
    }
