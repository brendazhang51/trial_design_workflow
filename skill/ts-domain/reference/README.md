# TS skill reference data

| File | What it holds | Built from |
| --- | --- | --- |
| `fda-sdtcg-v6.3-clinical.json` | The 63 rows of FDA sdTCG v6.3 Appendix B (clinical): 38 `Y` (Tier 1) and 25 `Conditional` (Tier 2), with the FDA notes verbatim, printed page (76–78) and PDF page index (88–90) | Local sdTCG v6.3 PDF (SHA-256 pinned) and NCI EVS SDTM CT 2026-09-25 for TSPARM labels |
| `parameters.yaml` | One card per TSPARMCD the skill handles: all Tier 1 and Tier 2, plus common Tier 3 (DOSE, DOSU, DOSFRQ, ROUTE, RANDOM, TINDTP) | Generated once by `tools/bootstrap_parameter_cards.py`, then hand-edited |

Every parameter not in Appendix B is Tier 3 and is produced only when the sponsor
elects it. A card's `codelist` is the response codelist named in the CDISC TS
codetable mapping 2026-09-25 (including its "Additional Response Codelists"
column). Cards never hold TSVALCD codes; the build script attaches them from the
pinned CT file.

Decisions recorded in the cards:

- `EGLEADPR` and `EGRDMETH` have no response codelist in the codetable, so they
  are `external` with dictionary `unselected`; a value for them is flagged, not coded.
- `THERAREA` has no response codelist in the codetable; it stays `text` until the
  skill plan §6 check is resolved in S2.
- `SDTMVER` defaults to `2.0` and `SDTIGVER` to `3.4` (user decision 2026-12-16).
  Both are submission values in their CT codelists (C160923, C160924).

## Check

```sh
uv run --locked python skill/ts-domain/scripts/check_reference.py \
  --pdf data/standards/local/sdTCG-v6.3-October-2026-FINAL.pdf \
  --ct data/standards/local/terminology/SDTM_CT_2026-09-25.xlsx \
  --codetable data/standards/local/ts-codetable/TS_Codetable_Mapping_2026-09-25.xlsx
```

Without the local sources the check still validates both files' structure and
tiers, and reports each unchecked source as a warning. To rebuild the profile:

```sh
uv run --locked python tools/build_regulatory_profile.py \
  --pdf data/standards/local/sdTCG-v6.3-October-2026-FINAL.pdf \
  --ct data/standards/local/terminology/SDTM_CT_2026-09-25.xlsx \
  --output skill/ts-domain/reference/fda-sdtcg-v6.3-clinical.json
```
