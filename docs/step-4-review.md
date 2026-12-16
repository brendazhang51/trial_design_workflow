# QC and Excel review — development workflow

Version `0.8.0.dev0` adds Step 4 on `step4-qc-excel`. It consumes a complete saved
Step 3 generation bundle, rechecks its structured inputs, and writes
`TS_Review.xlsx` with the JSON needed to audit and replay the result. The approved
clinical v3 content is unchanged. Real-study accuracy and the remaining MVP
evaluation gates are still open.

## Export a review bundle

First complete [selection and generation](steps-2-3.md) with an explicit profile.
Then, from the repository root:

```sh
uv run --locked trial-ts review \
  --manifest outputs/generation-01/run_manifest.json \
  --output outputs/review-01
```

The output directory must be new. The command verifies the generation manifest's
closed file inventory, hashes, source ledger, logical data and sidecars before
reading them. QC then recomputes selection and generation from the saved context
and profile. Changed or stale results remain blocking findings; input hash or
schema failures stop before export. This command needs no original PDF, registry,
model service or network connection.

Exit codes are `0` for no blocking findings, `1` for an exported bundle with open
blockers, and `2` for invalid input or an unrepresentable output. Exit `0` does not
mean approval, no warnings, clinical accuracy or submission readiness. Read
`qc_report.json` for `no_open_exceptions`, `open_findings` or `open_blockers`.

## Review the workbook

The sheets always appear in this order:

| Sheet | How to use it |
| --- | --- |
| **Exceptions** | Start here. Blocking findings appear first, then severity, parameter and stable finding ID. Inspect the action needed, raw proposal, evidence link and rule/source. Use the yellow owner, annotation-status and note fields for review notes. |
| **TS_Draft** | Only generated included records and explicitly permitted null-flavor records. All eleven base variables appear in the profile's order, with enabled continuation columns where applicable. No review variables are added to the dataset. |
| **Parameter_Audit** | Every candidate parameter, including exclusions and unresolved cases, with rationale, prerequisites, predicate trace, cardinality and rule provenance. |
| **Study_Facts** | Raw observations, proposals, reviewed values, alternatives, source type, review provenance and evidence references. Rejected extraction proposals remain clearly marked as unverified. |
| **Evidence** | Exact quotes, source/hash, PDF page index, printed-page label when available, character offsets and linked fact/record identifiers. Identity and collection-completeness evidence remain distinct. |
| **Run_Info** | Selected standards and source dates/hashes, software/parser/provider settings, QC policy, commands and reproducibility limits. |

Headers are on row 2, with filters and frozen headers/identifier columns. The
Exceptions annotation status accepts `open`, `in_review` or `noted`. These are
notes only: selecting `noted` does not resolve a JSON finding, verify a value or
recalculate TS. Keep an annotated copy outside the immutable bundle and revise
structured inputs through the existing review process before a new run.

A no-finding run contains an explicit “No open exceptions” row. A run without
reviewed identity/facts can have an empty TS_Draft while retaining all candidate
decisions, facts and findings. Missing data does not become an exclusion or a
null flavor.

## What QC checks

QC is a separate deterministic stage. It does not trust a supplied findings list.
It compares saved results with regeneration and checks required variable metadata,
parameter/code/label pairs, logical repeat keys, required values and cardinality,
active terminology, exact external dictionary coding, reviewed fact hashes,
evidence, derivation provenance, source-type semantics and identity.

The Step 2–3 boundary schemas already reject invalid types, duplicate sequences,
invalid TSVAL/TSVALNF combinations and code/reference dependency failures. Such
malformed input stops before a workbook can present it as a valid TS dataset.
Pending facts and manual/external applicability remain visible even when they
produce no TS record. Original extraction findings and rejected proposals also
remain review findings. Planned/actual and registry/SDTM meanings are never
interchanged to fill a gap.

