# Step 0: offline Master Lookup foundation

For the current 133-parameter clinical profile v3, start with the
[full lookup guide](step-0-full-lookup.md) and [open notes](known-limitations.md).
The foundation and legacy migration described below remain supported.

The Step 0 implementation contract (superseded on 2026-12-16) is
[`docs/history/lean-ts-mvp-implementation-plan.md`](history/lean-ts-mvp-implementation-plan.md).
The baseline is commit `b7825b2f0d06ac7349bb71f3db43f8562240a988`
with 93 passing tests. This increment adds profile maintenance APIs. The existing
`trial-ts --protocol ...`, registry/hybrid workbook behavior and `trial-extract`
remain available until the new stages replace them. The unused Milestone 1
approval engine, `trial-design` CLI and demo were retired in the authorized
cleanup; shared serialization and evidence contracts remain. See
[release notes](history/changes-0.4.md) and [historical docs](history/).

## Confirmed first product scope — 2026-10-26

The user confirmed that the first deliverable is a Trial Design TS domain draft
according to SDTMIG v3.4, including its required variables, for programmer review.
The first profile has no regulator-specific submission context. TS remains the
only domain in this increment; TA, TE, TV and TI are not added by this decision.

For the first clinical profile, record `submission_context` as
`SDTMIG v3.4 TS programmer-review draft; no regulator-specific submission`.
Select `regulator_catalog` and `regulator_guide` as `not_applicable`, each with
that explicit scope rationale. FDA 2026 documents are not a prerequisite for this
profile. SDTM v2.0, SDTMIG v3.4, errata, terminology and applicable CDISC rule
sources require exact versioned provenance. Supplied files are now pinned in the
separate source-backed clinical draft, including the dated public errata snapshot.
The user approved unchanged clinical v3 on 2026-10-27; see the recorded decision
and normal-workflow selection below. The legacy migration profile
continues to describe its original, unresolved context and is not rewritten.

Maintain two separate standards contracts:

- Variable metadata: the exact TS variables, labels, types, core classification,
  codelist/format and implementation notes from the selected guide/model. Include
  all required columns and apply expected/permissible behavior according to the
  pinned source. The separate source-backed draft now captures the 11 base variables;
  runtime structure and source-based QC remain Step 3/4 work. The parameter profile
  alone does not establish full TS runtime support.
- Parameter metadata: which TSPARMCD records apply, their values, repeatability
  and terminology. Keeping a required column does not mean including every
  parameter or filling unavailable values. Protocol-unavailable actual results
  and external-source requirements remain explicit exceptions.

The later TS workbook must use this source-backed variable structure. Its metadata
has been transcribed from the authorized v3.4 source; runtime generation and QC
remain later work. The compatibility path still uses its historical six columns.

## Delivered contracts

`standards/models.py` is the source of truth for the schema-v2 profile. The JSON
Schema export in `schemas/master-lookup-v2.schema.json` is generated from it.
Semantic and cross-file constraints additionally require the Python validator.

A built profile has these independently validated tables:

| File | Contract |
| --- | --- |
| `manifest.json` | Profile/version/scope, all selected standards roles, signoff, output hashes |
| `source_index.json` | Source publisher/version, URL, known dates, license note, local bytes/hash, provenance |
| `master_lookup.csv` | Identity, classification, references to rules/value contracts, cardinality/grouping, automation/review |
| `applicability_rules.json` | Restricted predicate trees and explicit true/false/unknown outcomes |
| `value_profiles.json` | Value type, terminology, null policy, target variables, long-text review policy |
| `derivation_rules.json` | Named transforms, fact inputs and source requirements |
| `grouping_rules.json` | Named grouping keys and provenance; no execution in Step 0 |
| `terminology.csv` | Exact release/codelist/code/value/lifecycle/source |
| `value_maps.csv` | Versioned input aliases to exact pinned response terms |
| `fact_keys.json` | Declared input vocabulary for rule/derivation references |
| `sources/` | Exact staged source bytes retained for offline rebuilding |
| `checksums.json` | Hashes of every packaged file except the checksum inventory itself |

CSV cells are JSON-encoded values, including strings. This deliberately preserves
null, booleans, lists and structured references without ambiguous empty cells or
delimiter conventions. These files are machine assets; the review workbook will
use normal display text in Step 4. No runtime CSV is changed in place.

The manifest explicitly selects SDTM, SDTMIG, errata/known issues, conformance
rules, CT, CT relationships/codetable, regulatory catalog/guide and sponsor rules.
Selections are `pinned`, `missing` or (where permitted) `not_applicable`, always
with a reason. Unknown publication/retrieval dates are stored as null rather than
invented. Actual source files and their declared hashes must be available locally.

Rules use only `all`, `any`, `not`, `fact_present`, `fact_equals`, `fact_in`,
`fact_count`, `fact_status` and explicit `rule_ref`. Cycles and unknown references
fail validation. Unknown outcomes can only request manual or external assessment.
Step 0 validates these contracts; it does not execute applicability or derivations.
The later evaluator must preserve missing facts as unknown, including under `not`.

## Commands

Run from the repository root with the locked environment:

