# Dictionary routing: where TSVALCD, TSVCDREF and TSVCDVER come from

`scripts/ts_codes.py` implements this table. The model chooses a TSVAL; the script
attaches codes from pinned files only. A value that cannot be coded is a
validator failure, never a guess.

Sources and page citations:

- **IG**: CDISC SDTMIG v3.4 Final, PDF reissue 2022-07-21, SHA-256 `64787cfa…a2298`
  (`sdtmig-3.4/SDTMIG v3.4-FINAL_2022-07-21 (1).pdf`). Pages are printed page numbers.
- **TCG**: FDA Study Data Technical Conformance Guide v6.3, October 2026,
  SHA-256 `3455b7dc…bf689`. Pages are printed page numbers ("Page n of 97").
- **CT**: NCI EVS SDTM Terminology 2026-09-25 workbook, SHA-256 `e618da4b…ef33`,
  pinned as `ct/sdtm-ct-2026-09-25.csv`.
- **Codetable**: CDISC TS Codetable Mapping 2026-09-25 (response codelist per TSPARMCD).

General rules from the IG:

- TSVCDREF is controlled by DICTNAM (C66788) (IG p.418, TS specification). Every
  TSVCDREF value below is a DICTNAM submission value in the pinned CT, except
  `ISO 8601`. DICTNAM is extensible, and the IG's own TSVCDREF note lists
  "CDISC CT, SNOMED, ISO 8601" (IG p.418).
- TSVALCD is populated only when controlled terminology exists for TSVAL
  (IG p.418, Assumption 9); for PLANSUB or TITLE it is null.
- Response codelists for each TSPARMCD are in the TS codetable (IG p.418,
  Assumption 8). Recipients may add their own terminology, such as the FDA Data
  Standards Catalog. That catalog is optional for the skill (user decision
  2026-12-16) and is not available locally.
- For CDISC CT rows, TSVCDVER is the CT release date (IG pp.420–421, Example 1).

