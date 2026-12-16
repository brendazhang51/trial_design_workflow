"""Six-sheet literal review workbook. JSON is authoritative; edits are annotations."""

import io
import math
from datetime import datetime

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.hyperlink import Hyperlink

from .generation import BASE_COLUMNS
from .qc import QCReport, excel_escaped
from .serialization import canonical_json
from .study_context import digest
from .triage import action_items, task_findings

SHEETS = ("Exceptions", "TS_Draft", "Parameter_Audit", "Study_Facts", "Evidence", "Run_Info")
NOTICE = (
    "Draft for programmer review. Use yellow Review_Action fields, then explicitly "
    "apply the review to regenerate. Notes never approve data automatically."
)
# Keep long review text legible instead of putting 32,767 characters in a single cell.
DISPLAY_PART_UNITS = 1200


def display_parts(value, max_units=DISPLAY_PART_UNITS):
    if value is None or isinstance(value, (int, float, bool)):
        return [value]
    if not isinstance(value, str):
        value = canonical_json(value)
    text = excel_escaped(value)
    parts, part, units = [], [], 0
    for char in text:
        size = 2 if ord(char) > 0xFFFF else 1
        if units + size > max_units:
            parts.append("".join(part))
            part, units = [], 0
        part.append(char)
        units += size
    return parts + ["".join(part)]


def _refs(refs):
    return "; ".join(f"{r.source_id}: {r.locator}" for r in refs)


def _predicate(trace):
    result = "unknown" if trace.result is None else "true" if trace.result else "false"
    subject = trace.fact_key or trace.rule_id or "group"
    line = f"{trace.op} {subject}: {result}. {trace.reason}"
    return "\n".join((line, *(_predicate(child) for child in trace.children)))


