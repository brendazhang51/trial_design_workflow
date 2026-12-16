"""Offline, profile-bound QC for TS review drafts. No approval or resolution engine."""

from typing import Literal

from pydantic import Field

from .generation import BASE_COLUMNS, TSGeneration, generate_ts
from .schemas import Digest, Model, Text
from .selection import ParameterSelection, RuntimeProfile, runtime_digest, select_parameters
from .serialization import canonical_json
from .standards.models import SourceRef
from .study_context import Citation, StudyContext, dictionary_term, digest, normalize_context

Family = Literal[
    "structure",
    "applicability",
    "terminology",
    "semantics",
    "traceability",
    "reproducibility",
    "security",
    "presentation",
]


class QCDisposition(Model):
    severity: Literal["error", "warning", "info"]
    blocking: bool


class QCPolicy(Model):
    schema_version: Literal["1"] = "1"
    policy_id: Text
    version: Text
    provenance: Literal["project_review_policy"] = "project_review_policy"
    description: Text
    families: dict[Family, QCDisposition]
    overrides: dict[Text, QCDisposition] = Field(default_factory=dict)


def default_policy() -> QCPolicy:
    """Project checks, not a new CDISC or regulator rule catalog."""
    return QCPolicy(
        policy_id="ts-programmer-review",
        version="1",
        description=(
            "Project review triage; blockers prevent a clean QC result, never workbook export."
        ),
        families={
            f: QCDisposition(severity="error", blocking=True)
            for f in (
                "structure",
                "terminology",
                "semantics",
                "traceability",
                "reproducibility",
                "security",
            )
        }
        | {
            "applicability": QCDisposition(severity="warning", blocking=True),
            "presentation": QCDisposition(severity="info", blocking=False),
        },
        overrides={
            "DRAFT_PROFILE": QCDisposition(severity="warning", blocking=True),
            "DRAFT_CONTENT": QCDisposition(severity="warning", blocking=True),
            "EXCEL_LITERAL_REQUIRED": QCDisposition(severity="info", blocking=False),
            **{
                code: QCDisposition(severity="info", blocking=False)
                for code in (
                    "EXTRACTION_FACT_PROPOSED",
                    "EXTRACTION_FACT_NOT_FOUND",
                    "EXTRACTION_FACT_UNSUPPORTED",
                    "EXTRACTION_CONTEXT_REVIEW_REQUIRED",
                    "EXTRACTION_PRINTED_PAGE_UNRESOLVED",
                )
            },
        },
    )


class QCFinding(Model):
    finding_id: Digest
    code: Text
    family: Family
    severity: Literal["error", "warning", "info"]
    blocking: bool
    status: Literal["open"] = "open"
    artifact: Text
    field: Text | None
    parameter: Text | None
    tsseq: int | None
    fact_ids: tuple[Text, ...]
    evidence: tuple[Citation, ...]
    rule_ids: tuple[Text, ...]
    authority_refs: tuple[SourceRef, ...]
    message: Text
    remediation: Text


class QCReport(Model):
    schema_version: Literal["1"] = "1"
    algorithm_version: Literal["review-qc-v1"] = "review-qc-v1"
    runtime_profile_sha256: Digest
    study_context_sha256: Digest
    selection_sha256: Digest
    generation_sha256: Digest
    policy_sha256: Digest
    result: Literal["open_blockers", "open_findings", "no_open_exceptions"]
    findings: tuple[QCFinding, ...]


def finding_sort(finding: QCFinding):
    return (
        not finding.blocking,
        {"error": 0, "warning": 1, "info": 2}[finding.severity],
        finding.parameter or "",
        finding.finding_id,
    )


def processing_family(code: str) -> Family:
    if code.startswith(("CONTROLLED_", "EXTERNAL_", "NULL_FLAVOR")):
        return "terminology"
    if code.startswith(("TS_STRUCTURE", "TS_RECORD", "REQUIRED_TS", "PARAMETER_", "CONTINUATION_")):
        return "structure"
    if code == "EXCEL_LITERAL_REQUIRED":
        return "presentation"
    if code.startswith(("DRAFT_", "PROFILE_")):
        return "reproducibility"
    if code.startswith(("DATE_", "DURATION_", "RATIO_", "GROUP_", "REPEAT_", "VALUE_TRANSFORM")):
        return "semantics"
    return "applicability"


