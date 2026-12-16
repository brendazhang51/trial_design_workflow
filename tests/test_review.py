"""Step 4 synthetic review/QC acceptance, offline replay and literal Excel security."""

import io
import json
import socket
import sys

import pytest
from openpyxl import load_workbook
from pipeline_fixtures import make_inputs, make_profile

from trial_design_workflow.generation import TSGeneration, generate_ts
from trial_design_workflow.pipeline_cli import replay, run_stage
from trial_design_workflow.qc import default_policy, finding_sort, run_qc
from trial_design_workflow.review_bundle import REVIEW_FILES, main, review, write_review
from trial_design_workflow.review_excel import (
    SHEETS,
    display_parts,
    expanded_rows,
    review_tables,
    workbook_bytes,
)
from trial_design_workflow.selection import ParameterSelection, load_runtime, select_parameters
from trial_design_workflow.serialization import sha256
from trial_design_workflow.study_context import StudyContext, digest


@pytest.fixture
def case(tmp_path):
    runtime = load_runtime(make_profile(tmp_path), allow_draft=True)
    facts, context = make_inputs(tmp_path / "inputs")
    selection = select_parameters(context, runtime, allow_draft=True)
    generation = generate_ts(context, selection, runtime, allow_draft=True)
    return runtime, facts, context, selection, generation


def qc(case, *, context=None, selection=None, generation=None, policy=None):
    runtime, _, saved_context, saved_selection, saved_generation = case
    return run_qc(
        context or saved_context,
        selection or saved_selection,
        generation or saved_generation,
        runtime,
        policy or default_policy(),
        allow_draft=True,
    )


def altered_generation(generation, index=0, **changes):
    payload = generation.model_dump(mode="json")
    payload["records"][index].update(changes)
    from trial_design_workflow.generation import TSRecord

    payload["trace"][index]["record_id"] = digest(
        TSRecord.model_validate(payload["records"][index])
    )
    return TSGeneration.model_validate(payload)


def test_six_sheets_full_ts_rows_audit_evidence_and_annotations(case):
    runtime, _, context, selection, generation = case
    report = qc(case)
    content = workbook_bytes(
        context, selection, generation, runtime, report, {"purpose": "Synthetic fixture"}
    )
    workbook = load_workbook(io.BytesIO(content), data_only=False)
    assert tuple(workbook.sheetnames) == SHEETS
    draft = workbook["TS_Draft"]
    assert tuple(c.value for c in draft[2]) == generation.columns
    assert draft.max_row == len(generation.records) + 2
    assert draft["C3"].data_type == "n"  # numeric sequence, textual TS values
    assert workbook["Parameter_Audit"].max_row == len(selection.decisions) + 2
    assert workbook["Study_Facts"].max_row == len(context.facts) + 2
    for name in SHEETS:
        assert workbook[name].freeze_panes
        assert workbook[name].auto_filter.ref.startswith("A2:")
        assert not workbook[name].sheet_view.showGridLines
    rows = list(workbook["TS_Draft"].iter_rows(min_row=3, values_only=True))
    assert rows == [
        tuple(r.model_dump()[k] for k in generation.columns) for r in generation.records
    ]
    assert len(workbook["Exceptions"].data_validations.dataValidation) == 1
    validation = workbook["Exceptions"].data_validations.dataValidation[0]
    assert validation.formula1 == '"open,in_review,noted"'
    assert validation.showErrorMessage and validation.errorStyle == "stop"
    assert all(cell.data_type != "f" for sheet in workbook for row in sheet for cell in row)
    assert all(
        not cell.hyperlink or cell.hyperlink.target is None
        for sheet in workbook
        for row in sheet
        for cell in row
    )
    assert any(
        cell.hyperlink and cell.hyperlink.location.startswith("'Evidence'!")
        for row in workbook["Study_Facts"]
        for cell in row
    )
    evidence = list(workbook["Evidence"].iter_rows(min_row=3, values_only=True))
    for trace in generation.trace:
        for fact_id in trace.input_fact_ids:
            assert any(row[1] == fact_id and str(trace.tsseq) in row[3] for row in evidence)
    workbook.close()


