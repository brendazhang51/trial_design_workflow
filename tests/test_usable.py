"""Usable drafts never fabricate review; explicit review regenerates reproducibly."""

import io
import json
import socket

import pytest
from openpyxl import load_workbook
from pipeline_fixtures import make_inputs, make_profile

from trial_design_workflow.extraction.facts import assemble_facts, digest_model, make_request
from trial_design_workflow.extraction.facts_models import (
    FactCatalog,
    ProviderProvenance,
    ProviderResponse,
)
from trial_design_workflow.extraction.models import ParsedDocument
from trial_design_workflow.generation import generate_ts
from trial_design_workflow.pipeline_cli import json_bytes, replay
from trial_design_workflow.qc import default_policy, run_qc
from trial_design_workflow.review_bundle import write_review
from trial_design_workflow.selection import RuntimeProfile, load_runtime, select_parameters
from trial_design_workflow.serialization import sha256
from trial_design_workflow.study_context import (
    IdentityProposal,
    StudyContext,
    digest,
    from_proposals,
)
from trial_design_workflow.triage import action_items
from trial_design_workflow.usable_cli import apply_review, finalize, workbook_decisions


@pytest.fixture
def usable_case(tmp_path):
    runtime = load_runtime(make_profile(tmp_path), allow_draft=True)
    _, original = make_inputs(tmp_path / "inputs")
    source = next(s for s in original.sources if s.source_type == "protocol")
    # A synthetic text snapshot supplies exact spans; no real study data is committed.
    document = ParsedDocument(
        source={
            "artifact": dict(
                artifact_id="protocol",
                path="protocol.txt",
                sha256=source.sha256,
                version="v1",
                kind="protocol",
            ),
            "synthetic": True,
        },
        pages=source.pages,
        parser_name="pypdf",
        parser_version="SIMULATED_TEXT_SNAPSHOT",
        extraction_mode="plain",
        findings=(),
    )
    originals = [f for f in original.facts if f.fact_key != "intervention"]
    definitions = {}
    proposals = []
    for fact in originals:
        definitions[fact.fact_key] = dict(
            fact_key=fact.fact_key,
            description="Synthetic fact",
            source_requirement="protocol",
            repeat_keys=tuple(fact.cardinality_key),
        )
        proposals.append(
            dict(
                fact_key=fact.fact_key,
                cardinality_key=fact.cardinality_key,
                status="proposed",
                raw_value=fact.raw_value,
                normalized_value=fact.proposed_value
                if fact.reviewed_value == fact.proposed_value
                else fact.reviewed_value,
                evidence=[
                    dict(
                        document_id=e.source_id,
                        document_sha256=e.source_sha256,
                        pdf_page_index=e.pdf_page_index,
                        printed_page=e.printed_page,
                        start=e.start,
                        end=e.end,
                        quote=e.quote,
                    )
                    for e in fact.evidence
                ],
                explanation="Simulated LLM response for engineering tests.",
            )
        )
    catalog = FactCatalog(
        schema_version="2",
        version="synthetic",
        purpose="fact_extraction_only",
        definitions=tuple(definitions.values()),
    )
    request = make_request(document, catalog, pages_per_chunk=1)
    response = ProviderResponse(
        schema_version="2", request_sha256=digest_model(request), proposals=proposals
    )
    provenance = ProviderProvenance(
        name="SIMULATED_LLM_TEST_ONLY",
        version="1",
        method="codex_session",
        acquisition="authorized_codex_session",
        response_sha256=digest_model(response),
        prompt_version=request.prompt_version,
        prompt_sha256=request.prompt_sha256,
        pages_reviewed=(0,),
    )
    extracted = assemble_facts(document, catalog, request, response, provenance)
    context = from_proposals(extracted, document, "SYN-001")
    # Identity evidence is independently grounded; it is still a proposal with no HumanReview.
    payload = context.model_dump(mode="json")
    payload["identity_proposal"] = IdentityProposal(
        evidence=original.identity_review.evidence
    ).model_dump(mode="json")
    return runtime, StudyContext.model_validate(payload)


