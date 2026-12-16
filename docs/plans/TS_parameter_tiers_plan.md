# Plan: Regulatory tiers for TS parameter selection (Must / Design-driven / Optional)

> **Status (2026-12-16):** only M1 (the regulatory profile) was built, as
> `skill/ts-domain/reference/fda-sdtcg-v6.3-clinical.json`, for the one-click skill.
> M2–M6 targeted the earlier pipeline, which is preserved at Git tag `pipeline-v0.9`
> and no longer on `main`.

Target repo: `brendazhang51/trial_design_workflow` (branch base: `main` @ `5aaeb37`)
Author of decisions: repository user (Brenda). Plan drafted 2026-12-16.
Implementer: Claude Code. Read `AGENTS.md` and this plan in full before changing code.

---

## 1. Why this change

Programmers' main pain with TS is not typing values; it is knowing **which TSPARMCD
rows a study needs**, because the TSPARMCD codelist is extensible and the CT
universe has ~133 candidates. The current lookup answers that with project-made
`always` / `conditional` / `out_of_scope` policies. Comparing those policies with
FDA guidance and a real sponsor TS example showed three problems:

1. **Parameters FDA wants are switched off.** `PDPSTIND` and `PIPIND` are
   `regulator_workflow` (out of scope), but FDA marks both "Y", and the example
   study includes both. `COMPTRT` only fires for an *active* comparator, but FDA
   marks it "Y".
2. **Parameters FDA does not list are forced on.** 18 `always` policies (contact
   details, KEYWORD, PROTRSK, RANDOM, ...) are not in FDA's clinical list. Each
   becomes an exception in every study, which costs programmer time.
3. **No stated source for "must".** The paper needs a citable answer to
   "which parameters are required, and who says so".

The fix: add a **regulatory tier layer** taken from an authoritative, versioned
source, keep applicability conditions as they are, and add a **sponsor profile**
for optional (Tier 3) parameters.

## 2. Tier definitions and source

| Tier | Meaning | Source |
|---|---|---|
| **1 · Must** | Always produce a row for this parameter. If the value is unknown or not applicable, the row is an exception (proposed `TSVALNF` under a versioned rule); it is never silently dropped. | FDA sdTCG Appendix B, flag **"Y"** |
| **2 · Design-driven** | Produce the row when its condition holds for the study. | FDA sdTCG Appendix B, flag **"Conditional"** (+ condition text) |
| **3 · Optional** | Produce only if the sponsor profile elects it. | Every other TSPARMCD in the pinned CT universe |

**Authoritative source:** FDA *Study Data Technical Conformance Guide*, version 6.3,
October 2026, **Appendix B – Trial Summary (TS) parameters for clinical studies**
(63 rows). Appendix B marks "Y" for parameters FDA wants submitted and
"Conditional" for parameters to include when applicable. Nonclinical parameters
(Appendix C, e.g. ROUTE) are out of scope.

URL used: `https://www.hhs.gov/guidance/sites/default/files/hhs-guidance-documents/FDA/sdTCG-v6.3-October-2026-FINAL.pdf`

> **Verification required (blocking).** The list below was read from the PDF with a
> web-reading tool, not copied from a local file. Before any code depends on it,
> download the PDF into `data/standards/local/` (not committed), record its SHA-256,
> and check every row, flag and condition against Appendix B, recording the PDF
> page number for each row. Any difference is a blocking finding to report to the
> user, not something to resolve by guessing.

### 2.1 Tier 1 · Must (FDA "Y", 38 parameters)

| TSPARMCD | Note from Appendix B |
|---|---|
| ACTSUB | |
| ADAPT | |
| ADDON | |
| AGEMAX | |
| AGEMIN | |
| COMPTRT | |
| DCUTDESC | grouped with DCUTDTC via TSGRPID |
| DCUTDTC | grouped with DCUTDESC via TSGRPID |
| EXTTIND | |
| FCNTRY | multiple rows |
| HLTSUBJI | |
| LENGTH | |
| NARMS | |
| NCOHORT | |
| OBJPRIM | multiple rows |
| OBJSEC | multiple rows |
| ONGOSIND | |
| OUTMSPRI | multiple rows |
| PDPSTIND | |
| PDSTIND | |
| PIPIND | |
| PLANSUB | |
| RDIND | |
| REGID | multiple rows |
| SDTIGVER | exact term from FDA Data Standards Catalog; one row per version used |
| SDTMVER | exact term from FDA Data Standards Catalog; one row per version used |
| SENDTC | |
| SEXPOP | |
| SPONSOR | |
| SSTDTC | earliest informed-consent date of any enrolled subject |
| STOPRULE | `NONE` if no stopping rule |
| STYPE | |
| TBLIND | |
| TCNTRL | |
| THERAREA | |
| TITLE | multiple rows |
| TPHASE | |
| TTYPE | multiple rows |