```sh
uv sync --extra dev --locked

# A small synthetic profile exercises the complete builder and validator offline.
uv run python tools/build_master_lookup.py \
  --spec tests/fixtures/standards/minimal-profile/profile.json \
  --output outputs/step0-synthetic

uv run trial-ts standards validate \
  --profile outputs/step0-synthetic --allow-draft-standards

# Build from a reviewed staging specification and immutable sources/ files.
uv run trial-ts standards build \
  --spec path/to/staging/profile.json --output outputs/new-profile-version

uv run python tools/diff_master_lookup.py \
  --before outputs/step0-synthetic --after outputs/new-profile-version \
  --allow-draft-standards

# Explicit maintenance migration of existing 2025 identities.
uv run trial-ts standards seed-legacy \
  --assets src/trial_design_workflow/assets \
  --staging outputs/step0-legacy-staging --output outputs/step0-legacy
```

`build` and `seed-legacy` only create new directories and never access the network.
The builder selects a fixed version and takes `created_at` from the supplied
specification. Reordering table rows does not alter built bytes. A built package
can be loaded and rebuilt from its own retained sources with identical bytes.

Validation exits 0 when structurally valid under the requested draft policy, 1
for integrity/semantic errors or a disallowed draft, and 2 for command/input
failures. Findings have codes, locations, severity and blocking flags. Draft
opt-in permits maintenance inspection with blocking warnings; it does not grant
clinical eligibility or resolve missing authoritative sources. Future generation
must consume those findings and require the selected clinical profile policy.

## Legacy migration and limitations

The bundled `assets/standards/legacy-candidates-2025-03-28/` is an identity-only
draft. It preserves all 129 original parameter code/label/concept pairs and exact
legacy input bytes. All parameters are `manual_assessment`/`manual`; previous
eleven fact/response suggestions remain non-executable notes and source artifacts.
This explicitly avoids carrying the old registry-date mappings into a new engine.

The master uses `min_records=0`, `max_records=null`, no grouping keys and a manual
value contract for these unresolved cases. These are unimplemented engineering
contracts, not authoritative cardinality or external-source assertions. Every
row carries its unresolved review reason. No null flavor or TS row is authorized.

At the time of the legacy identity migration, no sources had been acquired for
the plan's proposed 2026 profile. Subsequently supplied files are now consumed by
the separate source-backed clinical draft; the legacy files remain unchanged.
The existing 2025 CT subset cannot substantiate SDTMIG applicability, requiredness
or complete response mappings. The legacy profile's missing-source selections
remain unchanged; the separate clinical recipe now pins the supplied model/IG.
No reviewer signoff is fabricated for either profile.

The SHA-256 checks detect changes and the content digest binds a declared human
signoff to profile content. They do not authenticate the reviewer or prove the
source interpretation. Historical papers and synthetic sources cannot establish
clinical rule authority. Production approval requires clinical scope, complete
standard selections, a current human signoff, and all semantic/integrity checks.

## Review gate and remaining Step 0 work

The [full parameter-contract draft](step-0-full-lookup.md) now specifies all 133
inclusion/source/value/cardinality/exception proposals and pins a dated public
errata/known-issues snapshot. Profile v3 handles the nine raw source discrepancies
using the pinned 2026-09-25 CT and retains every original finding and disposition.
On 2026-10-27 the user explicitly approved unchanged v3. The saved approval and
active-profile selection now promote it to `approved_for_mvp` for the normal
workflow; this Step 0 profile approval is no longer pending.

The [first-eight example guide](history/step-0-first-eight-draft.md) records the
earlier source-backed increment. The current full catalog supersedes its open
coverage gaps while preserving its recipe for reproducibility.

Use the [content review workspace and readable exports](step-0-content-review.md)
to review inclusion, value-source and response-codelist gaps without navigating
machine CSV references. Its content validator adds readiness checks; the existing
structural validator alone does not establish standards completeness.

Step 0 v3 content acceptance is recorded. Step 1 development is on its separate
branch; its evaluation and the remaining MVP gates are still independent.

- Maintain the pinned source versions and regulator-not-applicable scope recorded
  in the current recipe; do not replace sources in place.
- Verify transcribed TS variable metadata against the authorized guide/model,
  separately from parameter applicability.
- Review each parameter's applicability, response terminology, cardinality,
  grouping, derivation and exception policy against exact source locations.
- Inspect the semantic diff and recorded source dispositions; preserve actionable
  notes for manual, external and deferred implementation paths.
- Preserve the recorded approval against the unchanged profile/review fingerprints.
  A changed policy needs a new approval rather than copying the v3 signoff.

Full verification:

```sh
uv run --locked pytest
uv run --locked ruff check .
uv run --locked ruff format --check .
```

Synthetic tests cover malformed input, unknown references, cycles, missing CT
coverage, exact mappings, deprecated terms, signoff invalidation, path traversal,
source tampering, no-overwrite, deterministic builds, CLI compatibility and all
129 legacy identities. Real Study A/B documents are not read by this increment.

## Normal approved-profile entry point

The normal local package is `outputs/clinical-ts-v3/`. Validate it without draft opt-in:

```sh
uv run --locked trial-ts standards validate \
  --active-profile config/standards/active-profile.json
```

The explicit active selection verifies the recipe and approval pins, matching profile
identity/version/content, the signoff and the bound review content. The approval
actor is the repository user as supplied in the 2026-10-27 conversation. This is
not an identity-authentication or credential-verification system.
See [build and promotion commands](step-0-full-lookup.md#build-and-inspect).