| Parameters | TSVAL | TSVALCD | TSVCDREF | TSVCDVER | Source |
|---|---|---|---|---|---|
| Y/N cards: ADAPT, ADDON, EXTTIND, HLTSUBJI, ONGOSIND, PDSTIND, PDPSTIND, PIPIND, RDIND, RANDOM, EG Y/N parameters | `Y` / `N` | NY (C66742) code from CT | `CDISC CT` | `2026-09-25` | IG p.420 rows 1, 6; p.421 rows 36, 46 |
| Codelist cards: TBLIND, TCNTRL, TPHASE, TTYPE, STYPE, SEXPOP, INTMODEL, INTTYPE, TINDTP, CTAUG, FDATCHSP | CT submission value | its code in the card's own codelist | `CDISC CT` | `2026-09-25` | IG pp.420–421; codetable |
| DOSFRQ, DOSU, ROUTE (Tier 3) | CT submission value | code from FREQ C71113 / UNIT C71620 / ROUTE C66729 | `CDISC CT` | `2026-09-25` | Codetable "Additional Response Codelists" |
| SDTMVER, SDTIGVER | `2.0`, `3.4` (user decision 2026-12-16) | code from C160923 / C160924 | `CDISC CT` | `2026-09-25` | Codetable; IG p.418 Assumption 9; TCG p.15 (§4.1.1.3) and p.78 |
| THERAREA | text | blank | blank | blank | No codetable codelist; IG p.418 Assumption 9 |
| AGEMIN, AGEMAX, LENGTH, durations; no maximum age → TSVALNF `PINF` | ISO 8601 duration | blank | `ISO 8601` | blank | IG p.420 rows 2–4; IG p.418 Assumption 10 (PINF) |
| SSTDTC, SENDTC, DCUTDTC | ISO 8601 date | blank | `ISO 8601` | blank | IG p.421 rows 37, 43–44 |
| FCNTRY | alpha-3 (`USA`) | blank | `ISO 3166` | blank | IG p.421 rows 33–35; DICTNAM C209537 |
| REGID | registry ID | **the ID repeated** | registry name (`ClinicalTrials.gov`, `EudraCT`, …) | blank | IG p.420 rows 26–27; IG p.419 Assumption 18 |
| SPONSOR | sponsor name | DUNS number (config) | `D-U-N-S NUMBER` | blank | IG p.420 row 22 |
| TRT, COMPTRT, CURTRT | substance name | UNII (user's list or config) | `UNII` | blank | IG p.420 rows 18, 23; TCG p.48 (§6.1.5) |
| INDIC, TDIGRP | condition term | SNOMED CT concept ID (user's list or config) | `SNOMED` | SNOMED release used | IG p.420 rows 11–12, p.421 Example 2; TCG p.50 (§6.1.8) |
| PCLAS | class name | MED-RT code (user's list or config) | `MED-RT` | blank | IG p.421 row 32; TCG p.49 (§6.1.7) |
| EGLEADPR, EGRDMETH | text | blank, flagged | blank | blank | No codetable codelist |
| PLANSUB, ACTSUB, NARMS, NCOHORT, RANDQT, DOSE | number | blank | blank | blank | IG p.420 rows 5, 24; p.421 rows 40, 45 |
| TITLE, OBJPRIM, OBJSEC, OUTMS*, STOPRULE, STRATFCT, DCUTDESC | text (split > 200) | blank | blank | blank | IG p.420–421; IG p.418 Assumption 4 |

## How each ⚠ in the skill plan §6 was resolved

| Plan ⚠ | Resolution | Evidence |
|---|---|---|
| THERAREA: does the pinned CT have a response codelist? | **No.** TSVAL is text; TSVALCD and TSVCDREF stay blank. | Codetable 2026-09-25 lists no response codelist for THERAREA; IG p.418 Assumption 9. The FDA Data Standards Catalog could name a terminology (IG Assumption 8), but it is not available locally. |
| FCNTRY: alpha-3 repeated in TSVALCD, or blank? | **Blank.** TSVAL is the alpha-3 code. | IG p.421, Example 1 rows 33–35. |
| FCNTRY TSVCDREF | **`ISO 3166`**, not the IG example's `ISO 3166-1 Alpha-3`. | TSVCDREF is DICTNAM-controlled (IG p.418); CT 2026-09-25 DICTNAM has `ISO 3166` (C209537) and no alpha-3 variant. The IG example predates that term. |
| REGID: ID repeated in TSVALCD, or blank? | **Repeated.** | IG p.420, Example 1 rows 26–27 (`NCT123456789` / `ClinicalTrials.gov`; `XXYYZZ456` / `EudraCT`). |
| Placebo in COMPTRT (plan: `PLACEBO`, blank code) | **`PLACEBO`, blank TSVALCD and TSVCDREF (user decision D1, 2026-12-16).** Neither the IG nor the TCG states this; the user accepted the plan's convention for this edge case. | CT defines COMPTRT as "a therapeutically active agent…" (C68612). TCG p.48 (§6.1.5) asks for UNIIs of "active comparators (TSPARMCD= COMPTRT)". IG Example 1 has TCNTRL = PLACEBO and no COMPTRT row (pp.420–421). Using TCNTRL's PLACEBO code on COMPTRT would take a code from another codelist. |

Other differences from the plan's §6 table:

- **SDTMVER/SDTIGVER**: the plan said TSVALCD blank. The codetable links them to
  C160923/C160924, so under IG Assumption 9 their codes are populated. FDA asks
  for the exact FDA Data Standards Catalog term (TCG p.15 and p.78); the catalog
  is not local. The user chose `2.0` and `3.4`, which are the CT submission values.
- **ISO 3166 source**: CT 2026-09-25 has no country codelist. Country codes and
  names come from Debian iso-codes v4.20.1 (2026-01-01) `data/iso_3166-1.json`,
  which tracks ISO 3166-1 (249 entries, fetched 2026-12-16; URL and SHA-256 in
  `sources.json`). A value matches an alpha-3 code exactly, or one of the file's
  name, common name or official name ignoring case and spacing. A country not
  in the file is a validator failure, not a guess. The user-supplied UN list
  (2008) was replaced because it lacked TWN, SSD, CUW, SXM and BES.
- **SPREFID**: TCG p.51 says SPREFID is not in TSPARMCD CT; CT 2026-09-25 has it
  (C135009). The tier profile uses the CT label.
- **External codes** (UNII, SNOMED, MED-RT, DUNS): they come from files or answers the
  user gives, never an online lookup (user decision 2026-12-21). The script checks only
  their shape. The shapes follow the IG examples (`6CW7F3G59X`, `352818000`,
  `N0000175753`, `123456789`). A missing code leaves TSVALCD blank and flags the row.