### 2.2 Tier 2 · Design-driven (FDA "Conditional", 25 parameters)

| TSPARMCD | Condition (Appendix B) | Existing repo condition to reuse / change |
|---|---|---|
| CRMDUR | if applicable | `confirmed_response` (keep) |
| CTAUG | if a CDISC TAUG is used; multiple rows | `taug_used` (keep) |
| CURTRT | where ADDON = Y; multiple rows | `background` (keep; see §5 check) |
| EGBLIND | QTc evaluation | `ecg` (keep) |
| EGCTMON | QTc evaluation | `ecg` |
| EGLEADPR | QTc evaluation | `ecg` |
| EGLEADSM | QTc evaluation | `ecg` |
| EGRDMETH | QTc evaluation | `ecg` |
| EGREPLBL | QTc evaluation | `ecg` |
| EGREPLTR | QTc evaluation | `ecg` |
| EGTWVALG | QTc evaluation | `twave` (keep) |
| FDATCHSP | if applicable; multiple rows | **change** from `regulator_workflow` to new `fda_tech_spec_used` (sponsor source) |
| INDIC | TSVALNF = NA for healthy-volunteer studies | `indication` (keep) |
| INTMODEL | STYPE = INTERVENTIONAL | `interventional` (keep) |
| INTTYPE | STYPE = INTERVENTIONAL | `interventional` (keep) |
| OUTMSEXP | if applicable; multiple rows | `exploratory_objective` (keep) |
| OUTMSSEC | conditional; multiple rows | `secondary_objective` (keep) |
| PCLAS | STYPE = INTERVENTIONAL and applicable for INTTYPE | `pharmacologic` (keep) |
| RANDQT | randomized studies | `randomized` (keep) |
| RLPSCRIT | if applicable | `relapse_criteria` (keep) |
| SDMDUR | if applicable | `stable_disease` (keep) |
| SPREFID | if applicable (STUDYID differs from the eCTD study id) | **change** from `always` to new `sponsor_ref_id_differs` |
| STRATFCT | if applicable; multiple rows | `randomized` (keep; stratification still needs protocol evidence) |
| TDIGRP | where HLTSUBJI = N | `diagnosis_group` (keep) |
| TRT | STYPE = INTERVENTIONAL | `investigational` (keep) |

### 2.3 Tier 3 · Optional

All remaining TSPARMCD in the pinned CT universe (133 − 63 = ~70; compute exactly).
They are produced only when the active **sponsor profile** elects them. The
example study elects: `DOSE`, `DOSU`, `DOSFRQ`, `RANDOM`, `TINDTP`.

Current `always` policies that move to Tier 3 (not in Appendix B):
`BRIND, CMSPSTAT, CONEMAIL, CONMAIL, CONNAME, CONPHONE, CONROLE, CSRARDTC,
DMCIND, EPDISIND, EXPASTAT, KEYWORD, PASSIND, PLNTRDUR, PROTRSK, RANDOM,
SSTDYIND, TRGFUDUR`.

## 3. Scope decision to record (user decision, 2026-12-16)

`AGENTS.md` currently says the MVP has no regulator-specific profile and that FDA
source acquisition is not an MVP prerequisite. The user now expands scope:

- Add an **FDA clinical regulatory profile** (sdTCG v6.3 Appendix B) as the source
  of Tier 1/Tier 2. Other regulators (PMDA, etc.) are future profiles with the
  same schema; not implemented now.
- Add a **sponsor profile** for Tier 3 elections.
- Still TS only; still a programmer-review draft, not a compliance claim.

Update `AGENTS.md` ("Product scope" and "Current MVP scope") and
`docs/known-limitations.md` to record this decision with the date. Do not
remove the record of the earlier decision; supersede it.

## 4. Implementation steps

Work on a new branch `tiers-regulatory-profile`. One PR per milestone. Keep all
existing frozen assets (v2 policies, v3 recipe/approval, 2025 CT assets) unchanged.

### M1 · Regulatory profile as data (no behaviour change yet)