def make_draft(root, runtime, context):
    selection = select_parameters(context, runtime, allow_draft=True, mode="provisional")
    generation = generate_ts(context, selection, runtime, allow_draft=True)
    write_review(
        context,
        runtime,
        selection,
        generation,
        default_policy(),
        root,
        allow_draft=True,
        input_hashes={},
    )
    return selection, generation


def test_proposals_make_nonempty_ts_without_fake_human_approval(usable_case, tmp_path):
    runtime, context = usable_case
    strict = generate_ts(
        context, select_parameters(context, runtime, allow_draft=True), runtime, allow_draft=True
    )
    assert not strict.records
    selection, generation = make_draft(tmp_path / "draft", runtime, context)
    assert generation.records and generation.mode == selection.mode == "provisional"
    assert all(t.review_state == "provisional" for t in generation.trace)
    assert all(f.review is None and f.reviewed_value is None for f in context.facts)
    assert context.identity_review is None
    assert any(r.TSPARMCD == "PLANSUB" and r.TSVAL == "1200" for r in generation.records)
    assert any(r.TSPARMCD == "RANDOM" and r.TSVAL == "YES" for r in generation.records)
    assert not any(
        f.code == "UNREVIEWED_FACT_IN_TS"
        for f in run_qc(
            context, selection, generation, runtime, default_policy(), allow_draft=True
        ).findings
    )


def test_raw_proposal_and_reviewed_values_remain_separate_and_replay(
    usable_case, tmp_path, monkeypatch
):
    runtime, context = usable_case
    make_draft(tmp_path / "draft", runtime, context)

    def offline(*args, **kwargs):
        raise AssertionError("Network forbidden")

    monkeypatch.setattr(socket, "socket", offline)
    apply_review(
        manifest=tmp_path / "draft/run_manifest.json",
        output=tmp_path / "reviewed",
        reviewer="SIMULATED_PROGRAMMER",
        note="Synthetic review only",
        confirm_all_proposals=True,
        confirm_study_id=True,
    )
    reviewed = StudyContext.model_validate_json(
        (tmp_path / "reviewed/study_facts.json").read_bytes()
    )
    assert all(f.review and f.status == "reviewed" for f in reviewed.facts)
    assert reviewed.identity_review and reviewed.review_events
    assert reviewed.source_proposals == context.source_proposals
    assert all(e.previous_fact.review is None for e in reviewed.review_events)
    assert all(
        f.raw_value == next(x.raw_value for x in context.facts if x.fact_id == f.fact_id)
        for f in reviewed.facts
    )
    records = json.loads((tmp_path / "reviewed/ts_generation.json").read_bytes())
    assert all(t["review_state"] == "reviewed" for t in records["trace"])
    replay(manifest=tmp_path / "reviewed/run_manifest.json", output=tmp_path / "replay")
    for name in (
        "ts_records.json",
        "record_trace.json",
        "action_items.json",
        "qc_report.json",
        "study_facts.json",
    ):
        assert (tmp_path / "reviewed" / name).read_bytes() == (
            tmp_path / "replay" / name
        ).read_bytes()


