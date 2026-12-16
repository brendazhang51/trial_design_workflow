"""Step 4 review bundle persistence and hash-verified offline replay."""

import argparse
import json
import platform
import sys
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Literal

from . import __version__
from .generation import TSGeneration
from .pipeline_cli import (
    ProcessingManifest,
    implementation_hashes,
    json_bytes,
    read_processing_bundle,
)
from .qc import QCPolicy, default_policy, run_qc
from .review_excel import workbook_bytes
from .schemas import Digest, Model, Text
from .selection import ParameterSelection, RuntimeProfile, runtime_digest
from .serialization import sha256
from .standards.profile import safe_path
from .study_context import StudyContext, digest, normalize_context
from .triage import action_items

REVIEW_FILES = {
    "TS_Review.xlsx",
    "study_facts.json",
    "runtime_profile.json",
    "parameter_selection.json",
    "ts_generation.json",
    "ts_records.json",
    "record_trace.json",
    "qc_policy.json",
    "qc_report.json",
    "qc_findings.json",
    "run_info.json",
    "action_items.json",
}


class FinalizationDecision(Model):
    status: Literal["finalized_for_programmer_use"]
    reviewer_id: Text
    reviewed_at: datetime
    rationale: Text
    generation_sha256: Digest


class ReviewManifest(Model):
    schema_version: Literal["1"] = "1"
    stage: Literal["review"] = "review"
    generated_at: datetime
    software_version: Text
    environment: dict[Text, Text]
    network_used: Literal[False] = False
    upstream_acquisition: Literal[
        "local_deterministic",
        "user_staged_not_verified",
        "curated_inputs_acquisition_not_recorded",
        "authorized_codex_session",
    ]
    allow_draft_standards: bool
    runtime_profile_sha256: Digest
    qc_policy_sha256: Digest
    input_hashes: dict[Text, Digest]
    upstream_processing: ProcessingManifest | None
    source_artifact_hashes: dict[Text, Digest]
    implementation_sha256: dict[Text, Digest]
    files: dict[Text, Digest]
    logical_hashes: dict[Text, Digest]
    finalization: FinalizationDecision | None = None


def environment():
    return {
        "python": platform.python_version(),
        **{p: version(p) for p in ("pydantic", "pypdf", "openpyxl")},
    }


def source_hashes(context, runtime):
    return {
        **{"standards:" + s.source_id: s.sha256 for s in runtime.profile.sources},
        **{"study:" + s.source_id: s.sha256 for s in context.sources},
        **{"profile_asset:" + k: v for k, v in runtime.profile.manifest.output_hashes.items()},
    }


def acquisition(context):
    return (
        context.source_proposals.provider.acquisition
        if context.source_proposals
        else "curated_inputs_acquisition_not_recorded"
    )


