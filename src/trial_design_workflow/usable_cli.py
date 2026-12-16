"""Usable draft, explicit programmer review/regeneration, and guarded finalization."""

import argparse
import io
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

from openpyxl import load_workbook

from .generation import TSGeneration, generate_ts
from .pipeline_cli import load_context
from .qc import QCPolicy, run_qc
from .review_bundle import REVIEW_FILES, ReviewManifest, write_review
from .selection import ParameterSelection, RuntimeProfile, load_runtime, select_parameters
from .serialization import sha256
from .standards.approval import resolve_active_profile
from .standards.profile import safe_path
from .study_context import (
    HumanReview,
    IdentityReview,
    ReviewEvent,
    StudyContext,
    digest,
    normalize_context,
    provisional_fact_ids,
)
from .triage import action_items


def read_review(manifest):
    saved = ReviewManifest.model_validate_json(manifest.read_bytes())
    root = manifest.parent
    if set(saved.files) != REVIEW_FILES or {p.name for p in root.iterdir()} != REVIEW_FILES | {
        manifest.name
    }:
        raise ValueError("Review bundle inventory differs")
    for name, expected in saved.files.items():
        if sha256(safe_path(root, name).read_bytes()) != expected:
            raise ValueError("Review bundle hash mismatch; edit a separate review copy")

    def load(name, cls):
        return cls.model_validate_json((root / name).read_bytes())

    return (
        saved,
        load("study_facts.json", StudyContext),
        load("runtime_profile.json", RuntimeProfile),
        load("parameter_selection.json", ParameterSelection),
        load("ts_generation.json", TSGeneration),
        load("qc_policy.json", QCPolicy),
    )


def draft(*, facts, study_id, active_profile, output):
    if output.exists():
        raise ValueError("Output already exists")
    context = load_context(facts, study_id=study_id)
    runtime = load_runtime(resolve_active_profile(active_profile, Path.cwd()) / "profile")
    selection = select_parameters(context, runtime, mode="provisional")
    generation = generate_ts(context, selection, runtime)
    from .qc import default_policy

    input_hashes = {"study_facts": sha256(facts.read_bytes()),
                    "active_profile": sha256(active_profile.read_bytes())}
    source_manifest = facts.parent / "run_manifest.json"
    if source_manifest.exists():
        input_hashes["source_facts_manifest"] = sha256(source_manifest.read_bytes())
    return write_review(
        context,
        runtime,
        selection,
        generation,
        default_policy(),
        output,
        allow_draft=False,
        input_hashes=input_hashes,
    )


