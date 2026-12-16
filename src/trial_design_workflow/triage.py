"""Consolidate diagnostic QC into actionable, stable root-cause tasks."""

from typing import Literal

from .qc import QCFinding
from .schemas import Digest, Model, Text
from .serialization import canonical_json, sha256


class ActionItem(Model):
    action_id: Digest
    root_cause: Text
    title: Text
    action_needed: Text
    severity: Literal["error", "warning", "info"]
    blocking: bool
    parameters: tuple[Text, ...]
    fact_ids: tuple[Text, ...]
    finding_ids: tuple[Digest, ...]


def action_items(context, selection, generation, runtime, report):
    facts = {f.fact_id: f for f in context.facts}
    parameters = {p.tsparmcd: p for p in runtime.profile.parameters}
    decisions = {d.tsparmcd: d for d in selection.decisions}
    derivations = {d.derivation_id: d for d in runtime.profile.derivations}
    roots = {}
    for finding in report.findings:
        parameter = parameters.get(finding.parameter)
        linked = [facts[i] for i in finding.fact_ids if i in facts]
        key = finding.field or (linked[0].fact_key if linked else None)
        code = finding.code.removeprefix("EXTRACTION_")
        if (
            code == "CONTEXT_REVIEW_REQUIRED"
            and not any(
                f.status == "needs_review" and f.proposed_value is not None for f in context.facts
            )
            and context.identity_review
        ):
            continue
        if code in {"EXCEL_LITERAL_REQUIRED", "EXCEL_DISPLAY_ENCODING", "FACT_PROPOSED"}:
            continue  # Safe display is handled by export, not an action for the programmer.
        if code in {"PRINTED_PAGE_UNRESOLVED"}:
            continue  # PDF page index remains exact; an unavailable printed label needs no action.
        if code == "MANUAL_MAPPING_REQUIRED":
            root = "supply-source:external"
        elif code in {"REPEAT_ASSOCIATION_MISMATCH", "INVALID_CONDITION_DOMAIN"}:
            root = "supply-source:protocol"
        else:
            root = None
        if code in {"PARAMETER_MIN_CARDINALITY", "TS_CARDINALITY"}:
            continue  # A symptom of the retained missing/mapping cause, not a second task.
        if code == "FACT_REVIEW_PENDING" and all(
            f.raw_value is None and f.status != "conflict" for f in linked
        ):
            continue
        if root:
            pass
        elif code in {"PROVISIONAL_RECORDS", "CONTEXT_REVIEW_REQUIRED"} or (
            code == "FACT_REVIEW_PENDING" and any(f.proposed_value is not None for f in linked)
        ):
            root = "confirm-supported-proposals"
        elif (
            code.startswith(("FACT_", "VALUE_", "APPLICABILITY_")) or code == "UNRESOLVED_PARAMETER"
        ):
            source = derivations[parameter.derivation_id].source_requirement if parameter else None
            if source is None and key:
                matches = [
                    p
                    for p in parameters.values()
                    if key in derivations[p.derivation_id].fact_keys
                    and decisions[p.tsparmcd].decision != "exclude"
                ]
                source = (
                    derivations[matches[0].derivation_id].source_requirement if matches else None
                )
                if not matches:
                    continue
            if any(
                f.status == "conflict" or f.raw_value is not None and f.proposed_value is None
                for f in linked
            ):
                root = "resolve-conflict:" + (key or "context")
            elif any(f.proposed_value is not None for f in linked) and source == "protocol":
                root = "confirm-supported-proposals"
            else:
                root = "supply-source:" + (source or "protocol")
        else:
            root = "fix:" + finding.code + (":" + key if key else "")
        roots.setdefault(root, []).append(finding)
    # Provisional identity is a single explicit action even if all value facts were reviewed.
    if context.identity_review is None and context.identity_proposal and generation.records:
        roots.setdefault("confirm-supported-proposals", [])
    tasks = []
    for root, findings in sorted(roots.items()):
        if root == "confirm-supported-proposals":
            title = "Confirm evidence-supported proposals and study identity"
            action = (
                "Check TS_Draft and Study_Facts against Evidence. Enter confirm, correct or "
                "reject, then explicitly apply the review and regenerate."
            )
        elif root.startswith("supply-source:"):
            source = root.split(":", 1)[1]
            title = "Supply missing " + source.replace("_", " ") + " facts"
            action = (
                "Supply the listed inputs with source evidence, or document a supported "
                "applicability decision. Missing actual/external data must not be "
                "invented from protocol intent."
            )
        elif root.startswith("resolve-conflict:"):
            title = "Resolve conflicting or ambiguous " + root.split(":", 1)[1]
            action = (
                "Compare the source statements, record the chosen interpretation "
                "and rationale, and regenerate."
            )
        else:
            title = findings[0].message
            action = findings[0].remediation
        ids = sorted({i for f in findings for i in f.fact_ids})
        if root == "confirm-supported-proposals":
            ids = sorted(
                set(ids)
                | {
                    f.fact_id
                    for f in context.facts
                    if f.proposed_value is not None and f.status == "needs_review"
                }
            )
        tasks.append(
            ActionItem(
                action_id=sha256(root.encode()),
                root_cause=root,
                title=title,
                action_needed=action,
                severity=min(
                    (f.severity for f in findings),
                    key=lambda s: {"error": 0, "warning": 1, "info": 2}[s],
                    default="warning",
                ),
                blocking=any(f.blocking for f in findings) or root == "confirm-supported-proposals",
                parameters=tuple(sorted({f.parameter for f in findings if f.parameter})),
                fact_ids=tuple(ids),
                finding_ids=tuple(sorted(f.finding_id for f in findings)),
            )
        )
    return tuple(
        sorted(
            tasks,
            key=lambda t: (
                not t.blocking,
                {"error": 0, "warning": 1, "info": 2}[t.severity],
                t.root_cause,
            ),
        )
    )


def task_findings(tasks, report):
    raw = {f.finding_id: f for f in report.findings}
    result = []
    for task in tasks:
        originals = [raw[i] for i in task.finding_ids]
        evidence = {
            canonical_json(e.model_dump(mode="json")): e for f in originals for e in f.evidence
        }
        refs = {canonical_json(r.model_dump()): r for f in originals for r in f.authority_refs}
        result.append(
            QCFinding(
                finding_id=task.action_id,
                code=task.root_cause,
                family="applicability",
                severity=task.severity,
                blocking=task.blocking,
                artifact="action_items.json",
                field=None,
                parameter=", ".join(task.parameters) or None,
                tsseq=None,
                fact_ids=task.fact_ids,
                evidence=tuple(evidence[k] for k in sorted(evidence)),
                authority_refs=tuple(refs[k] for k in sorted(refs)),
                rule_ids=tuple(sorted({r for f in originals for r in f.rule_ids})),
                message=task.title,
                remediation=task.action_needed,
            )
        )
    return report.model_copy(update={"findings": tuple(result)})