def review_tables(context, selection, generation, runtime, report: QCReport, run_info):
    """Rows remain plain data; no workbook references feed business logic."""
    report = task_findings(action_items(context, selection, generation, runtime, report), report)
    evidence_rows, links = [], {}
    parameters_by_fact = {}
    for decision in selection.decisions:
        for fact_id in decision.input_fact_ids:
            parameters_by_fact.setdefault(fact_id, []).append(decision.tsparmcd)
    records_by_fact = {}
    for trace in generation.trace:
        for fact_id in trace.input_fact_ids:
            records_by_fact.setdefault(fact_id, []).append(trace.tsseq)

    def evidence_row(fact_id, role, citation):
        evidence_id = digest(citation)
        links.setdefault(evidence_id, len(evidence_rows))
        evidence_rows.append(
            dict(
                Evidence_ID=evidence_id,
                Fact_ID=fact_id,
                Role=role,
                TSSEQ=records_by_fact.get(fact_id, []),
                Parameters=parameters_by_fact.get(fact_id, []),
                Source_ID=citation.source_id,
                PDF_Page_Index=citation.pdf_page_index,
                Printed_Page=citation.printed_page,
                Start=citation.start,
                End=citation.end,
                Exact_Quote=citation.quote,
                Locator=citation.locator,
                Source_SHA256=citation.source_sha256,
            )
        )

    facts = {f.fact_id: f for f in context.facts}
    proposals = (
        {f.fact_id: f for f in context.source_proposals.facts} if context.source_proposals else {}
    )
    fact_rows = []
    for fact in context.facts:
        for citation in fact.evidence:
            evidence_row(fact.fact_id, "fact", citation)
        proposal = proposals.get(fact.proposal_id)
        fact_rows.append(
            dict(
                Fact_ID=fact.fact_id,
                Fact_Key=fact.fact_key,
                Status=fact.status,
                Raw_Value=fact.raw_value,
                Proposed_Value=fact.proposed_value,
                Reviewed_Value=fact.reviewed_value,
                Review_Action=None,
                Corrected_Value=None,
                Review_Note=None,
                Null_Flavor=fact.null_flavor,
                Alternatives=proposal.alternatives if proposal else (),
                Extraction_Status=proposal.status if proposal else "human_curated_input",
                Explanation=proposal.explanation if proposal else None,
                Source_Type=fact.source_type,
                Cardinality_Key=fact.cardinality_key,
                Unit=fact.unit,
                Evidence_Refs="; ".join(digest(e) for e in fact.evidence),
                Review=fact.review.model_dump(mode="json") if fact.review else None,
                External_Coding=fact.coding.model_dump() if fact.coding else None,
                TSSEQ=records_by_fact.get(fact.fact_id, []),
                Parameters=parameters_by_fact.get(fact.fact_id, []),
                Proposal_ID=fact.proposal_id,
                Proposal_SHA256=fact.proposal_sha256,
                Reviewer_Notes=None,
            )
        )
    if context.identity_review:
        for citation in context.identity_review.evidence:
            evidence_row("study_identity", "identity", citation)
    elif context.identity_proposal:
        for citation in context.identity_proposal.evidence:
            evidence_row("study_identity", "proposed_identity", citation)
    for review in context.complete_collections:
        for citation in review.evidence:
            evidence_row(review.fact_key, "collection_completeness", citation)
    if context.source_proposals:
        for i, rejected in enumerate(context.source_proposals.rejected_proposals):
            # Rejected evidence is explicitly UNVERIFIED, never linked as generated TS evidence.
            for e in rejected.proposal.evidence:
                evidence_rows.append(
                    dict(
                        Evidence_ID=f"rejected:{i}",
                        Fact_ID=f"rejected:{i}",
                        Role="rejected_unverified_proposal",
                        TSSEQ=[],
                        Parameters=[],
                        Source_ID=e.document_id,
                        PDF_Page_Index=e.pdf_page_index,
                        Printed_Page=e.printed_page,
                        Start=e.start,
                        End=e.end,
                        Exact_Quote=e.quote,
                        Locator=e.section or e.table,
                        Source_SHA256=e.document_sha256,
                    )
                )
            fact_rows.append(
                dict(
                    Fact_ID=f"rejected:{i}",
                    Fact_Key=rejected.proposal.fact_key,
                    Status="rejected_proposal",
                    Raw_Value=rejected.proposal.raw_value,
                    Proposed_Value=None,
                    Reviewed_Value=None,
                    Null_Flavor=None,
                    Alternatives=(),
                    Extraction_Status=rejected.proposal.status,
                    Explanation=rejected.codes,
                    Source_Type="protocol",
                    Cardinality_Key=rejected.proposal.cardinality_key,
                    Unit=rejected.proposal.unit,
                    Evidence_Refs=f"rejected:{i}",
                    Review=None,
                    External_Coding=None,
                    TSSEQ=[],
                    Parameters=[],
                    Proposal_ID=None,
                    Proposal_SHA256=None,
                    Reviewer_Notes=None,
                )
            )
    exceptions = []
    for f in report.findings:
        parameter_codes = (f.parameter or "").split(", ") if f.parameter else []
        compact_parameters = ", ".join(parameter_codes[:12])
        if len(parameter_codes) > 12:
            compact_parameters += f" (+{len(parameter_codes) - 12} more in action_items.json)"
        proposed_summary = [
            f"{facts[i].fact_key}: "
            f"{(facts[i].proposed_value or facts[i].raw_value or 'needs source')[:100]}"
            for i in f.fact_ids[:3]
            if i in facts
        ]
        if len(f.fact_ids) > 3:
            proposed_summary.append(
                f"{len(f.fact_ids) - 3} more facts in Study_Facts/action_items.json"
            )
        exceptions.append(
            dict(
                Blocking=f.blocking,
                Severity=f.severity,
                Parameter=compact_parameters or None,
                Code=f.code,
                Message=f.message,
                Action_Needed=f.remediation,
                Owner=None,
                Review_Status="open",
                Note=None,
                Raw_Proposal="\n".join(proposed_summary) or None,
                Evidence_Refs="; ".join(digest(e) for e in f.evidence[:3]),
                Rule_Source=_refs(f.authority_refs[:3]),
                Rule_IDs=f.rule_ids[:3],
                Fact_IDs=f.fact_ids[:3],
                TSSEQ=f.tsseq,
                Artifact=f.artifact,
                Field=f.field,
                Finding_ID=f.finding_id,
            )
        )
    if not exceptions:
        exceptions.append(
            dict(
                Blocking=False,
                Severity="info",
                Parameter=None,
                Code="NO_OPEN_EXCEPTIONS",
                Message="No open exceptions in this run. Programmer review is still required.",
                Action_Needed="Review the draft and its evidence.",
                Owner=None,
                Review_Status="noted",
                Note=None,
                Raw_Proposal=None,
                Evidence_Refs=None,
                Rule_Source=None,
                Rule_IDs=None,
                Fact_IDs=None,
                TSSEQ=None,
                Artifact=None,
                Field=None,
                Finding_ID=None,
            )
        )
    parameter_map = {p.tsparmcd: p for p in runtime.profile.parameters}
    audit = []
    for d in selection.decisions:
        p = parameter_map[d.tsparmcd]
        audit.append(
            dict(
                TSPARMCD=d.tsparmcd,
                TSPARM=p.tsparm,
                Decision=d.decision,
                Rationale=d.rationale,
                Missing_Prerequisites=d.missing_prerequisites,
                Exception_Codes=d.exception_codes,
                Generated_Records=sum(r.TSPARMCD == d.tsparmcd for r in generation.records),
                Rule_ID=d.rule_id,
                Rule_Version=d.rule_version,
                Predicate=_predicate(d.predicate),
                Fact_IDs=d.input_fact_ids,
                Fact_Hashes=d.input_fact_hashes,
                Min_Records=d.min_records,
                Max_Records=d.max_records,
                Repeat_Keys=d.repeat_keys,
                Group_Keys=d.group_keys,
                Authority_Refs=_refs(d.authority_refs),
                Automation_Level=p.automation_level,
                Reviewer_Notes=None,
                Review_Action=None,
                Corrected_Value=None,
                Review_Note=None,
            )
        )
    run_rows = [dict(Item=k, Value=v) for k, v in sorted(run_info.items())]
    tables = {
        "Exceptions": exceptions,
        "TS_Draft": [
            {k: r.model_dump().get(k) for k in generation.columns} for r in generation.records
        ],
        "Parameter_Audit": audit,
        "Study_Facts": fact_rows,
        "Evidence": evidence_rows,
        "Run_Info": run_rows,
    }
    # Explicit headers also cover zero-fact and zero-record runs.
    headers = {
        "Exceptions": tuple(exceptions[0]),
        "TS_Draft": generation.columns or BASE_COLUMNS,
        "Parameter_Audit": tuple(audit[0]) if audit else ("TSPARMCD", "Decision", "Rationale"),
        "Study_Facts": tuple(fact_rows[0])
        if fact_rows
        else (
            "Fact_ID",
            "Fact_Key",
            "Status",
            "Raw_Value",
            "Proposed_Value",
            "Reviewed_Value",
            "Reviewer_Notes",
        ),
        "Evidence": (
            "Evidence_ID",
            "Fact_ID",
            "Role",
            "TSSEQ",
            "Parameters",
            "Source_ID",
            "PDF_Page_Index",
            "Printed_Page",
            "Start",
            "End",
            "Exact_Quote",
            "Locator",
            "Source_SHA256",
        ),
        "Run_Info": ("Item", "Value"),
    }
    return tables, headers, links