def workbook_decisions(original: bytes, edited: bytes):
    base = load_workbook(io.BytesIO(original), data_only=False)
    changed = load_workbook(io.BytesIO(edited), data_only=False)
    actions = {}
    editable = {"Review_Action", "Corrected_Value", "Review_Note"}
    annotations = {"Owner", "Review_Status", "Note", "Reviewer_Notes"}
    try:
        if base.sheetnames != changed.sheetnames:
            raise ValueError("Review workbook sheets changed")
        for baseline in base:
            sheet = changed[baseline.title]
            if (sheet.max_row, sheet.max_column) != (baseline.max_row, baseline.max_column):
                raise ValueError("Review workbook dimensions changed")
            headers = [c.value for c in baseline[2]]
            keyed_rows = {}
            seen_rows = set()
            if baseline.title == "Study_Facts":
                for original_row in baseline.iter_rows(min_row=3):
                    key = (
                        original_row[headers.index("Fact_ID")].value,
                        original_row[headers.index("Presentation_Part")].value,
                    )
                    keyed_rows[key] = original_row
            for row in sheet:
                comparison = None
                if baseline.title == "Study_Facts" and row[0].row >= 3:
                    key = (
                        row[headers.index("Fact_ID")].value,
                        row[headers.index("Presentation_Part")].value,
                    )
                    if key not in keyed_rows or key in seen_rows:
                        raise ValueError("Review workbook fact/part identity changed")
                    seen_rows.add(key)
                    comparison = keyed_rows[key]
                for cell in row:
                    if cell.data_type == "f" or cell.hyperlink and cell.hyperlink.target:
                        raise ValueError("Review cannot contain formulas or external hyperlinks")
                    header = headers[cell.column - 1]
                    if cell.row >= 3 and (
                        header in annotations
                        or baseline.title == "Study_Facts"
                        and header in editable
                    ):
                        continue
                    expected = (
                        comparison[cell.column - 1] if comparison else baseline[cell.coordinate]
                    )
                    if cell.value != expected.value:
                        raise ValueError("Immutable workbook source/result cells were edited")
            if baseline.title != "Study_Facts" or "Review_Action" not in headers:
                continue
            for row in sheet.iter_rows(min_row=3, values_only=True):
                action = row[headers.index("Review_Action")]
                correction = row[headers.index("Corrected_Value")]
                note = row[headers.index("Review_Note")]
                if action is None:
                    if correction is not None:
                        raise ValueError("A correction requires an explicit review action")
                    continue
                if action not in {"confirm", "correct", "reject"}:
                    raise ValueError("Unknown review action")
                fact_id = row[headers.index("Fact_ID")]
                decision = (action, correction, note)
                if fact_id in actions and actions[fact_id] != decision:
                    raise ValueError("Conflicting review actions for continuation rows")
                actions[fact_id] = decision
    finally:
        base.close()
        changed.close()
    return actions


def apply_review(
    *,
    manifest,
    output,
    reviewer,
    note,
    workbook=None,
    confirm_all_proposals=False,
    confirm_study_id=False,
):
    if output.exists():
        raise ValueError("Output already exists")
    saved, context, runtime, _, _, policy = read_review(manifest)
    if bool(workbook) == bool(confirm_all_proposals):
        raise ValueError("Select one explicit review input")
    eligible = provisional_fact_ids(context)
    actions = (
        {i: ("confirm", None, note) for i in eligible}
        if confirm_all_proposals
        else workbook_decisions(
            (manifest.parent / "TS_Review.xlsx").read_bytes(), workbook.read_bytes()
        )
    )
    if not actions and not confirm_study_id:
        raise ValueError("No explicit review actions supplied")
    payload = context.model_dump(mode="json")
    events = list(context.review_events)
    for item in payload["facts"]:
        fact_id = item["fact_id"]
        if fact_id not in actions:
            continue
        action, correction, rationale = actions.pop(fact_id)
        original = next(f for f in context.facts if f.fact_id == fact_id)
        if action == "confirm" and original.proposed_value is None:
            raise ValueError("A missing/ambiguous fact cannot be confirmed")
        if action == "correct" and (not isinstance(correction, str) or not correction.strip()):
            raise ValueError("A correction requires explicit text")
        review = HumanReview(
            reviewer_id=reviewer,
            reviewed_at=datetime.now(UTC),
            action={"confirm": "approve", "correct": "correct", "reject": "reject"}[action],
            rationale=rationale or note,
        )
        item.update(
            status="rejected" if action == "reject" else "reviewed",
            reviewed_value=None
            if action == "reject"
            else correction
            if action == "correct"
            else original.proposed_value,
            null_flavor=None,
            coding=None if action == "reject" else item.get("coding"),
            review=review.model_dump(mode="json"),
        )
        from .study_context import ContextFact

        events.append(
            ReviewEvent(
                previous_fact=original,
                review=review,
                resulting_fact_sha256=digest(ContextFact.model_validate(item)),
            )
        )
    if actions:
        raise ValueError("Review references an unknown or rejected-extraction fact")
    payload["review_events"] = [e.model_dump(mode="json") for e in events]
    if confirm_study_id:
        if context.identity_proposal is None and context.identity_review is None:
            raise ValueError("Study identity has no grounded proposal to confirm")
        if context.identity_review is None:
            review = HumanReview(
                reviewer_id=reviewer,
                reviewed_at=datetime.now(UTC),
                action="approve",
                rationale=note,
            )
            payload["identity_review"] = IdentityReview(
                review=review, evidence=context.identity_proposal.evidence
            ).model_dump(mode="json")
    context = normalize_context(StudyContext.model_validate(payload))
    selection = select_parameters(
        context, runtime, allow_draft=saved.allow_draft_standards, mode="provisional"
    )
    generation = generate_ts(context, selection, runtime, allow_draft=saved.allow_draft_standards)
    return write_review(
        context,
        runtime,
        selection,
        generation,
        policy,
        output,
        allow_draft=saved.allow_draft_standards,
        input_hashes={
            "review_manifest": sha256(manifest.read_bytes()),
            **({"annotated_workbook": sha256(workbook.read_bytes())} if workbook else {}),
        },
    )