def test_workbook_confirm_correct_reject_and_stale_edits(usable_case, tmp_path):
    runtime, context = usable_case
    make_draft(tmp_path / "draft", runtime, context)
    baseline = (tmp_path / "draft/TS_Review.xlsx").read_bytes()
    workbook = load_workbook(io.BytesIO(baseline))
    sheet = workbook["Study_Facts"]
    headers = [c.value for c in sheet[2]]
    selected = {}
    for row in sheet.iter_rows(min_row=3):
        key = row[headers.index("Fact_Key")].value
        if key in {"study_title", "planned_enrollment", "randomization"}:
            selected[key] = row
    for key, action in (
        ("study_title", "correct"),
        ("planned_enrollment", "confirm"),
        ("randomization", "reject"),
    ):
        selected[key][headers.index("Review_Action")].value = action
        selected[key][headers.index("Review_Note")].value = "Explicit synthetic programmer decision"
    selected["study_title"][headers.index("Corrected_Value")].value = "Corrected synthetic title"
    path = tmp_path / "annotated.xlsx"
    workbook.save(path)
    apply_review(
        manifest=tmp_path / "draft/run_manifest.json",
        output=tmp_path / "updated",
        workbook=path,
        reviewer="SIMULATED_PROGRAMMER",
        note="Synthetic review",
    )
    updated = StudyContext.model_validate_json((tmp_path / "updated/study_facts.json").read_bytes())
    title = next(f for f in updated.facts if f.fact_key == "study_title")
    assert (
        title.raw_value == "A fictional study"
        and title.reviewed_value == "Corrected synthetic title"
    )
    assert title.proposed_value == "A fictional study" and title.review.action == "correct"
    assert next(f for f in updated.facts if f.fact_key == "randomization").status == "rejected"
    selected["study_title"][headers.index("Raw_Value")].value = "Illicit source edit"
    workbook.save(path)
    with pytest.raises(ValueError, match="Immutable"):
        workbook_decisions(baseline, path.read_bytes())
    workbook.close()


def test_formula_review_and_missing_approval_cannot_finalize(usable_case, tmp_path):
    runtime, context = usable_case
    make_draft(tmp_path / "draft", runtime, context)
    with pytest.raises(ValueError, match="Finalization blocked"):
        finalize(
            manifest=tmp_path / "draft/run_manifest.json",
            output=tmp_path / "final",
            reviewer="SIMULATED_PROGRAMMER",
            note="Cannot approve by calling finalize",
        )
    assert not (tmp_path / "final").exists()
    content = (tmp_path / "draft/TS_Review.xlsx").read_bytes()
    workbook = load_workbook(io.BytesIO(content))
    sheet = workbook["Study_Facts"]
    header = [c.value for c in sheet[2]]
    sheet.cell(3, header.index("Review_Note") + 1, "=1+1")
    stream = io.BytesIO()
    workbook.save(stream)
    workbook.close()
    with pytest.raises(ValueError, match="formulas"):
        workbook_decisions(content, stream.getvalue())


def test_root_causes_merge_symptoms_and_not_found_is_not_a_conflict(usable_case):
    runtime, context = usable_case
    selection = select_parameters(context, runtime, allow_draft=True, mode="provisional")
    generation = generate_ts(context, selection, runtime, allow_draft=True)
    report = run_qc(context, selection, generation, runtime, default_policy(), allow_draft=True)
    tasks = action_items(context, selection, generation, runtime, report)
    assert len(tasks) < len(report.findings)
    roots = [t.root_cause for t in tasks]
    assert roots.count("confirm-supported-proposals") == 1
    assert not any(root.startswith("resolve-conflict") for root in roots)
    assert len(set(i for t in tasks for i in t.finding_ids)) == sum(
        len(t.finding_ids) for t in tasks
    )


def test_ambiguous_or_regex_proposals_do_not_generate(usable_case):
    runtime, context = usable_case
    from trial_design_workflow.extraction.facts_models import ProviderProvenance

    payload = context.model_dump(mode="json")
    payload["source_proposals"]["provider"] = ProviderProvenance(
        **{
            **context.source_proposals.provider.model_dump(),
            "name": "regex",
            "method": "regex",
            "acquisition": "local_deterministic",
        }
    ).model_dump(mode="json")
    regex = StudyContext.model_validate(payload)
    generation = generate_ts(
        regex,
        select_parameters(regex, runtime, allow_draft=True, mode="provisional"),
        runtime,
        allow_draft=True,
    )
    assert not generation.records


def test_named_semantic_and_literal_unit_normalizers_do_not_invent_precision():
    from trial_design_workflow.normalization import literal_duration, semantic_input

    assert literal_duration("18 years", None) == "P18Y"
    assert literal_duration("7", "weeks") == "P7W"
    assert literal_duration("about a year", None) is None
    assert literal_duration("12 months", None) == "P12M"
    assert semantic_input("study_phase", "Phase 3b") == "PHASE IIIB TRIAL"
    assert semantic_input("study_title", "not a clinical category") == "not a clinical category"


