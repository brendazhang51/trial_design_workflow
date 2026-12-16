# Trial Design Workflow: Steps 0–4 pipeline (frozen)

> Repository README until 2026-12-16. On that date the product became the one-click
> TS skill (see the [current README](../../README.md)). The Steps 0–4 package below is
> frozen: kept working and tested, not developed further.

**From a study protocol to a traceable Trial Summary draft.**

Built for statistical programmers working on the CDISC SDTM Trial Summary (TS)
domain. The project brings protocol review, parameter selection, terminology
mapping and QC into one workflow, with the evidence and reasoning kept alongside
the draft for programmer review.

The end-to-end workflow is being developed in stages. **The v3 Master Lookup is
approved, and Steps 1–4 are available as development workflows, including the
exception-first Excel review workbook.** Real-study evaluation remains open.

## How the workflow works

[![Trial Design Workflow: an authorized protocol becomes evidence-linked Study Facts, followed by rule-based parameter selection, TS mapping and generation, and QC with Excel review. The approved Master Lookup supplies the selection and mapping rules. Steps 1–4 are development workflows.](ts-workflow-steps-0-4.svg)](ts-workflow-steps-0-4.svg)

| Step | What happens | What you get |
| --- | --- | --- |
| **0 · Establish the rules** | Use the approved Master Lookup to define each candidate parameter's meaning, applicability, value source and terminology. | A shared, versioned basis for programming decisions. |
| **1 · Read the protocol** | Extract study facts and retain the exact supporting text and page location. Keep conflicting statements and missing information visible. | Study Facts with evidence and review findings. |
| **2 · Select parameters** | Evaluate the facts against the lookup rules. Record why a parameter applies, does not apply, or needs more information. | A study-specific selection and an audit of every candidate parameter. |
| **3 · Build TS records** | Map supported values using the selected terminology and documented derivations, then assign a stable record order. | Reproducible TS record proposals with traceability. |
| **4 · Check and review** | Check structure, terminology, consistency and evidence. Present unresolved issues first. | A TS draft, an exception list and supporting review material. |

**AI proposes study facts. Versioned rules determine parameter selection and value
mapping. Statistical programmers review the interpretation and the draft.**

## What this looks like in practice

Suppose a protocol states: *“A total of 120 participants are planned for enrollment.”*

The extraction step retains **120 as a planned-enrollment proposal**, together with
that exact quote and its page location. The selection and mapping steps
assess its use for `PLANSUB` under the lookup's definition and study context.

If another section gives a different number, both statements stay available for
review. If actual enrollment is unavailable, it remains a separate information
request; the planned count does not fill `ACTSUB`.

The same approach applies to study phase, randomization, blinding, interventions,
objectives, durations and other study characteristics: keep the source, apply the
relevant rule, and make uncertainty visible.

## What you will review

The [Step 4 review workbook](../step-4-review.md) opens with exceptions, followed
by the TS draft and its supporting material.

| Sheet | What it helps you answer |
| --- | --- |
| **Exceptions** | What needs attention, and what information is needed next? |
| **TS_Draft** | What TS records have been proposed for this study? |
| **Parameter_Audit** | Why was each candidate parameter included, excluded or left unresolved? |
| **Study_Facts** | What was extracted, and where are the conflicting or missing facts? |
| **Evidence** | Which exact source statements support the proposals? |
| **Run_Info** | Which documents, standards and rules were used? |

Saved facts, decisions and QC findings accompany the workbook so the same
inputs can reproduce the same logical results. Workbook edits are review
annotations; they do not automatically approve values or change the saved inputs.

## Where the project stands

| Component | Current status |
| --- | --- |
| **Master Lookup · Step 0** | **Approved v3 baseline.** Covers all 133 candidate parameters in the selected CT release, with 282 exact response mappings and a separate 11-variable TS metadata table. |
| **Study Facts · Step 1** | **Development workflow available.** Prepare a local protocol, validate a saved AI response or run the limited regex extractor, inspect findings, and replay the results. |
| **Parameter selection · Step 2** | **Development workflow available.** Evaluate all candidates against the pinned rules, with explicit unknowns and a complete decision audit. |
| **TS mapping and generation · Step 3** | **Development workflow available.** Generate supported TS record proposals from documented reviewed inputs, with exact mappings and a source/rule trace. |
| **QC and the new Excel review workbook · Step 4** | **Development workflow available.** Recheck saved results, open blocking findings first, and review the six-sheet workbook with its reproducible JSON bundle. |

The lookup covers the full candidate universe for review; **133 candidates does
not mean 133 parameters belong in every study**. Approval of the lookup establishes
the rules baseline; extracted study facts and study-specific values retain their
own review states.

Study A is the development case. Study B remains held out for later evaluation.
Clinical extraction accuracy has not yet been established against a frozen,
human-reviewed reference set.

## Try the current workflow

1. **Explore the approved rules.** Read the [Master Lookup guide](../step-0-full-lookup.md).
   After local setup, the readable lookup is in
   `outputs/clinical-ts-v3/review/master_lookup_review.md` (also available as CSV).
2. **Prepare an authorized protocol.** Follow the [Study Facts guide](../step-1-study-facts.md)
   to retain the document's page text and prepare an extraction request.
3. **Extract and inspect facts.** Supply a saved response from an explicitly
   authorized AI session, or choose the limited regex fallback. Review the fact
   proposals, exact evidence, conflicts and unsupported-source findings.
4. **Select and generate.** Supply documented [reviewed structured inputs](../steps-2-3.md)
   to evaluate applicability and generate supported TS record proposals. Unreviewed
   AI proposals keep their pending status; missing values remain exceptions.
5. **Open the review workbook.** Follow the [QC and Excel guide](../step-4-review.md)
   to export the saved generation bundle. Start with Exceptions, then inspect the
   draft, full parameter audit and exact evidence.
6. **Replay the run.** Check that the saved inputs reproduce the same facts,
   parameter decisions and logical TS records.

The current package does not call a model API or upload your protocol. You choose
and authorize the extraction session separately. Today, the new workflow produces
Study Facts, parameter decisions, supported TS record proposals, trace files and
the Excel review bundle. Missing study review inputs can leave TS_Draft empty;
the workbook still presents the pending facts and parameter decisions.

An [earlier candidate-workbook workflow](../history/legacy-workbook.md) remains
available for compatibility. It produces the historical 129-row candidate workbook
and is separate from the staged workflow described above.

## Scope and further reading

The first deliverable is a **TS draft for programmer review**, using SDTM 2.0,
SDTMIG 3.4 and the selected CT 2026-09-25 release. The current scope is TS only,
without a regulator-specific submission profile. Other Trial Design domains,
submission-ready XPT and Define-XML are outside this MVP.

- [Setup and developer notes](../development.md)
- [Approved Master Lookup and build instructions](../step-0-full-lookup.md)
- [Study Facts extraction and replay](../step-1-study-facts.md)
- [Parameter selection and TS generation](../steps-2-3.md)
- [QC and Excel review](../step-4-review.md)
- [Known limitations and remaining work](../known-limitations.md)
- [Documentation index](../README.md)