def excel_escaped(value: str) -> str:
    """Visible display escapes; original text remains untouched in JSON."""

    def allowed(cp):
        return (
            cp in (9, 10, 13)
            or 32 <= cp <= 0xD7FF
            or 0xE000 <= cp <= 0xFFFD
            or 0x10000 <= cp <= 0x10FFFF
        )

    return "".join(c if allowed(ord(c)) else f"\\u{ord(c):04x}" for c in value)


def run_qc(
    context: StudyContext,
    selection: ParameterSelection,
    generation: TSGeneration,
    runtime: RuntimeProfile,
    policy: QCPolicy,
    *,
    allow_draft=False,
) -> QCReport:
    context = normalize_context(StudyContext.model_validate_json(context.model_dump_json()))
    selection = ParameterSelection.model_validate_json(selection.model_dump_json())
    generation = TSGeneration.model_validate_json(generation.model_dump_json())
    policy = QCPolicy.model_validate_json(policy.model_dump_json())
    if set(policy.families) != set(Family.__args__):
        raise ValueError("QC policy must classify all eight review families")
    findings = []
    facts = {f.fact_id: f for f in context.facts}
    parameters = {p.tsparmcd: p for p in runtime.profile.parameters}
    derivations = {d.derivation_id: d for d in runtime.profile.derivations}
    decisions = {d.tsparmcd: d for d in selection.decisions}

    def add(
        code,
        family,
        message,
        *,
        parameter=None,
        field=None,
        seq=None,
        ids=(),
        refs=(),
        artifact="ts_records.json",
        rules=(),
        remediation=None,
    ):
        disposition = policy.overrides.get(code, policy.families[family])
        evidence = {digest(e): e for i in ids if i in facts for e in facts[i].evidence}
        payload = dict(
            code=code,
            family=family,
            **disposition.model_dump(),
            artifact=artifact,
            field=field,
            parameter=parameter,
            tsseq=seq,
            fact_ids=tuple(sorted(ids)),
            evidence=tuple(evidence[k].model_dump(mode="json") for k in sorted(evidence)),
            rule_ids=tuple(sorted(set(rules))),
            authority_refs=tuple(r.model_dump(mode="json") for r in refs),
            message=message,
            remediation=remediation
            or "Review the cited inputs and pinned rule; correct structured inputs and rerun.",
        )
        from .serialization import sha256

        findings.append(QCFinding(finding_id=sha256(canonical_json(payload).encode()), **payload))

    expected_selection = select_parameters(
        context, runtime, allow_draft=allow_draft, mode=selection.mode
    )
    if digest(selection) != digest(expected_selection):
        add(
            "SELECTION_REPLAY_MISMATCH",
            "reproducibility",
            "Saved selection differs from its pinned inputs.",
            artifact="parameter_selection.json",
        )
    expected_generation = generate_ts(context, expected_selection, runtime, allow_draft=allow_draft)
    if digest(generation) != digest(expected_generation):
        add(
            "GENERATION_REPLAY_MISMATCH",
            "reproducibility",
            "Saved TS/trace differs from deterministic regeneration.",
            artifact="ts_generation.json",
        )
    # Never trust a caller-supplied findings list to hide an unresolved upstream issue.
    for finding in expected_generation.findings:
        decision = decisions.get(finding.parameter)
        actions = {
            "STUDY_ID_REVIEW_REQUIRED": (
                "Document study-identity review with an exact source citation "
                "in identity_review, then rerun."
            ),
            "VALUE_SOURCE_MISSING": (
                "Supply the missing fact from the required source type with exact evidence; "
                "keep it pending until reviewed."
            ),
            "VALUE_NOT_REVIEWED": (
                "Review the raw statement and proposal through the existing study-review process; "
                "record the decision in structured inputs."
            ),
            "APPLICABILITY_MANUAL_ASSESSMENT": (
                "Review the named condition inputs against the parameter rule "
                "and supply documented assessments."
            ),
            "APPLICABILITY_NEEDS_EXTERNAL_SOURCE": (
                "Obtain the named external/sponsor source and retain its version, "
                "hash and exact evidence."
            ),
            "EXTERNAL_DICTIONARY_REQUIRED": (
                "Supply a pinned authorized dictionary snapshot and an exact "
                "code/value/reference/version pointer, or keep the exception open."
            ),
            "LONG_TEXT_BLOCKED_BY_PROFILE": (
                "Review the complete source value. The selected profile blocks long text; "
                "do not truncate it or enable continuation without a new profile decision."
            ),
            "DRAFT_PROFILE": (
                "Use an approved profile for clinical review; "
                "this run explicitly opted into draft standards."
            ),
        }
        action = actions.get(finding.code, finding.remediation)
        if decision and decision.missing_prerequisites:
            action += " Required inputs: " + ", ".join(decision.missing_prerequisites) + "."
        add(
            finding.code,
            processing_family(finding.code),
            finding.message,
            parameter=finding.parameter,
            ids=finding.fact_ids,
            refs=finding.authority_refs,
            artifact="ts_generation.json",
            rules=(decision.rule_id,) if decision else (),
            remediation=action,
        )
    if context.source_proposals:
        for finding in context.source_proposals.findings:
            ids = tuple(f.fact_id for f in context.facts if f.fact_key == finding.fact_key)
            add(
                "EXTRACTION_" + finding.code,
                "traceability",
                finding.message,
                artifact="study_facts.json",
                field=finding.fact_key,
                ids=ids,
                remediation=finding.remediation,
            )
        if context.source_proposals.rejected_proposals:
            add(
                "REJECTED_SOURCE_PROPOSALS",
                "traceability",
                "Rejected provider proposals remain in the source audit and require review.",
                artifact="study_facts.json",
            )
    if set(generation.columns) != set(BASE_COLUMNS) | {
        c.name for c in generation.continuation_metadata
    } or len(set(generation.columns)) != len(generation.columns):
        add(
            "TS_COLUMN_STRUCTURE",
            "structure",
            "TS dataset columns differ from the bound variable contract.",
        )
    metadata = {v.name: v for v in generation.variable_metadata}
    if runtime.content is None or generation.variable_metadata != tuple(
        sorted(runtime.content.variables, key=lambda v: v.order)
    ):
        add(
            "VARIABLE_METADATA_MISMATCH",
            "structure",
            "TS variable metadata differs from the selected profile.",
        )
    for decision in selection.decisions:
        if decision.decision not in {"include", "exclude"}:
            add(
                "UNRESOLVED_PARAMETER",
                "applicability",
                "Parameter applicability still requires review.",
                parameter=decision.tsparmcd,
                ids=decision.input_fact_ids,
                refs=decision.authority_refs,
                artifact="parameter_selection.json",
                rules=(decision.rule_id,),
            )
    counts = {}
    seen = set()
    for record, trace in zip(generation.records, generation.trace, strict=True):
        code, seq = record.TSPARMCD, record.TSSEQ
        parameter = parameters.get(code)
        decision = decisions.get(code)
        ids = trace.input_fact_ids
        kwargs = dict(
            parameter=code,
            seq=seq,
            ids=ids,
            refs=trace.authority_refs,
            rules=(trace.derivation_id,),
        )
        counts[code] = counts.get(code, 0) + 1
        if not decision or decision.decision != "include":
            add(
                "NON_INCLUDED_TS_ROW",
                "applicability",
                "A non-included parameter has a TS record.",
                **kwargs,
            )
        if (
            parameter is None
            or record.TSPARM != parameter.tsparm
            or parameter.parameter_status != "active"
        ):
            add(
                "PARAMETER_CODE_LABEL",
                "terminology",
                "Parameter code, label or active status differs from pinned CT.",
                **kwargs,
            )
        if record.STUDYID != context.study_id or (
            context.identity_review is None
            and not (generation.mode == "provisional" and context.identity_proposal)
        ):
            add(
                "STUDY_ID_CONFLICT",
                "semantics",
                "TS identity lacks matching reviewed identity evidence.",
                field="STUDYID",
                **kwargs,
            )
        key = (record.STUDYID, code, canonical_json(trace.cardinality_key))
        if key in seen:
            add(
                "DUPLICATE_LOGICAL_KEY",
                "structure",
                "Duplicate parameter/repeat association.",
                **kwargs,
            )
        seen.add(key)
        for name, value in record.model_dump().items():
            if name in metadata and metadata[name].core == "Req" and value is None:
                add(
                    "REQUIRED_VARIABLE_VALUE",
                    "structure",
                    "Required TS variable is empty.",
                    field=name,
                    **kwargs,
                )
            if isinstance(value, str):
                if excel_escaped(value) != value:
                    add(
                        "ILLEGAL_TS_CHARACTER",
                        "structure",
                        "TS text contains an unrepresentable character.",
                        field=name,
                        **kwargs,
                    )
                if len(value.encode("utf-16-le", errors="surrogatepass")) // 2 > 32767:
                    add(
                        "TS_EXCEL_CELL_LIMIT",
                        "structure",
                        (
                            "TS text exceeds the Excel physical cell limit; "
                            "export cannot preserve the TS table."
                        ),
                        field=name,
                        **kwargs,
                    )
                if value.lstrip().startswith(("=", "+", "-", "@")):
                    add(
                        "EXCEL_LITERAL_REQUIRED",
                        "presentation",
                        "Formula-like source text is stored as a literal string.",
                        field=name,
                        **kwargs,
                    )
        derivation = derivations.get(trace.derivation_id)
        if (
            derivation is None
            or derivation.version != trace.derivation_version
            or not trace.authority_refs
        ):
            add(
                "DERIVATION_PROVENANCE",
                "traceability",
                "Record derivation/provenance cannot be resolved.",
                **kwargs,
            )
        for i, fact_id in enumerate(ids):
            fact = facts.get(fact_id)
            if (
                fact is None
                or i >= len(trace.input_fact_hashes)
                or digest(fact) != trace.input_fact_hashes[i]
            ):
                add(
                    "FACT_TRACE_HASH",
                    "traceability",
                    "Trace fact/hash differs from the saved fact.",
                    **kwargs,
                )
            elif (
                fact.status != "reviewed" or fact.review is None
            ) and trace.review_state != "provisional":
                add(
                    "UNREVIEWED_FACT_IN_TS",
                    "traceability",
                    "An unresolved fact was included in TS.",
                    **kwargs,
                )
            elif derivation and fact.source_type != derivation.source_requirement:
                add(
                    "FACT_SOURCE_SEMANTICS",
                    "semantics",
                    "Planned, actual or external source requirements do not match.",
                    **kwargs,
                )
        if trace.evidence != tuple(e for i in ids if i in facts for e in facts[i].evidence):
            add(
                "EVIDENCE_TRACE_MISMATCH",
                "traceability",
                "Record evidence differs from its source facts.",
                **kwargs,
            )
        if parameter:
            value_profile = next(
                v
                for v in runtime.profile.value_profiles
                if v.value_profile_id == parameter.value_profile_id
            )
            if record.TSVALNF and (
                not value_profile.allow_tsvalnf
                or record.TSVALNF not in value_profile.allowed_null_flavors
                or not any(facts[i].null_flavor == record.TSVALNF for i in ids if i in facts)
            ):
                add(
                    "NULL_FLAVOR_UNSUPPORTED",
                    "terminology",
                    "Null flavor lacks an explicit reviewed proposal and permitted profile rule.",
                    **kwargs,
                )
            if (
                value_profile.value_type == "controlled"
                and not record.TSVALNF
                and not any(
                    t.codelist == value_profile.response_codelist
                    and t.code == record.TSVALCD
                    and t.value == record.TSVAL
                    and t.release == record.TSVCDVER
                    and record.TSVCDREF == value_profile.response_terminology
                    and t.status == "active"
                    for t in runtime.profile.terminology
                )
            ):
                add(
                    "RESPONSE_CT_MISMATCH",
                    "terminology",
                    "Response code/value/version does not resolve to active pinned CT.",
                    **kwargs,
                )
            if value_profile.value_type == "external" and not record.TSVALNF:
                try:
                    if len(trace.external_coding) != 1:
                        raise ValueError("External coding requires a source pointer")
                    term = dictionary_term(context, trace.external_coding[0])
                    matched = (term.code, term.value, term.reference, term.version) == (
                        record.TSVALCD,
                        record.TSVAL,
                        record.TSVCDREF,
                        record.TSVCDVER,
                    )
                except (ValueError, KeyError, IndexError, TypeError):
                    matched = False
                if not matched:
                    add(
                        "EXTERNAL_CODING_MISMATCH",
                        "terminology",
                        "External coding does not match the pinned authorized dictionary entry.",
                        **kwargs,
                    )
    for code, decision in decisions.items():
        if decision.decision == "include" and (
            counts.get(code, 0) < decision.min_records
            or decision.max_records is not None
            and counts.get(code, 0) > decision.max_records
        ):
            add(
                "TS_CARDINALITY",
                "structure",
                "Generated count is outside the selected parameter cardinality.",
                parameter=code,
                refs=decision.authority_refs,
                rules=(decision.rule_id,),
            )
    # Facts excluded from TS remain visible and triaged, including unmapped observations.
    for fact in context.facts:
        if (
            fact.status == "conflict"
            or fact.status == "needs_review"
            and fact.raw_value is not None
        ):
            add(
                "FACT_REVIEW_PENDING",
                "applicability",
                "A saved study fact remains unresolved.",
                ids=(fact.fact_id,),
                artifact="study_facts.json",
                field=fact.fact_key,
            )
    if any(t.review_state == "provisional" for t in generation.trace):
        add(
            "PROVISIONAL_RECORDS",
            "applicability",
            "Evidence-supported TS proposals await explicit programmer confirmation.",
            ids=tuple(
                sorted(
                    {
                        i
                        for t in generation.trace
                        if t.review_state == "provisional"
                        for i in t.input_fact_ids
                    }
                )
            ),
        )
    for artifact, model in (("study_facts.json", context), ("ts_generation.json", generation)):
        payload = model.model_dump(mode="json")

        def scan(value, path, artifact=artifact):
            if isinstance(value, dict):
                for key, child in sorted(value.items()):
                    scan(child, path + "/" + key)
            elif isinstance(value, list):
                for index, child in enumerate(value):
                    scan(child, path + f"/{index}")
            elif isinstance(value, str) and (
                excel_escaped(value) != value
                or len(value.encode("utf-16-le", errors="surrogatepass")) // 2 > 32767
            ):
                add(
                    "EXCEL_DISPLAY_ENCODING",
                    "presentation",
                    (
                        "Long/illegal display text is escaped or continued; "
                        "exact original remains in JSON."
                    ),
                    artifact=artifact,
                    field=path,
                )

        # Do not render full source bodies in the workbook. Only cited evidence is exported.
        if artifact == "study_facts.json":
            payload.pop("sources", None)
        scan(payload, "")
    unique = {f.finding_id: f for f in findings}
    ordered = tuple(sorted(unique.values(), key=finding_sort))
    result = (
        "open_blockers"
        if any(f.blocking for f in ordered)
        else "open_findings"
        if ordered
        else "no_open_exceptions"
    )
    return QCReport(
        runtime_profile_sha256=runtime_digest(runtime),
        study_context_sha256=digest(context),
        selection_sha256=digest(selection),
        generation_sha256=digest(generation),
        policy_sha256=digest(policy),
        result=result,
        findings=ordered,
    )