Each QC finding has a stable ID, family, severity, blocking flag, affected
artifact/field/parameter/record, fact IDs, evidence, rule/source references and
remediation. The default `ts-programmer-review` version `1` policy is a **project
review policy**, not a CDISC conformance catalog or regulator ruleset. It is saved
as `qc_policy.json`; the QC report binds its hash to the exact runtime profile.

An explicitly supplied policy can classify the eight families and override named
finding dispositions:

```sh
uv run --locked trial-ts review \
  --manifest outputs/generation-01/run_manifest.json \
  --qc-policy /authorized/path/review-policy.json \
  --output outputs/review-custom-01
```

Use a new policy version for changes. The policy contract and report schema are
included in `trial-ts schemas`. Severity overrides are recorded; they cannot
approve facts or alter the selected standards content.

## Text and source handling

All source strings are literal Excel text, including values starting with `=`,
`+`, `-` or `@`. There are no data formulas, macros or external hyperlinks.
Evidence links navigate only inside the workbook. TSSEQ is numeric; TS character
values, including partial ISO dates and codes, remain text.

Long review-table fields use numbered `Presentation_Part` continuation rows, with
stable identifiers repeated. Each part is capped by its column width and at most
1200 UTF-16 units. Join parts in order to recover the displayed text; illegal XML
characters use visible Unicode escapes. The exact original remains in JSON.
These display parts do not enable TSVAL continuation or change v3's
`block_for_review` policy. TS cells that cannot fit Excel faithfully stop export
instead of truncating or silently changing the dataset. Full protocol page bodies
are retained only in local saved context; the workbook exports cited quotes.
Logs and CLI errors do not echo protocol text.

## Saved bundle and replay

Alongside the workbook, the bundle contains:

- `study_facts.json`: validated study context, including original Step 1 proposals
  when supplied, exact source snapshots and documented review inputs. This is the
  downstream context contract, not a replacement Study Facts v2 extraction result.
- `runtime_profile.json` and `parameter_selection.json`: pinned standards,
  variable metadata and full parameter decisions.
- `ts_generation.json`, `ts_records.json` and `record_trace.json`: TS proposals and
  their complete fact, evidence, derivation and terminology trace.
- `qc_policy.json`, `qc_report.json` and `qc_findings.json`: saved triage policy and
  machine-readable findings.
- `run_info.json` and `run_manifest.json`: environment/provenance, input hashes,
  source/asset ledger, implementation hashes and a closed output inventory.

The original generation-stage manifest is also retained inside the review
manifest, including its implementation hashes and runtime provenance.

The manifest hashes every other bundle file; it cannot hash itself. Hashes check
integrity, not source authenticity or reviewer credentials. Retain an external
manifest hash when transferring a bundle. Local review uses no network; upstream
saved-response acquisition is labeled unverified, and curated-source acquisition
is labeled not recorded rather than inferred to have been offline.

```sh
uv run --locked trial-ts replay \
  --manifest outputs/review-01/run_manifest.json \
  --output outputs/review-replay-01
```

Replay requires the recorded package, implementation and Python/dependency
versions. It verifies all file hashes, rechecks the source/profile/policy ledger,
recomputes QC and compares every logical JSON artifact before writing a new bundle.
JSON bytes are identical; runtime timestamps are isolated to the manifest.
Workbook ZIP bytes may differ, but every export is reopened and compared cell by
cell with the deterministic projection, including sheet order and literal types.
An edited workbook fails its original bundle hash check; no annotations are
imported. Regenerate earlier-stage bundles with the intended implementation after
an upgrade, or retain the recorded environment for exact historical replay.

The [historical 129-row candidate workbook](history/legacy-workbook.md) remains
available through its unchanged CLI. It is separate from this six-sheet export.
A legacy profile used in the new path retains all 129 manual dispositions and
missing-metadata findings, with no TS rows. Its empty draft uses the eleven base
headers only as a review layout, without claiming source-backed structure support.

No workbook approval import, external lookup, XPT, Define-XML, automated Pinnacle
21 or repository Codex Skill is added by Step 4.
