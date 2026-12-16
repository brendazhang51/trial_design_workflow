# Current baseline and open notes

On 2026-10-27 the user explicitly approved unchanged clinical profile v3 for the
normal SDTMIG v3.4 TS programmer-review MVP workflow, superseding the provisional
2026-10-26 acceptance. `config/standards/clinical-review-2026-09-25-v3-approval.json`
binds that decision to profile and review-content hashes. The active package is
`outputs/clinical-ts-v3/`, status `approved_for_mvp`; the Step 0 profile approval
gate is complete. The approving actor is recorded as `repository_user`, without
asserting independent credentials. Items below are implementation work and
per-study exceptions, not a pending reconfirmation of unchanged v3.

| Area | Current handling | Material or work needed |
| --- | --- | --- |
| Applicability policies | All 133 parameters have approved project policies; CT membership does not require study inclusion | Step 2 now evaluates all approved policies with a complete audit; changed policy content still requires a new bound approval |
| Unknown condition inputs | Missing, proposed, conflicting and invalid inputs must remain unknown | The production selector now enforces the pinned closed domains and three-valued logic; human-reviewed condition inputs remain necessary |
| Actual-study facts | Actual enrollment, actual retention/processing and actual dates cannot be supplied from protocol intent | Obtain documented study data/sponsor evidence; retain source requests and review notes until supplied |
| External terminology | TRT/CURTRT and other external contracts retain manual/external handling | Select an authorized dictionary/version and document exact code/value evidence; no automatic external lookup or fabricated identifier |
| TBPRD | Retained in the CT universe and scope audit; no codetable codelist is inferred | A tobacco-profile scope expansion would need an explicit response source and coding policy |
| Decimal/ratio/duration transforms | Step 3 implements named, conservative normalizers and exact finite ratios | Repeating decimals require an explicit rounding policy; non-ISO source representations and source-precision mismatches remain exceptions |
| Long text and TS structure | Generation represents all eleven base variables from the bound metadata; Step 4 exports them with the QC and evidence audit | Approved v3 still blocks long text by its explicit policy; enabling continuation requires a new content-bound profile decision. Review-table display continuation is separate from TSVAL continuation |
| Standards interpretation | Six authoritative source roles and the public errata snapshot are pinned locally | Approval covers the current pinned v3 content and exception policy; retain exact provenance and local source restrictions, and review future changes separately |
| Real-study example | Supplementary comparison only; it neither approves rules nor supplies a gold set | Review identified differences individually; preserve original workbook and historical CT versions |
| Study Facts development | Step 1 supports saved-response proposals, independent evidence checks, regex fallback, offline replay and a reference-based evaluation harness | Step 0 profile approval is complete; obtain a frozen human-reviewed Study A reference set and review broader extraction coverage before claiming accuracy |
| Registry facts in the new path | The compatibility registry CLI is retained; the new protocol-only path marks registry/external facts unsupported | Optional registry acquisition/reconciliation is not enabled in Study Facts v2; registry dates must remain distinct from SDTM actual dates |
| Workflow delivery | Steps 0–4 engineering paths are implemented; QC rechecks saved results and exports the six-sheet review bundle offline | Real-study reference-based extraction/applicability/value evaluation remains pending. No workbook approval import is implemented |
| QC policy | A versioned project triage policy is saved and hash-bound to the selected runtime profile in each QC report | This is project review policy, not a regulator ruleset or independent clinical review. A custom severity override is explicitly recorded and never approves data |
| Workbook presentation | Exact JSON remains authoritative; long review cells use keyed continuation rows and illegal XML characters use visible display escapes | TS cells that Excel cannot represent faithfully stop export with a sanitized input error. Annotated workbooks must be kept separately from the immutable run bundle; they are never imported |

## One-click skill (from 2026-12-16)

The MVP product is now the skill in `skill/ts-domain/`; the table above describes
the frozen Step 0–4 package. Skill-specific status:

| Area | Current handling | Material or work needed |
| --- | --- | --- |
| Tier source | FDA sdTCG v6.3 Appendix B (clinical, printed pp. 76–78) read from the local PDF; 38 `Y` / 25 `Conditional`, matching the plan | FDA-only; other regulators would need their own profile |
| Tier 3 | Produced only when the sponsor elects it; cards exist for DOSE, DOSU, DOSFRQ, ROUTE, RANDOM, TINDTP | More Tier 3 cards as sponsors need them |
| ECG lead and read method | EGLEADPR and EGRDMETH have no codetable response codelist; values are flagged, not coded | A pinned response source if FDA or CDISC names one |
| Dictionary routing (plan §6) | Resolved with SDTMIG v3.4 / sdTCG v6.3 page citations in `skill/ts-domain/reference/dictionaries.md`; placebo COMPTRT is `PLACEBO` with blank codes (user decision D1) | — |
| Country list | Debian iso-codes v4.20.1 (ISO 3166-1, 249 entries); a country not in it fails validation | Refresh when ISO 3166-1 changes |
| TS build (S3) | `build_ts.py` codes, splits, orders and checks rows; output is byte-stable; see `skill/ts-domain/reference/build.md` | DM-based SSTDTC/ACTSUB derivation (`dm_path`) is not implemented |
| End-to-end run (S4) | Study A (NCT04074161, public ClinicalTrials.gov protocol) on 2026-12-16 with only STUDYID in config: 75 rows, Tier 1 coverage 26/38, 14 flags (9 missing config values; TBLIND mixed blinding; STOPRULE NONE to confirm; INDIC/TDIGRP SNOMED and SPONSOR D-U-N-S codes). Output stays under ignored `outputs/` | Accuracy against a hand-made reference TS is S5 |
| XPT | Project-written SAS V5 writer, checked by reading back with pandas | No Pinnacle 21 or SAS validation |
| Null flavours | Only AGEMAX `PINF` and healthy-volunteer INDIC `NA`, from SDTMIG Assumptions 10 and 17 | Other null flavours need a cited rule first |
| FDA Data Standards Catalog | Optional (user decision 2026-12-16); SDTMVER/SDTIGVER use the user's 2.0/3.4, which are CT submission values | Only if exact catalog terms must be confirmed |

For a new unresolved case, retain the affected parameter/fact, exact source
locator, what cannot be determined, required material and next action in structured
exceptions or review notes. Missing information does not authorize exclusion,
approval, a null flavor or a guessed value. Readable export edits are annotations;
revise the versioned catalog/recipe to change executable contracts.

The nine original source differences have dispositions in the v3
`source_resolutions.csv`/`.json`; they are not nine open acquisition blockers.
`source_discrepancies.json` remains the unchanged raw comparison. Build and source
checks alone did not grant approval; the explicit 2026-10-27 user decision now closes the profile approval gate.

Current generated runs remain under `outputs/` locally. Superseded Step 0
experiments, v2.2, evidence extracts, supplementary study comparison and source
receipts are archived under `outputs/archive/step0-development-2026-10-26/`;
pre-redesign work is under `outputs/archive/pre-redesign/`. Byte-identical rebuild
copies may be removed after comparison. Original standards and study files remain
outside the cleanup and outside Git.