def build_payloads(context, runtime, selection, generation, policy, *, allow_draft):
    context = normalize_context(context)
    report = run_qc(context, selection, generation, runtime, policy, allow_draft=allow_draft)
    tasks = action_items(context, selection, generation, runtime, report)
    run_info = {
        "purpose": "SDTM TS draft for programmer review",
        "study_id": context.study_id,
        "qc_result": report.result,
        "open_findings": len(report.findings),
        "actionable_items": len(tasks),
        "action_status": "open_blockers"
        if any(t.blocking for t in tasks)
        else "no_open_blocking_actions",
        "generation_mode": generation.mode,
        "provisional_records": sum(t.review_state == "provisional" for t in generation.trace),
        "blocking_findings": sum(f.blocking for f in report.findings),
        "generated_records": len(generation.records),
        "audited_parameters": len(selection.decisions),
        "profile_id": runtime.profile.manifest.profile_id,
        "profile_version": runtime.profile.manifest.profile_version,
        "profile_status": runtime.profile.manifest.status,
        "profile_content_sha256": selection.profile_content_sha256,
        "profile_signoff": runtime.profile.manifest.signoff.model_dump(mode="json")
        if runtime.profile.manifest.signoff
        else None,
        "runtime_profile_sha256": runtime_digest(runtime),
        "standards_selections": {
            k: v.model_dump(mode="json") for k, v in runtime.profile.manifest.standards.items()
        },
        "standards_sources": [s.model_dump(mode="json") for s in runtime.profile.sources],
        "study_sources": [s.model_dump(mode="json", exclude={"pages"}) for s in context.sources],
        "provider": context.source_proposals.provider.model_dump(mode="json")
        if context.source_proposals
        else None,
        "upstream_acquisition": acquisition(context),
        "network_used_in_review": False,
        "software_version": __version__,
        "environment": environment(),
        "implementation_sha256": implementation_hashes(),
        "qc_policy_id": policy.policy_id,
        "qc_policy_version": policy.version,
        "qc_policy_provenance": policy.provenance,
        "qc_policy_sha256": digest(policy),
        "logical_generation_sha256": digest(generation),
        "logical_selection_sha256": digest(selection),
        "study_context_sha256": digest(context),
        "logical_qc_sha256": digest(report),
        "variable_metadata": [v.model_dump(mode="json") for v in generation.variable_metadata],
        "continuation_metadata": [
            v.model_dump(mode="json") for v in generation.continuation_metadata
        ],
        "collection_reviews": [c.model_dump(mode="json") for c in context.complete_collections],
        "identity_review": context.identity_review.model_dump(mode="json")
        if context.identity_review
        else None,
        "command": (
            "trial-ts review --manifest <saved-generation>/run_manifest.json "
            "--output <new-dir> [--qc-policy <policy.json>]"
        ),
        "replay_command": (
            "trial-ts replay --manifest <this-bundle>/run_manifest.json --output <new-dir>"
        ),
        "reproducibility": (
            "Logical JSON can be regenerated offline with the pinned "
            "implementation/environment. Workbook ZIP bytes need not match."
        ),
        "review_annotations": (
            "Review_Action/Corrected_Value/Review_Note fields can be explicitly imported with "
            "trial-ts review-apply. Other annotations do not resolve findings or mutate JSON."
        ),
        "presentation": (
            "Review text uses at most 1200 UTF-16-unit continuation parts and visible "
            "Unicode escapes for illegal XML characters. Exact original text remains "
            "in JSON. TS cells are never truncated."
        ),
        "manifest_inventory": (
            "run_manifest.json hashes every other bundle file. It cannot hash "
            "itself; retain its external SHA-256 when transferring the bundle."
        ),
    }
    models = {
        "study_facts.json": context,
        "runtime_profile.json": runtime,
        "parameter_selection.json": selection,
        "ts_generation.json": generation,
        "qc_policy.json": policy,
        "qc_report.json": report,
    }
    payloads = {name: json_bytes(model.model_dump(mode="json")) for name, model in models.items()}
    payloads.update(
        {
            "ts_records.json": json_bytes([r.model_dump(mode="json") for r in generation.records]),
            "record_trace.json": json_bytes([r.model_dump(mode="json") for r in generation.trace]),
            "qc_findings.json": json_bytes([f.model_dump(mode="json") for f in report.findings]),
            "action_items.json": json_bytes([t.model_dump(mode="json") for t in tasks]),
            "run_info.json": json_bytes(run_info),
            "TS_Review.xlsx": workbook_bytes(
                context, selection, generation, runtime, report, run_info
            ),
        }
    )
    return payloads, report


def write_review(
    context,
    runtime,
    selection,
    generation,
    policy,
    output,
    *,
    allow_draft,
    input_hashes,
    upstream_processing=None,
    finalization=None,
):
    if output.exists():
        raise ValueError("Output already exists")
    # Build/reopen before creating the directory, so validation failures leave no partial bundle.
    payloads, report = build_payloads(
        context, runtime, selection, generation, policy, allow_draft=allow_draft
    )
    logical = {
        name: sha256(content) for name, content in payloads.items() if name.endswith(".json")
    }
    manifest = ReviewManifest(
        generated_at=datetime.now(UTC),
        software_version=__version__,
        environment=environment(),
        upstream_acquisition=acquisition(context),
        allow_draft_standards=allow_draft,
        runtime_profile_sha256=runtime_digest(runtime),
        qc_policy_sha256=digest(policy),
        input_hashes=input_hashes,
        upstream_processing=upstream_processing,
        source_artifact_hashes=source_hashes(context, runtime),
        implementation_sha256=implementation_hashes(),
        files={name: sha256(value) for name, value in sorted(payloads.items())},
        logical_hashes=logical,
        finalization=finalization,
    )
    output.mkdir(parents=True, exist_ok=False)
    for name, value in sorted(payloads.items()):
        with (output / name).open("xb") as stream:
            stream.write(value)
    with (output / "run_manifest.json").open("xb") as stream:
        stream.write(json_bytes(manifest.model_dump(mode="json")))
    tasks = action_items(context, selection, generation, runtime, report)
    return 1 if any(t.blocking for t in tasks) else 0