def test_qc_recomputes_outputs_and_independently_detects_ct_and_identity(case):
    generation = case[-1]
    wrong_label = altered_generation(generation, TSPARM="Wrong label")
    assert {"GENERATION_REPLAY_MISMATCH", "PARAMETER_CODE_LABEL"} <= {
        f.code for f in qc(case, generation=wrong_label).findings
    }
    wrong_id = altered_generation(generation, STUDYID="OTHER-STUDY")
    assert "STUDY_ID_CONFLICT" in {f.code for f in qc(case, generation=wrong_id).findings}
    index = next(i for i, r in enumerate(generation.records) if r.TSPARMCD == "RANDOM")
    wrong_ct = altered_generation(generation, index, TSVALCD="NONEXISTENT")
    assert "RESPONSE_CT_MISMATCH" in {f.code for f in qc(case, generation=wrong_ct).findings}
    payload = generation.model_dump(mode="json")
    payload["trace"][0]["input_fact_hashes"][0] = "0" * 64
    assert "FACT_TRACE_HASH" in {
        f.code for f in qc(case, generation=TSGeneration.model_validate(payload)).findings
    }
    payload["trace"][0]["evidence"] = payload["trace"][1]["evidence"]
    assert "EVIDENCE_TRACE_MISMATCH" in {
        f.code for f in qc(case, generation=TSGeneration.model_validate(payload)).findings
    }


def test_selection_changes_duplicate_keys_and_missing_values_are_flagged(case):
    generation = case[-1]
    payload = case[-2].model_dump(mode="json")
    payload["decisions"][0]["decision"] = "exclude"
    report = qc(case, selection=ParameterSelection.model_validate(payload))
    assert "SELECTION_REPLAY_MISMATCH" in {f.code for f in report.findings}
    payload = generation.model_dump(mode="json")
    repeat = [i for i, r in enumerate(generation.records) if r.TSPARMCD == "REPEAT"]
    payload["trace"][repeat[1]]["cardinality_key"] = payload["trace"][repeat[0]]["cardinality_key"]
    assert "DUPLICATE_LOGICAL_KEY" in {
        f.code for f in qc(case, generation=TSGeneration.model_validate(payload)).findings
    }
    broken = generation.model_dump(mode="json")
    broken["records"][1]["TSSEQ"] = 1
    with pytest.raises(ValueError):
        TSGeneration.model_validate(broken)


def test_unreviewed_facts_and_unknown_decisions_remain_visible(case):
    runtime, _, context, _, _ = case
    payload = context.model_dump(mode="json")
    for f in payload["facts"]:
        f.update(status="needs_review", review=None, reviewed_value=None, coding=None)
    payload["identity_review"] = None
    pending = StudyContext.model_validate(payload)
    selection = select_parameters(pending, runtime, allow_draft=True)
    generation = generate_ts(pending, selection, runtime, allow_draft=True)
    report = qc(case, context=pending, selection=selection, generation=generation)
    assert not generation.records
    assert {"FACT_REVIEW_PENDING", "UNRESOLVED_PARAMETER", "STUDY_ID_REVIEW_REQUIRED"} <= {
        f.code for f in report.findings
    }
    content = workbook_bytes(pending, selection, generation, runtime, report, {})
    workbook = load_workbook(io.BytesIO(content))
    assert workbook["TS_Draft"].max_row == 2
    assert workbook["Parameter_Audit"].max_row == 13
    assert workbook["Study_Facts"].max_row == len(pending.facts) + 2
    workbook.close()