def expanded_rows(rows, headers, *, ts=False):
    output = []
    original_positions = []
    for row in rows:
        original_positions.append(len(output) + 3)
        if ts:
            values = tuple(row.get(k) for k in headers)
            for value in values:
                if isinstance(value, str) and (
                    excel_escaped(value) != value or len(value.encode("utf-16-le")) // 2 > 32767
                ):
                    raise ValueError("TS text cannot be represented faithfully in an Excel cell")
            output.append(values)
        else:
            chunks = [
                display_parts(row.get(k), min(DISPLAY_PART_UNITS, (_width(k) - 3) * 18))
                for k in headers
            ]
            count = max(map(len, chunks))
            for i in range(count):
                # Repeat identifiers so continuation rows remain associated after filtering.
                identifying = {
                    "Finding_ID",
                    "Fact_ID",
                    "Evidence_ID",
                    "TSPARMCD",
                    "Item",
                    "Blocking",
                    "Severity",
                    "Parameter",
                    "Code",
                    "TSSEQ",
                }
                values = [
                    p[i]
                    if i < len(p)
                    else p[0]
                    if (j == 0 or headers[j] in identifying) and len(p) == 1
                    else None
                    for j, p in enumerate(chunks)
                ]
                output.append((*values, f"{i + 1}/{count}"))
    if len(output) > 1048574:
        raise ValueError("Review table exceeds Excel row capacity")
    return output, original_positions


