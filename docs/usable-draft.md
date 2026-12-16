# Usable Draft Milestone

Version `0.9.0.dev0` implements the user-authorized change from reviewed-only
generation to **evidence-supported provisional TS records, followed by explicit
programmer review and regeneration**. This supersedes the earlier no-finalize and
annotation-only import restrictions. It does not approve study values, change the
approved v3 standards content, authorize another model provider, or add domains.

## Open the current Study A draft

The local bundle is `outputs/usable-draft-study-a-2026-10-27/review/`.
Open `TS_Review.xlsx`, start with **TS_Draft**, then use **Exceptions** for actions
and **Study_Facts / Evidence** for the underlying statements. This run contains
24 provisional records across 20 parameters. Its six root-cause action items
replace hundreds of repeated diagnostic rows. Counts describe this development
run, not validated clinical accuracy or complete parameter coverage.

Study A was read semantically in the current Codex session. Its saved response
contains 53 observations: 52 independently grounded proposals and one ambiguous
mixed-blinding observation. Exact quotes, offsets, page indexes, printed-page
labels where available, source hash, request/prompt hashes and reading-page scope
are retained. Python locates/checks the quoted spans and deterministically builds
TS; it does not generate the LLM's interpretations. The CLI labels this as
external Codex-session extraction, not a package-executed API call or regex run.
The exact underlying model identifier is unavailable and is not invented.

The reading scope focuses on identity, synopsis, design, eligibility, treatment,
objectives and endpoints. Unobserved facts are not assertions that information is
absent from the whole protocol. Study B remains untouched. A frozen reviewed
reference set and clinical accuracy evaluation are still pending.

## Generate a usable draft

Prepare the protocol and save a genuine LLM response using the
[Study Facts interface](step-1-study-facts.md). In an explicitly selected Codex
session, read the prepared prompt, fact definitions and page text, propose facts,
and save a schema-valid `ProviderResponse`. Do not manufacture model output with
regex and call it AI. A package import is not itself an LLM execution.

```sh
uv run --locked trial-ts facts extract \
  --prepared outputs/prepared-01 \
  --provider codex-session \
  --response /authorized/path/codex-response.json \
  --provider-name "OpenAI Codex session" \
  --provider-version "your-extraction-session-id" \
  --pages-reviewed 0 1 2 3 \
  --output outputs/llm-facts-01

uv run --locked trial-ts draft \
  --facts outputs/llm-facts-01/study_facts.json \
  --study-id YOUR-STUDY-ID \
  --active-profile config/standards/active-profile.json \
  --output outputs/usable-draft-01
```

`--pages-reviewed` records the actual zero-based reading scope; it is not an
instruction to claim a complete reading. Provider settings that are unavailable
remain null. No separate remote API is enabled. Other external providers still
require explicit selection and authorization.

The saved context preserves **raw**, **proposed**, and **reviewed** values
separately. Only source-bound, unambiguous protocol LLM proposals can populate
provisional records. Missing facts, conflicts, invalid evidence, invalid CT and
unsupported dictionaries cannot. Regex proposals do not qualify for provisional
generation. Study identity also requires a literal source-supported proposal.

`TS_Draft` contains only standard TS variables. A prominent notice identifies
provisional output; per-record review states and values used are in
`record_trace.json`. No HumanReview is fabricated. Applicability derived from
proposed conditions also remains provisional until its supporting facts are
reviewed. The existing `select` interface defaults to reviewed-only behavior;
`--provisional` explicitly enables the new mode, which is saved in selection.

LLM `normalized_value` is a semantic proposal, not an approval or dictionary code.
Raw values and association identifiers must still occur exactly in cited quotes.
Named `semantic-input-v1` aliases normalize limited categories before exact pinned
CT lookup. `literal-duration-v1` converts a single explicit magnitude/unit into
ISO notation without changing units, precision or calendar meaning. These project
normalizers are recorded in trace and implementation hashes; the v3 source
package is unchanged. Unknown aliases remain exceptions. No actual date is
created from a protocol plan. Long text still follows v3's blocking policy.

Repeat keys are grounded association identifiers, not additional observations to
invent. The generator consumes them from the validated cardinality keys. DOSE
uses the dose observation's independently grounded literal unit. Manual external
contracts can generate only after an explicit human review and an exact pinned
dictionary pointer; LLM proposals cannot supply external identifiers.