def test_policy_is_versioned_profile_bound_and_sorting_stable(case):
    policy = default_policy()
    report = qc(case)
    assert report.findings == tuple(sorted(report.findings, key=finding_sort))
    assert report.runtime_profile_sha256 == case[-2].runtime_metadata_sha256
    assert report.policy_sha256 == digest(policy)
    payload = policy.model_dump(mode="json")
    payload["version"] = "test-info"
    payload["overrides"]["DRAFT_PROFILE"] = dict(severity="info", blocking=False)
    from trial_design_workflow.qc import QCPolicy

    changed = qc(case, policy=QCPolicy.model_validate(payload))
    draft = next(f for f in changed.findings if f.code == "DRAFT_PROFILE")
    assert not draft.blocking and draft.severity == "info"
    assert changed.policy_sha256 != report.policy_sha256
    assert next(f for f in report.findings if f.code == "DRAFT_PROFILE").blocking
    del payload["families"]["structure"]
    with pytest.raises(ValueError, match="eight"):
        qc(case, policy=QCPolicy.model_validate(payload))


def test_no_exception_row_is_explicit_and_does_not_approve(case):
    runtime, _, context, selection, generation = case
    report = qc(case).model_copy(update={"findings": (), "result": "no_open_exceptions"})
    tables, _, _ = review_tables(context, selection, generation, runtime, report, {})
    assert tables["Exceptions"][0]["Code"] == "NO_OPEN_EXCEPTIONS"
    assert "review is still required" in tables["Exceptions"][0]["Message"]
    workbook_bytes(context, selection, generation, runtime, report, {})


@pytest.mark.parametrize(
    "text", ['=HYPERLINK("https://invalid","click")', "+CMD", "-1+2", "@SUM(A1)", "  =1+1"]
)
def test_source_formula_strings_remain_literal(case, text):
    runtime, _, context, selection, generation = case
    altered = altered_generation(generation, TSVAL=text)
    report = qc(case, generation=altered)
    assert any(f.code == "EXCEL_LITERAL_REQUIRED" for f in report.findings)
    content = workbook_bytes(context, selection, altered, runtime, report, {"formula_like": text})
    workbook = load_workbook(io.BytesIO(content), data_only=False)
    assert workbook["TS_Draft"]["G3"].value == text
    assert workbook["TS_Draft"]["G3"].data_type == "s"
    assert all(c.data_type != "f" for s in workbook for row in s for c in row)
    workbook.close()