1. Add `config/standards/regulatory/fda-sdtcg-v6.3-clinical.json`:
   ```json
   {
     "schema_version": "1",
     "profile_id": "fda-sdtcg-v6.3-clinical",
     "source": {
       "title": "FDA Study Data Technical Conformance Guide v6.3",
       "date": "2026-10",
       "locator": "Appendix B",
       "url": "...",
       "sha256": "<of the local PDF>"
     },
     "parameters": [
       {"tsparmcd": "ACTSUB", "flag": "Y", "condition_text": null,
        "multiple_rows": false, "page": <int>, "notes": null}
     ]
   }
   ```
   `flag` ∈ {`Y`, `Conditional`}. Every row needs a verified `page`.
2. Pydantic model `RegulatoryProfile` in `standards/` with validators:
   unique codes; every code is in the pinned CT TSPARMCD universe
   (C66738/C67152 for the selected release) — a code missing from CT is a
   **blocking finding**, not a silent skip; `sha256` matches the local PDF when
   present, else a finding "source not available locally".
3. CLI: `trial-ts standards regulatory validate <file>` printing counts by flag
   and any findings.
4. Tests (synthetic): duplicate code, code not in CT, missing page, bad flag.

**Acceptance:** file validates; counts are 38 Y / 25 Conditional, or the
verification in §2 has reported the exact differences to the user.

### M2 · Policies v3 and tier field

1. Create `config/standards/ts-parameter-policies-v3.json` (copy of v2; v2 stays
   frozen). Add a per-parameter `tier` field: `1`, `2` or `3`, derived from the
   regulatory profile, plus `tier_source` (profile id + page) for Tier 1/2.
2. Policy changes (each with an `explanation` naming the Appendix B row):
   - `PDPSTIND`, `PIPIND`: `regulator_workflow` → `always` (Tier 1).
   - `COMPTRT`: `active_comparator` → `always` (Tier 1). **Open decision D1**
     below decides how a placebo-only study is valued.
   - `ADAPT`, `ADDON`, `NARMS`, `TCNTRL`, `TTYPE`: `interventional` → `always`
     (Tier 1). For a reviewed observational study, the row becomes an exception
     with a proposed `TSVALNF` from a versioned rule (§4 M3), never a guessed value.
   - `FDATCHSP`: `regulator_workflow` → conditional `fda_tech_spec_used`
     (source: sponsor).
   - `SPREFID`: `always` → conditional `sponsor_ref_id_differs` (source: sponsor).
   - The 18 Tier 3 parameters listed in §2.3: new mode `sponsor_optional`.
3. Extend the policy model: `mode: Literal["always", "conditional",
   "out_of_scope", "sponsor_optional"]`. A `sponsor_optional` parameter is
   included only if the active sponsor profile lists it; otherwise decision
   `exclude` with rationale "Tier 3, not elected by sponsor profile <id>".
4. Consistency validator: every Tier 1 code has mode `always`; every Tier 2 code
   has mode `conditional`; Tier 3 codes are `sponsor_optional` or
   `out_of_scope`. Violations are blocking.
5. New recipe `config/standards/clinical-review-2026-09-25-v4.json` pinning
   policies v3 and the regulatory profile by hash. Build the v4 draft package.
   **Do not write an approval file.** Per `AGENTS.md`, changed content needs a
   fresh, explicit, content-bound user approval; stop and ask for it. Keep v3 as
   the active profile until then.
6. Update `tests/test_standards_catalog.py` and `test_selection.py` for the new
   mode and tier invariants; add a semantic diff v3→v4 via
   `tools/diff_master_lookup.py` and save it for the user's review.

**Acceptance:** v4 draft builds; semantic diff lists exactly the intended changes;
tests pass; active profile still v3 until approval.

### M3 · Sponsor profile and null-flavour rule

1. Add `config/sponsor-profiles/<sponsor_id>.json`:
   `{profile_id, elected_tier3: ["DOSE","DOSU","DOSFRQ","RANDOM","TINDTP"], notes}`.
   A synthetic profile goes in `tests/fixtures/`; real sponsor profiles live
   under `data/` (git-ignored) unless the user says otherwise.
2. `trial-ts select ... --sponsor-profile <file>` (optional; default: no Tier 3
   elections). Record the sponsor profile hash in the run manifest.