def review(*, manifest: Path, output: Path, qc_policy: Path | None = None):
    if output.exists():
        raise ValueError("Output already exists")
    saved, context, runtime, selection, generation = read_processing_bundle(
        manifest, check_implementation=False
    )
    if saved.stage != "generate" or generation is None:
        raise ValueError("Review requires a complete generation bundle")
    policy = QCPolicy.model_validate_json(qc_policy.read_bytes()) if qc_policy else default_policy()
    return write_review(
        context,
        runtime,
        selection,
        generation,
        policy,
        output,
        allow_draft=saved.allow_draft_standards,
        input_hashes={
            "generation_manifest": sha256(manifest.read_bytes()),
            **{"generation:" + k: v for k, v in saved.files.items()},
            "qc_policy": sha256(qc_policy.read_bytes()) if qc_policy else digest(policy),
        },
        upstream_processing=saved,
    )


def replay_review(*, manifest: Path, output: Path):
    if output.exists():
        raise ValueError("Output already exists")
    saved = ReviewManifest.model_validate_json(manifest.read_bytes())
    root = manifest.parent
    if set(saved.files) != REVIEW_FILES or {
        p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()
    } != REVIEW_FILES | {manifest.name}:
        raise ValueError("Invalid review bundle inventory")
    for name, expected in saved.files.items():
        if sha256(safe_path(root, name).read_bytes()) != expected:
            raise ValueError(
                "Review bundle hash mismatch; workbook annotations cannot be replayed as approvals"
            )
    if (
        saved.implementation_sha256 != implementation_hashes()
        or saved.environment != environment()
        or saved.software_version != __version__
    ):
        raise ValueError("Replay requires the saved implementation and runtime versions")

    def load(name, cls):
        return cls.model_validate_json((root / name).read_bytes())

    context = load("study_facts.json", StudyContext)
    runtime = load("runtime_profile.json", RuntimeProfile)
    selection = load("parameter_selection.json", ParameterSelection)
    generation = load("ts_generation.json", TSGeneration)
    policy = load("qc_policy.json", QCPolicy)
    if saved.finalization and (
        saved.finalization.generation_sha256 != digest(generation)
        or context.identity_review is None
        or any(t.review_state == "provisional" for t in generation.trace)
    ):
        raise ValueError("Finalization does not match the reviewed TS generation")
    if (
        saved.source_artifact_hashes != source_hashes(context, runtime)
        or saved.runtime_profile_sha256 != runtime_digest(runtime)
        or saved.qc_policy_sha256 != digest(policy)
        or saved.upstream_acquisition != acquisition(context)
    ):
        raise ValueError("Review provenance ledger differs from saved inputs")
    payloads, _ = build_payloads(
        context, runtime, selection, generation, policy, allow_draft=saved.allow_draft_standards
    )
    logical = {
        name: sha256(content) for name, content in payloads.items() if name.endswith(".json")
    }
    if logical != saved.logical_hashes:
        raise ValueError("Logical QC/review replay differs")
    return write_review(
        context,
        runtime,
        selection,
        generation,
        policy,
        output,
        allow_draft=saved.allow_draft_standards,
        input_hashes=saved.input_hashes,
        upstream_processing=saved.upstream_processing,
        finalization=saved.finalization,
    )


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Offline QC and exception-first TS review workbook"
    )
    parser.add_argument(
        "--manifest", type=Path, required=True, help="Saved generation bundle manifest"
    )
    parser.add_argument(
        "--output", type=Path, required=True, help="New directory; never overwrites"
    )
    parser.add_argument(
        "--qc-policy", type=Path, help="Explicit versioned project QC disposition policy"
    )
    try:
        status = review(**vars(parser.parse_args(argv)))
    except (OSError, ValueError, TypeError, KeyError, IndexError):
        print(
            json.dumps(
                {
                    "code": "REVIEW_STAGE_INPUT_ERROR",
                    "severity": "error",
                    "message": (
                        "Invalid generation bundle, profile, QC policy, Excel text or output "
                        "path. Verify hashes and structured contracts; "
                        "use a new output directory."
                    ),
                }
            ),
            file=sys.stderr,
        )
        return 2
    print("Wrote local TS review bundle. Open Exceptions first; annotations do not change JSON.")
    return status
