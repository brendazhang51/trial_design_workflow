# Local standards

Licensed or third-party source files used to build and check the skill's pinned
reference data. Everything below this folder except this README is ignored by Git;
do not copy licensed material into tracked files. The skill itself runs from the
committed files in `skill/ts-domain/reference/`; these sources are needed only to
rebuild or re-check them.

| Path | Source | Used for |
| --- | --- | --- |
| `sdTCG-v6.3-October-2026-FINAL.pdf` | FDA Study Data Technical Conformance Guide v6.3 | Tier 1/2 profile (Appendix B) and dictionary routing citations |
| `terminology/SDTM_CT_2026-09-25.xlsx` | NCI EVS SDTM Terminology, release 2026-09-25 | CT subset with synonyms |
| `ts-codetable/TS_Codetable_Mapping_2026-09-25.xlsx` | CDISC TS codetable mapping | Response codelist per TSPARMCD |
| `iso-codes-v4.20.1/iso_3166-1.json` | Debian iso-codes v4.20.1 (tracks ISO 3166-1), fetched 2026-12-16 | Country list |
| `sdtmig-3.4/SDTMIG v3.4-FINAL_2022-07-21 (1).pdf` | CDISC SDTMIG v3.4 Final, 2022-07-21 reissue | TS specification, assumptions and examples cited in `dictionaries.md` |
| `sdtm-2.0/SDTM_v2.0.pdf` | CDISC SDTM v2.0 | Reference only |
| `conformance/SDTM_and_SDTMIG_Conformance_Rules_v2.0.xlsx` | CDISC conformance rules v2.0 | Reference only |

SHA-256 hashes of the files the build reads are recorded in
`skill/ts-domain/reference/sources.json` and `fda-sdtcg-v6.3-clinical.json`.
`country_code_web.xls` (UN Statistics Division, 2008) was supplied first and
replaced because it lacked several current codes; it is no longer used.

Rebuild and check commands are in `skill/ts-domain/reference/README.md`. Never
invent unknown publication or download dates, and do not put protocols or
credentials here.