def finalize(*, manifest, output, reviewer, note):
    if output.exists():
        raise ValueError("Output already exists")
    saved, context, runtime, selection, generation, policy = read_review(manifest)
    report = run_qc(
        context, selection, generation, runtime, policy, allow_draft=saved.allow_draft_standards
    )
    tasks = action_items(context, selection, generation, runtime, report)
    if (
        context.identity_review is None
        or not generation.records
        or any(t.review_state != "reviewed" for t in generation.trace)
        or any(t.blocking for t in tasks)
    ):
        raise ValueError(
            "Finalization blocked: review remaining action items and provisional records"
        )
    # Independent regeneration is mandatory even when a custom triage policy downgrades a finding.
    expected = generate_ts(
        context,
        select_parameters(
            context, runtime, allow_draft=saved.allow_draft_standards, mode=selection.mode
        ),
        runtime,
        allow_draft=saved.allow_draft_standards,
    )
    if (
        digest(expected) != digest(generation)
        or runtime.profile.manifest.status != "approved_for_mvp"
    ):
        raise ValueError("Finalization requires consistent regeneration and approved standards")
    return write_review(
        context,
        runtime,
        selection,
        generation,
        policy,
        output,
        allow_draft=saved.allow_draft_standards,
        input_hashes={"review_manifest": sha256(manifest.read_bytes())},
        finalization={
            "status": "finalized_for_programmer_use",
            "reviewer_id": reviewer,
            "reviewed_at": datetime.now(UTC).isoformat(),
            "rationale": note,
            "generation_sha256": digest(generation),
        },
    )


def main(stage, argv=None):
    parser = argparse.ArgumentParser(
        description="Evidence-supported TS drafts and explicit programmer review"
    )
    parser.add_argument("--output", type=Path, required=True)
    if stage == "draft":
        parser.add_argument("--facts", type=Path, required=True)
        parser.add_argument("--study-id", required=True)
        parser.add_argument("--active-profile", type=Path, required=True)
    else:
        parser.add_argument("--manifest", type=Path, required=True)
        parser.add_argument("--reviewer", required=True)
        parser.add_argument("--note", required=True)
        if stage == "review-apply":
            inputs = parser.add_mutually_exclusive_group(required=True)
            inputs.add_argument("--workbook", type=Path)
            inputs.add_argument("--confirm-all-proposals", action="store_true")
            parser.add_argument("--confirm-study-id", action="store_true")
    try:
        status = {"draft": draft, "review-apply": apply_review, "finalize": finalize}[stage](
            **vars(parser.parse_args(argv))
        )
    except (OSError, ValueError, TypeError, KeyError, IndexError):
        print(
            json.dumps(
                {
                    "code": "USABLE_DRAFT_INPUT_ERROR",
                    "message": (
                        "Invalid/stale inputs or review edits, existing output, or unresolved "
                        "finalization blockers. Use the saved action items, preserve "
                        "source/result cells, and supply explicit review actions."
                    ),
                }
            ),
            file=sys.stderr,
        )
        return 2
    print("Wrote a new TS bundle. Review action_items.json and the explicit record review states.")
    return status