def test_review_text_continuation_preserves_long_unicode_and_illegal_text(case):
    text = "😀" * 20000 + "\x00\x0b\uffff" + "end"
    parts = display_parts(text)
    assert "".join(parts) == "😀" * 20000 + "\\u0000\\u000b\\uffffend"
    assert all(len(p.encode("utf-16-le")) // 2 <= 1200 for p in parts)
    runtime, _, context, selection, generation = case
    content = workbook_bytes(
        context, selection, generation, runtime, qc(case), {"Long_Source_Note": text}
    )
    workbook = load_workbook(io.BytesIO(content))
    assert "".join(
        row[1] for row in workbook["Run_Info"].iter_rows(min_row=3, values_only=True)
    ) == "".join(parts)
    workbook.close()
    rows, _ = expanded_rows([{"id": "stable", "text": "x" * 40000}], ("id", "text"))
    assert all(row[0] == "stable" for row in rows)
    assert "".join(row[1] for row in rows) == "x" * 40000


def test_offline_review_bundle_hashes_replay_and_annotation_tamper(case, tmp_path, monkeypatch):
    runtime, facts, _, _, _ = case

    def offline(*args, **kwargs):
        raise AssertionError("Network access forbidden")

    monkeypatch.setattr(socket, "socket", offline)
    selected = tmp_path / "selected"
    run_stage(
        stage="select",
        facts=facts,
        profile=tmp_path / "standards/profile",
        output=selected,
        allow_draft_standards=True,
    )
    generated = tmp_path / "generated"
    run_stage(
        stage="generate",
        facts=selected / "study_context.json",
        runtime_profile=selected / "runtime_profile.json",
        selection=selected / "parameter_selection.json",
        output=generated,
        allow_draft_standards=True,
    )
    output = tmp_path / "review"
    assert review(manifest=generated / "run_manifest.json", output=output) == 1
    manifest = json.loads((output / "run_manifest.json").read_bytes())
    assert set(manifest["files"]) == REVIEW_FILES
    for name, expected in manifest["files"].items():
        assert sha256((output / name).read_bytes()) == expected
    assert manifest["network_used"] is False
    assert manifest["upstream_acquisition"] == "curated_inputs_acquisition_not_recorded"
    assert set(manifest["environment"]) == {"python", "pydantic", "pypdf", "openpyxl"}
    # Saved snapshots suffice even after original study/profile sources disappear.
    (facts.parent / "protocol.txt").unlink()
    (tmp_path / "standards/profile/sources/synthetic-standard.txt").unlink()
    regenerated = tmp_path / "replayed"
    assert replay(manifest=output / "run_manifest.json", output=regenerated) == 1
    for name in manifest["logical_hashes"]:
        assert (output / name).read_bytes() == (regenerated / name).read_bytes()
    with pytest.raises(ValueError, match="exists"):
        review(manifest=generated / "run_manifest.json", output=output)
    workbook = load_workbook(output / "TS_Review.xlsx")
    workbook["Exceptions"]["I3"] = "Annotation, not an approval"
    workbook.save(output / "TS_Review.xlsx")
    with pytest.raises(ValueError, match="hash mismatch"):
        replay(manifest=output / "run_manifest.json", output=tmp_path / "edited-replay")
    assert not (tmp_path / "edited-replay").exists()


def test_review_cli_errors_sanitized_and_ts_stage_dispatch(case, tmp_path, monkeypatch, capsys):
    source = tmp_path / "private.json"
    source.write_text('{"private protocol body":"never echo this"}')
    assert main(["--manifest", str(source), "--output", str(tmp_path / "bad")]) == 2
    captured = capsys.readouterr()
    assert "never echo" not in captured.err + captured.out
    assert json.loads(captured.err)["code"] == "REVIEW_STAGE_INPUT_ERROR"
    from trial_design_workflow.ts_cli import main as ts_main

    monkeypatch.setattr(
        sys,
        "argv",
        ["trial-ts", "review", "--manifest", str(source), "--output", str(tmp_path / "bad")],
    )
    assert ts_main() == 2


def test_policy_and_implementation_tampering_prevents_review_replay(case, tmp_path):
    runtime, _, context, selection, generation = case
    output = tmp_path / "review"
    write_review(
        context,
        runtime,
        selection,
        generation,
        default_policy(),
        output,
        allow_draft=True,
        input_hashes={},
    )
    path = output / "run_manifest.json"
    manifest = json.loads(path.read_bytes())
    manifest["implementation_sha256"]["qc.py"] = "0" * 64
    path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="implementation"):
        replay(manifest=path, output=tmp_path / "bad")
    (output / "extra.json").write_text("{}")
    with pytest.raises(ValueError, match="inventory"):
        replay(manifest=path, output=tmp_path / "extra")


def test_legacy_review_preserves_129_dispositions_and_marks_missing_metadata(case):
    from pathlib import Path

    from trial_design_workflow.generation import BASE_COLUMNS

    legacy = (
        Path(__file__).parents[1]
        / "src/trial_design_workflow/assets/standards/legacy-candidates-2025-03-28"
    )
    runtime = load_runtime(legacy, allow_draft=True)
    context = case[2]
    selection = select_parameters(context, runtime, allow_draft=True)
    generation = generate_ts(context, selection, runtime, allow_draft=True)
    report = run_qc(context, selection, generation, runtime, default_policy(), allow_draft=True)
    content = workbook_bytes(context, selection, generation, runtime, report, {})
    workbook = load_workbook(io.BytesIO(content))
    assert workbook["Parameter_Audit"].max_row == 131
    assert tuple(c.value for c in workbook["TS_Draft"][2]) == BASE_COLUMNS
    assert workbook["TS_Draft"].max_row == 2
    assert any(f.code == "TS_STRUCTURE_METADATA_REQUIRED" for f in report.findings)
    workbook.close()


