# TS skill reference data

| File | What it holds | Built from |
| --- | --- | --- |
| `fda-sdtcg-v6.3-clinical.json` | The 63 rows of FDA sdTCG v6.3 Appendix B (clinical): 38 `Y` (Tier 1) and 25 `Conditional` (Tier 2), with the FDA notes verbatim, printed page (76–78) and PDF page index (88–90) | Local sdTCG v6.3 PDF (SHA-256 pinned) and NCI EVS SDTM CT 2026-09-25 for TSPARM labels |
| `ct/sdtm-ct-2026-09-25.csv` | 1,673 CT terms in 20 codelists: TSPARMCD, TSPARM, DICTNAM and every card's response codelist, with synonyms | NCI EVS SDTM Terminology 2026-09-25 workbook, by `scripts/build_ct_subset.py` |
| `iso3166-alpha3.csv` | 249 ISO 3166-1 alpha-3 codes with name, common name and official name | Debian iso-codes v4.20.1 `data/iso_3166-1.json`, by `scripts/build_ct_subset.py` |
| `sources.json` | Release, source file names and SHA-256 of both inputs and outputs | `scripts/build_ct_subset.py` |
| `dictionaries.md` | Where TSVALCD, TSVCDREF and TSVCDVER come from, with SDTMIG v3.4 and sdTCG v6.3 page citations | Written from those sources |
| `sections.md` | Which protocol section to read for each card `section` | Written for S4 |
| `build.md` | params.json and study_config.yaml contract, output layout and QC for `scripts/build_ts.py` | Written for S3 |
| `parameters.yaml` | One card per TSPARMCD the skill handles: all Tier 1 and Tier 2, plus common Tier 3 (DOSE, DOSU, DOSFRQ, ROUTE, RANDOM, TINDTP) | Bootstrapped from the earlier pipeline's policies (tag `pipeline-v0.9`), then rewritten by hand as decision rules; checked by `scripts/check_reference.py` |

Every parameter not in Appendix B is Tier 3 and is produced only when the sponsor
elects it. A card's `codelist` is the response codelist named in the CDISC TS
codetable mapping 2026-09-25 (including its "Additional Response Codelists"
column). Cards never hold TSVALCD codes; the build script attaches them from the
pinned CT file.

Decisions recorded in the cards:

- `EGLEADPR` and `EGRDMETH` have no response codelist in the codetable, so they
  are `external` with dictionary `unselected`; a value for them is flagged, not coded.
- `THERAREA` has no response codelist in the codetable; it stays `text` with
  blank TSVALCD (see `dictionaries.md`).
- `COMPTRT` for a placebo comparator is `PLACEBO` with blank codes (user decision
  D1, 2026-12-16).
- `SDTMVER` defaults to `2.0` and `SDTIGVER` to `3.4` (user decision 2026-12-16).
  Both are submission values in their CT codelists (C160923, C160924).

## Check

The commands below are for maintainers. Run them from the root of the
`trial_design_workflow` repository, which has their environment and the local sources;
using the skill does not need them.

```sh
uv run --locked python skill/ts-domain/scripts/check_reference.py \
  --pdf data/standards/local/sdTCG-v6.3-October-2026-FINAL.pdf \
  --ct data/standards/local/terminology/SDTM_CT_2026-09-25.xlsx \
  --codetable data/standards/local/ts-codetable/TS_Codetable_Mapping_2026-09-25.xlsx
```

Without the local sources the check still validates both files' structure and
tiers, and reports each unchecked source as a warning.

To rebuild the CT subset and country list (byte-identical for the same inputs):

```sh
uv run --locked python skill/ts-domain/scripts/build_ct_subset.py \
  --ct data/standards/local/terminology/SDTM_CT_2026-09-25.xlsx \
  --countries data/standards/local/iso-codes-v4.20.1/iso_3166-1.json
```

To rebuild the profile:

```sh
uv run --locked python tools/build_regulatory_profile.py \
  --pdf data/standards/local/sdTCG-v6.3-October-2026-FINAL.pdf \
  --ct data/standards/local/terminology/SDTM_CT_2026-09-25.xlsx \
  --output skill/ts-domain/reference/fda-sdtcg-v6.3-clinical.json
```
