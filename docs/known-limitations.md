# Known limitations and open work

Current state of the TS skill in `skill/ts-domain/`. Passing tests show the scripts
behave as specified; they do not show that a TS draft is clinically correct.

| Area | Current handling | Open work |
| --- | --- | --- |
| Evaluation (S5) | One end-to-end run on Study A (NCT04074161) on 2026-12-16 with STUDYID and template defaults only: 75 rows, Tier 1 coverage 26/38, 14 flags (9 missing config values; TBLIND mixed blinding; STOPRULE NONE to confirm; INDIC/TDIGRP SNOMED and SPONSOR D-U-N-S codes) | Accuracy needs reference TS datasets made independently of the skill; none exist yet. Study B stays held out |
| Tier source | FDA sdTCG v6.3 Appendix B (clinical, printed pp. 76–78): 38 `Y`, 25 `Conditional` | FDA only; other regulators need their own profile |
| Tier 3 | Produced only when elected in `study_config.yaml`; cards exist for DOSE, DOSU, DOSFRQ, ROUTE, RANDOM, TINDTP | More cards as sponsors need them |
| ECG lead and read method | EGLEADPR and EGRDMETH have no response codelist in the TS codetable; values are flagged, not coded | A pinned response source if FDA or CDISC names one |
| Dictionary routing | Each rule cites SDTMIG v3.4 or sdTCG v6.3 pages in `reference/dictionaries.md`; placebo COMPTRT is `PLACEBO` with blank codes (user decision D1) | — |
| FDA Data Standards Catalog | Optional (user decision 2026-12-16); SDTMVER/SDTIGVER default to 2.0/3.4, which are CT submission values | Only if exact catalog terms must be confirmed |
| Quotes | The build fails unless every quote in `params.json` is in the protocol text on its cited page (whitespace and line-end hyphens normalized) | This shows the words exist, not that they support the value. Derived, default, config and flagged rows may have no quote. Text that pypdf extracts wrongly or not at all (scans) cannot be checked |
| Country list | Debian iso-codes v4.20.1 (ISO 3166-1, 249 entries); a country not in it fails validation | Refresh when ISO 3166-1 changes |
| External codes | UNII, SNOMED CT and MED-RT codes come only from the user's lists or `external_codes`, D-U-N-S from the user; exact term match; only the code's format is checked | Nothing checks that an uploaded list is current or correct |
| CT releases | Any SDTM CT release from an uploaded file; 2026-09-25 is bundled. Terms, codes and labels follow the release; what it lacks is flagged | Tested with the real 2026-09-25 workbook and synthetic files. The real NCI `.txt` layout was not available to test. Response codelists per parameter and FDA tiers stay at their pinned versions; a new TSPARMCD needs a card. Whether a regulator accepts the release is not checked |
| ClinicalTrials.gov | Fills REGID, FCNTRY, ACTSUB, SENDTC, SSTDTC and ONGOSIND; differences from the protocol are notes | The registry start date is not the earliest informed-consent date, so SSTDTC is always flagged. Site countries are those registered, not necessarily those planned. The record may be out of date |
| Network off | The registry step ends with a message; the user can save the record in a browser and give the file, otherwise the rows are flagged | — |
| PIPIND, PDPSTIND | Flagged unless an existing config gives them: SDTMIG v3.4 and sdTCG v6.3 state no rule | A cited rule, or a question in the intake |
| Hosts | Run in Claude Code on macOS | Codex CLI and the ChatGPT desktop app are untested |
| DM derivation | `dm_path` (SSTDTC and ACTSUB from an SDTM DM dataset) is not implemented | Implement when needed |
| XPT | Project-written SAS V5 writer, checked by reading back with pandas | No Pinnacle 21 or SAS validation |
| Null flavors | Only AGEMAX `PINF` and healthy-volunteer INDIC `NA`, from SDTMIG Assumptions 10 and 17 | Other null flavors need a cited rule first |
| Portability | The folder is self-contained and can be copied to an agent's skills folder; it names no host. Needs uv or Python 3.11+ with `scripts/requirements.txt`, and the network on first run for the packages | No offline package bundle; tested on macOS only. The ChatGPT desktop app is untested |

## Earlier pipeline

The staged Step 0–4 pipeline (Master Lookup, Study Facts, selection, generation and
a six-sheet review workbook) was removed from `main` on 2026-12-16. It is preserved
unchanged at the Git tag `pipeline-v0.9`, together with its documentation, decisions
and tests.