def test_external_raw_ct_and_null_tampering_are_explicit_findings(case):
    generation = case[-1]
    external = next(i for i, r in enumerate(generation.records) if r.TSPARMCD == "EXT")
    wrong = altered_generation(generation, external, TSVCDVER="wrong")
    assert "EXTERNAL_CODING_MISMATCH" in {f.code for f in qc(case, generation=wrong).findings}
    ct = next(i for i, r in enumerate(generation.records) if r.TSPARMCD == "RANDOM")
    raw = altered_generation(
        generation, ct, TSVAL="Yes", TSVALCD=None, TSVCDREF=None, TSVCDVER=None
    )
    assert "RESPONSE_CT_MISMATCH" in {f.code for f in qc(case, generation=raw).findings}
    null = altered_generation(generation, TSVAL=None, TSVALNF="UNKNOWN")
    assert "NULL_FLAVOR_UNSUPPORTED" in {f.code for f in qc(case, generation=null).findings}


def test_unrepresentable_ts_cell_fails_without_partial_output(case, tmp_path):
    runtime, _, context, selection, generation = case
    # STUDYID has no project-wide length inferred from transport conventions.
    wrong = altered_generation(generation, STUDYID="x" * 32768)
    assert "TS_EXCEL_CELL_LIMIT" in {f.code for f in qc(case, generation=wrong).findings}
    output = tmp_path / "too-long"
    with pytest.raises(ValueError, match="faithfully"):
        write_review(
            context,
            runtime,
            selection,
            wrong,
            default_policy(),
            output,
            allow_draft=True,
            input_hashes={},
        )
    assert not output.exists()


def test_qc_is_order_independent_and_rechecks_source_semantics(case):
    runtime, _, context, selection, generation = case
    reordered = context.model_copy(
        update={
            "facts": tuple(reversed(context.facts)),
            "sources": tuple(reversed(context.sources)),
        }
    )
    assert digest(qc(case, context=reordered)) == digest(qc(case))
    payload = generation.model_dump(mode="json")
    date = next(i for i, r in enumerate(generation.records) if r.TSPARMCD == "DATE")
    # A trace that claims the date was derived from a different type's rule is rejected.
    payload["trace"][date]["derivation_id"] = "missing-derive"
    wrong = TSGeneration.model_validate(payload)
    assert "DERIVATION_PROVENANCE" in {f.code for f in qc(case, generation=wrong).findings}


def test_schema_snapshots_and_explicit_nonblocking_policy(case, tmp_path):
    from pathlib import Path

    from trial_design_workflow.pipeline_cli import export_schemas
    from trial_design_workflow.qc import QCPolicy, QCReport
    from trial_design_workflow.review_bundle import ReviewManifest

    export_schemas(tmp_path / "schemas")
    for name, model in {
        "qc-policy-v1.schema.json": QCPolicy,
        "qc-report-v1.schema.json": QCReport,
        "review-manifest-v1.schema.json": ReviewManifest,
    }.items():
        assert (
            json.loads((Path(__file__).parents[1] / "schemas" / name).read_bytes())
            == model.model_json_schema()
        )
        assert json.loads((tmp_path / "schemas" / name).read_bytes()) == model.model_json_schema()
    policy = default_policy().model_dump(mode="json")
    policy["version"] = "synthetic-explicit-nonblocking"
    for code in ("DRAFT_PROFILE", "NON_CLINICAL_PROFILE"):
        policy["overrides"][code] = dict(severity="warning", blocking=False)
    runtime, _, context, selection, generation = case
    status = write_review(
        context,
        runtime,
        selection,
        generation,
        QCPolicy.model_validate(policy),
        tmp_path / "nonblocking",
        allow_draft=True,
        input_hashes={},
    )
    assert status == 0
    saved = json.loads((tmp_path / "nonblocking/qc_report.json").read_bytes())
    assert saved["result"] == "open_findings" and len(saved["findings"]) == 2