def _width(header):
    if header in {
        "Fact_ID",
        "Fact_IDs",
        "Fact_Hashes",
        "Evidence_Refs",
        "Proposal_ID",
        "Proposal_SHA256",
        "Evidence_ID",
        "Source_SHA256",
        "Finding_ID",
    }:
        return 44
    if header in {"Review", "External_Coding"}:
        return 55
    if header in {
        "Message",
        "Action_Needed",
        "Rationale",
        "Raw_Value",
        "Proposed_Value",
        "Reviewed_Value",
        "Exact_Quote",
        "Value",
    }:
        return 68
    if header in {
        "Blocking",
        "Severity",
        "TSSEQ",
        "Start",
        "End",
        "Generated_Records",
        "Min_Records",
        "Max_Records",
        "PDF_Page_Index",
        "Printed_Page",
        "DOMAIN",
    }:
        return 15
    if header in {"Note", "Reviewer_Notes", "Locator", "Rule_Source", "Predicate", "Raw_Proposal"}:
        return 55
    if header == "TSVAL":
        return 80
    return max(20, min(44, len(header) + 4))


def workbook_bytes(context, selection, generation, runtime, report, run_info):
    tables, headers, links = review_tables(
        context, selection, generation, runtime, report, run_info
    )
    workbook = Workbook()
    workbook.remove(workbook.active)
    workbook.properties.title = "SDTM TS draft for programmer review"
    workbook.properties.creator = "trial-ts"
    workbook.properties.created = workbook.properties.modified = datetime(2000, 1, 1)
    workbook.calculation = None  # No formulas or workbook-driven decisions.
    expected, positions = {}, {}
    for name in SHEETS:
        sheet = workbook.create_sheet(name)
        cols = headers[name] + (() if name == "TS_Draft" else ("Presentation_Part",))
        rows, positions[name] = expanded_rows(tables[name], headers[name], ts=name == "TS_Draft")
        expected[name] = (cols, rows)
        notice = (
            (
                "PROVISIONAL TS DRAFT. Evidence-supported proposals; "
                "explicit programmer review is required."
            )
            if name == "TS_Draft" and any(t.review_state == "provisional" for t in generation.trace)
            else "TS dataset values only. Review evidence and annotations on the other sheets."
            if name == "TS_Draft"
            else NOTICE
        )
        sheet.cell(1, 1, notice).data_type = "s"
        sheet.cell(1, 1).font = Font(name="Arial", size=10, italic=True, color="475569")
        sheet.row_dimensions[1].height = 25
        for row_index, values in enumerate((cols, *rows), 2):
            for col_index, value in enumerate(values, 1):
                cell = sheet.cell(row_index, col_index, value)
                if isinstance(value, str):
                    cell.data_type = "s"
                    cell.number_format = "@"
                cell.font = Font(name="Arial", size=10, color="172B4D")
                cell.alignment = Alignment(
                    horizontal="left" if isinstance(value, str) else "right",
                    vertical="top",
                    wrap_text=True,
                )
                if row_index == 2:
                    cell.font = Font(name="Arial", size=10, bold=True, color="FFFFFF")
                    cell.fill = PatternFill("solid", fgColor="243B53")
                    cell.alignment = Alignment(
                        horizontal="center", vertical="center", wrap_text=True
                    )
                elif cols[col_index - 1] in {
                    "Owner",
                    "Review_Status",
                    "Note",
                    "Reviewer_Notes",
                    "Review_Action",
                    "Corrected_Value",
                    "Review_Note",
                }:
                    cell.fill = PatternFill("solid", fgColor="FFF2CC")
            if row_index > 2:
                lines = max(
                    (
                        sum(
                            max(1, math.ceil(len(line) / (_width(cols[i]) - 3)))
                            for line in str(v or "").split("\n")
                        )
                        for i, v in enumerate(values)
                    ),
                    default=1,
                )
                sheet.row_dimensions[row_index].height = min(409, max(30, 14 * lines + 6))
        for index, column in enumerate(cols, 1):
            sheet.column_dimensions[get_column_letter(index)].width = _width(column)
        sheet.row_dimensions[2].height = 32
        sheet.freeze_panes = "D3" if name == "TS_Draft" else "C3"
        sheet.auto_filter.ref = f"A2:{get_column_letter(len(cols))}{max(2, sheet.max_row)}"
        sheet.sheet_view.showGridLines = False
        sheet.sheet_properties.pageSetUpPr.fitToPage = True
        sheet.page_setup.orientation = "landscape"
        sheet.page_setup.fitToWidth = 1
        sheet.page_setup.fitToHeight = 0
        sheet.print_title_rows = "1:2"
        if name == "Exceptions":
            sheet.sheet_properties.tabColor = "B45309"
            status_col = get_column_letter(cols.index("Review_Status") + 1)
            validation = DataValidation(
                type="list", formula1='"open,in_review,noted"', allow_blank=False
            )
            validation.showErrorMessage = True
            validation.errorTitle = "Annotation status only"
            validation.error = (
                "Choose open, in_review, or noted. This does not resolve JSON findings."
            )
            validation.errorStyle = "stop"
            sheet.add_data_validation(validation)
            validation.add(f"{status_col}3:{status_col}{sheet.max_row}")
            for row in sheet.iter_rows(min_row=3):
                if row[0].value is True:
                    for cell in row[:6]:
                        cell.fill = PatternFill("solid", fgColor="FEE2E2")
        if name == "TS_Draft":
            sheet.sheet_properties.tabColor = "243B53"
        if name == "Study_Facts" and "Review_Action" in cols and sheet.max_row >= 3:
            letter = get_column_letter(cols.index("Review_Action") + 1)
            validation = DataValidation(
                type="list", formula1='"confirm,correct,reject"', allow_blank=True
            )
            validation.showErrorMessage = True
            validation.errorStyle = "stop"
            sheet.add_data_validation(validation)
            validation.add(f"{letter}3:{letter}{sheet.max_row}")
    # Link only inside the workbook. Source text can never create external links or formulas.
    for name in ("Exceptions", "Study_Facts"):
        cols = expected[name][0]
        if "Evidence_Refs" in cols:
            for row in workbook[name].iter_rows(min_row=3):
                cell = row[cols.index("Evidence_Refs")]
                first = str(cell.value or "").split("; ")[0]
                if first in links:
                    target_row = positions["Evidence"][links[first]]
                    cell.hyperlink = Hyperlink(
                        ref=cell.coordinate, location=f"'Evidence'!A{target_row}"
                    )
                    cell.font = Font(name="Arial", size=10, color="1D4ED8", underline="single")
    target = io.BytesIO()
    workbook.save(target)
    workbook.close()
    content = target.getvalue()
    verify_workbook(content, expected)
    return content


def verify_workbook(content, expected):
    workbook = load_workbook(io.BytesIO(content), data_only=False)
    try:
        if tuple(workbook.sheetnames) != SHEETS:
            raise ValueError("Invalid review workbook sheets")
        for name, (columns, rows) in expected.items():
            sheet = workbook[name]
            if tuple(c.value for c in sheet[2]) != columns:
                raise ValueError("Invalid review workbook columns")
            actual = (
                list(sheet.iter_rows(min_row=3, values_only=True)) if sheet.max_row >= 3 else []
            )

            def normalize(row):
                return tuple(None if v == "" else v for v in row)

            if actual != [normalize(row) for row in rows]:
                raise ValueError("Review workbook values differ from the saved JSON projection")
            if not sheet.freeze_panes or not sheet.auto_filter.ref:
                raise ValueError("Review workbook navigation is missing")
            for row in sheet:
                for cell in row:
                    if cell.data_type == "f" or cell.hyperlink and cell.hyperlink.target:
                        raise ValueError("Unexpected formula or external hyperlink")
        if not workbook["Exceptions"].data_validations.count:
            raise ValueError("Missing review annotation validation")
    finally:
        workbook.close()