def test_explicit_finalize_succeeds_only_for_fully_reviewed_consistent_records(tmp_path):
    # Entirely fictional authority/reviewers, as in the standards approval gate tests.
    # No clinical study or real approval is created by this test.
    from trial_design_workflow.standards.models import StandardsProfile
    from trial_design_workflow.standards.review import SECTIONS, ReviewContent
    from trial_design_workflow.standards.validation import content_digest

    runtime = load_runtime(make_profile(tmp_path), allow_draft=True)
    _, context = make_inputs(tmp_path / "inputs")
    payload = runtime.model_dump(mode="json")
    profile = payload["profile"]
    profile["manifest"]["scope"] = "clinical"
    for source in profile["sources"]:
        source.update(provenance="cdisc", normative_level=2)
    for parameter in profile["parameters"]:
        parameter["authority_scope"] = "cdisc"
    content = payload["content"]
    content["profile_content_sha256"] = content_digest(StandardsProfile.model_validate(profile))
    assertion = dict(
        status="source_backed",
        text="SIMULATED authority fixture only",
        basis="standard",
        source_refs=[dict(source_id="synthetic", locator="Fictional test section")],
        action_required=None,
    )
    content["variable_inventory"] = assertion
    for parameter in content["parameters"]:
        for section in SECTIONS:
            parameter[section] = assertion
        registered = next(
            p for p in profile["parameters"] if p["tsparmcd"] == parameter["tsparmcd"]
        )
        value = next(
            v
            for v in profile["value_profiles"]
            if v["value_profile_id"] == registered["value_profile_id"]
        )
        if value["response_codelist"]:
            parameter.update(
                codelist_status="codelist",
                codelist_id=value["response_codelist"],
                codelist_name="Fictional response list",
                no_codelist_reason=None,
                terminology_release="3.4",
            )
        else:
            parameter.update(
                codelist_status="not_applicable", no_codelist_reason="Fictional uncoded field"
            )
    content = ReviewContent.model_validate(content)
    profile["manifest"].update(
        status="approved_for_mvp",
        signoff=dict(
            reviewer_id="SIMULATED_STANDARDS_REVIEW",
            reviewed_at="2026-01-01T00:00:00Z",
            rationale="Synthetic gate test",
            content_sha256=content["profile_content_sha256"]
            if isinstance(content, dict)
            else content.profile_content_sha256,
            review_content_sha256=sha256(json_bytes(content.model_dump(mode="json"))),
        ),
    )
    payload["content"] = content.model_dump(mode="json")
    approved = RuntimeProfile.model_validate(payload)
    from trial_design_workflow.standards.review import validate_content

    report = validate_content(approved.profile, approved.content)
    assert not report.findings, [f.model_dump() for f in report.findings]
    selection = select_parameters(context, approved, mode="provisional")
    generation = generate_ts(context, selection, approved)
    assert all(t.review_state == "reviewed" for t in generation.trace)
    output = tmp_path / "reviewed"
    assert (
        write_review(
            context,
            approved,
            selection,
            generation,
            default_policy(),
            output,
            allow_draft=False,
            input_hashes={},
        )
        == 0
    )
    assert (
        finalize(
            manifest=output / "run_manifest.json",
            output=tmp_path / "finalized",
            reviewer="SIMULATED_PROGRAMMER",
            note="Explicit synthetic finalization",
        )
        == 0
    )
    manifest = json.loads((tmp_path / "finalized/run_manifest.json").read_bytes())
    assert manifest["finalization"]["status"] == "finalized_for_programmer_use"
    assert manifest["finalization"]["generation_sha256"] == digest(generation)
    replay(manifest=tmp_path / "finalized/run_manifest.json", output=tmp_path / "final-replay")