## Review, then regenerate

1. Keep the original bundle unchanged. Make a separate copy of `TS_Review.xlsx`.
2. In **Study_Facts**, inspect raw/proposed values and linked evidence. Enter
   `confirm`, `correct`, or `reject` in the yellow **Review_Action** field.
3. For `correct`, provide textual **Corrected_Value** and a rationale in
   **Review_Note**. Preserve raw/source/result cells. Blank action means unchanged.
4. Apply the review explicitly with your reviewer identifier and rationale:

```sh
uv run --locked trial-ts review-apply \
  --manifest outputs/usable-draft-01/run_manifest.json \
  --workbook /authorized/path/annotated-review.xlsx \
  --reviewer YOUR-REVIEWER-ID \
  --note "Reviewed protocol evidence and study context" \
  --confirm-study-id \
  --output outputs/reviewed-draft-01
```

The importer compares every immutable value with the source workbook. It rejects
source/result edits, unknown or duplicated fact/part identities, changed
structure, formulas and external links. Study_Facts rows may be sorted; identity
and immutable contents are compared by fact/part keys. Keep other sheets in their
original order. For long display fields, use one consistent action for a fact;
do not paste text fragments as corrections. Filters do not affect import.

`--confirm-study-id` is an explicit review of the source-supported identifier;
it is never inferred from running extraction. Reviewer identity is recorded,
not authenticated by this small CLI. Confirmations, corrections and rejections
retain prior fact snapshots and content hashes in `review_events`; the original
LLM proposals remain unchanged. All later decisions, TS, QC and workbook are
regenerated into a **new** directory. Other workbook notes are annotations only.

After inspecting every eligible proposal, a programmer can explicitly confirm
them in one command instead of filling each workbook action:

```sh
uv run --locked trial-ts review-apply \
  --manifest outputs/usable-draft-01/run_manifest.json \
  --confirm-all-proposals --confirm-study-id \
  --reviewer YOUR-REVIEWER-ID --note "Reviewed all supported proposals" \
  --output outputs/reviewed-draft-01
```

This flag is a human confirmation, not an automatic step. It does not confirm
missing/ambiguous observations, supply evidence, resolve conflicting sources or
create external coding. The development agent does not run it on real Study A
without the programmer's actual confirmation. New external or actual-study facts
still need documented structured inputs and sources, as described in the
[deterministic input guide](steps-2-3.md).

## Action items and finalization

**Exceptions** presents root causes, not one row for every downstream symptom:

- Confirm supported proposals and identity.
- Resolve a specific conflicting/ambiguous interpretation.
- Supply missing protocol, actual-study, sponsor or external-source facts.
- Repair a genuine structural, terminology, provenance or replay error.

`action_items.json` retains stable task IDs, affected parameters/facts and every
underlying finding ID. Full diagnostics remain in `qc_findings.json` and
`qc_report.json`; no source problem is silently erased. Safe literal Excel text,
unavailable printed-page labels with valid PDF indexes, extraction status messages
and duplicate cardinality symptoms are not separate programmer actions.

```sh
uv run --locked trial-ts finalize \
  --manifest outputs/reviewed-draft-01/run_manifest.json \
  --reviewer YOUR-REVIEWER-ID --note "Completed programmer review" \
  --output outputs/finalized-draft-01
```

Finalization requires reviewed identity, nonempty TS, no provisional records,
no blocking action items, approved standards and an exact independent
regeneration. It records an explicit content-bound `finalized_for_programmer_use`
decision in the new manifest. It does not approve missing facts by omission or
claim submission readiness. A blocked finalize writes no misleading finalized
bundle; complete the remaining action items first.

Exit `1` means a usable review bundle was written with blocking actions. Exit `2`
means invalid input/review or blocked finalization. Saved extraction and draft/
review/finalized bundles can replay offline with their recorded implementation:

```sh
uv run --locked trial-ts replay \
  --manifest outputs/reviewed-draft-01/run_manifest.json \
  --output outputs/reviewed-draft-replay-01
```

Review timestamps are material audit inputs. Runtime timestamps remain isolated
in manifests. Identical saved inputs, decisions, profiles and implementation
produce identical logical outputs. No approval platform, XPT, Define-XML,
automatic external lookup or repository Codex Skill is added.