3. Versioned rule `tier1-not-applicable-v1`: when a Tier 1 parameter's design
   condition is reviewed as not applicable (e.g. ADAPT for an observational
   study, INDIC for healthy volunteers per Appendix B), propose `TSVALNF = "NA"`
   with state `needs_review`. Unknown ≠ not applicable: unknown stays an
   exception with no proposed null flavour.

**Acceptance:** selection on the synthetic fixture shows Tier 3 excluded by
default and included when elected; Tier 1 never disappears from the audit.

### M4 · Tier-aware audit and QC checks

1. Add `tier` and `tier_source` to `ParameterDecision` and the selection audit;
   sort exceptions Tier 1 → Tier 2 → Tier 3.
2. Structured QC checks (machine-readable findings with severity), each with a
   synthetic test. The first four reproduce real errors found in a sponsor
   example:
   - **QC-CODELIST:** `TSVALCD` must be a code from the parameter's own response
     codelist (catches a Trial Indication Type code placed on THERAREA).
   - **QC-ARMS:** `NARMS` equals the count of planned arms from Study Facts (or TA
     when supplied); mismatch = error.
   - **QC-ACT-VS-PLAN:** `ACTSUB` much larger than `PLANSUB` = warning for review
     (threshold in config, not hard-coded).
   - **QC-WHITESPACE:** leading/trailing/whitespace-only values in any TS variable,
     including `TSPARMCD`, `TSPARM`, `TSVCDREF` = error.
   - **QC-TIER1-COMPLETE:** every Tier 1 parameter has a row or an open exception.
   - **QC-DEPENDENCY:** `ADDON=Y` → CURTRT reviewed; `RANDOM=Y` or randomized →
     RANDQT and STRATFCT reviewed; `HLTSUBJI=N` → TDIGRP; `STYPE=INTERVENTIONAL`
     → INTMODEL, INTTYPE, TRT.
   - **QC-CODED-WITHOUT-CODE:** a CT-valued parameter (e.g. TINDTP) with TSVAL but
     no `TSVALCD`/`TSVCDREF`.
3. These checks feed the Step 4 Exceptions sheet later; they do not need the
   workbook to exist.

### M5 · Reference comparison against an existing TS (evaluation harness)

1. `trial-ts evaluate-ts --reference <ts.xlsx|ts.xpt> --run <run_dir>`: compares
   the pipeline's selected parameters and values against a reference TS and
   reports: parameters per tier present/missing/extra; value matches; QC findings
   on the reference itself.
2. Real reference files stay local (`data/`, git-ignored). Tests use a synthetic
   reference that reproduces the four QC errors above.
3. Output feeds the paper's metrics: Tier 1 completeness, selection precision /
   recall, auto-accept rate, erroneous auto-accept rate.

### M6 · Docs

README "Where the project stands", `docs/steps-2-3.md` (tiers, sponsor profile,
new CLI flags), `docs/known-limitations.md` (FDA-only profile; Tier 3 from sponsor
choice; verification status of Appendix B), `config/standards/README.md` (v4).

## 5. Open decisions for the user (stop and ask; do not guess)

- **D1 · COMPTRT in placebo-only studies.** Value "PLACEBO", or a `TSVALNF`, or
  sponsor convention? Find what SDTMIG v3.4 / the FDA guide say and show the user
  before implementing the value rule. Selection (Tier 1, always present) does
  not depend on this.
- **D2 · Approval of v4.** User must approve the v4 profile content explicitly.
- **D3 · Sponsor profile storage.** Commit sponsor profiles, or keep under `data/`?
- **D4 · SDTIGVER/SDTMVER value source.** FDA wants the exact term from the FDA
  Data Standards Catalog; pin which catalog version is used.

## 6. Out of scope

Other regulators' profiles; TA/TE/TV/TI generation; automatic UNII / SNOMED /
MED-RT lookup; Pinnacle 21 runs; any claim of submission compliance.

## 7. Prompt to start Claude Code

```
Read AGENTS.md, then docs/plans/TS_parameter_tiers_plan.md in full.
The user authorizes the scope change in §3 and milestones M1–M6, in order,
on branch tiers-regulatory-profile, one PR per milestone.
Start with M1. Before writing the regulatory profile, I will put the sdTCG v6.3
PDF at data/standards/local/sdTCG-v6.3-October-2026-FINAL.pdf; verify every
Appendix B row and record page numbers. Report any difference from §2 and stop.
Do not create the v4 approval file; ask me (D2). Stop and ask on D1, D3, D4.
Keep all frozen assets unchanged. Run the full test suite before each PR.
```
