# build_ts.py: inputs, rules and QC

```sh
uv run --locked --script <skill>/scripts/build_ts.py \
  --params work/params.json --config work/study_config.yaml \
  --text work/protocol.txt --output work/ts.xlsx [--xpt]
```

`<skill>` is the skill's folder: `skill/ts-domain` in the repository, or
`~/.claude/skills/ts-domain` when installed.

Exit 0 writes `ts.xlsx` (and `ts.xpt` with `--xpt`) and prints four lines: rows
written, Tier 1 coverage, quotes verified and the number of flags. Exit 2 prints
every input, quote and QC error as JSON and writes nothing. Re-running on the same files gives byte-identical output.

## params.json (written by Claude)

```json
{
  "schema_version": "1",
  "studyid": "ABC-123",
  "protocol": "protocol.pdf",
  "arms": ["Drug 10 mg", "Placebo"],
  "values": [
    {"tsparmcd": "TBLIND", "tsval": "DOUBLE BLIND", "status": "ok",
     "page": "12", "quote": "a randomized, double-blind study"},
    {"tsparmcd": "NARMS", "tsval": "2", "status": "derived", "rule": "two planned arms"},
    {"tsparmcd": "ADAPT", "tsval": "N", "status": "default", "rule": "protocol silent"},
    {"tsparmcd": "AGEMAX", "tsvalnf": "PINF", "status": "ok", "page": "5",
     "quote": "no upper age limit"},
    {"tsparmcd": "INDIC", "tsval": "Asthma", "status": "flag",
     "flag_reason": "two indications stated", "page": "2", "quote": "..."}
  ]
}
```

- One entry per TS row. `status`: `ok` needs `page` and `quote`; `derived` needs
  `rule`; `default` must equal the card's `default`; `flag` needs `flag_reason`.
- `tsval` is the submission value or text. Never supply TSVALCD for CT parameters;
  the script attaches it. Blanks at either end of a value are trimmed.
- Every `quote`, whatever the status, must be in `protocol.txt` (`--text`, written by
  `protocol_text.py`). Only whitespace and line breaks are normalized. `page` must name
  a page the quote is on: the printed number, or `PDF n`.
- External codes (UNII, SNOMED, MED-RT) go in `study_config.yaml`
  `external_codes`, or in `external_code` with `code_source` naming the exact
  lookup. Without a code the row is flagged.
- `TSVALNF` is allowed only where SDTMIG v3.4 gives the rule: AGEMAX `PINF`
  (Assumption 10, p.418) and INDIC `NA` for healthy volunteers (Assumptions 10 and 17).
- `arms` lists the planned arms; NARMS must equal their count.
- `tsgrpid` ties related rows (e.g. DOSE and DOSFRQ). DCUTDTC and DCUTDESC get
  `DCUT` automatically.

## study_config.yaml (optional)

Values a protocol cannot give: `studyid`, `sponsor_duns`, `regid`,
`fcntry`, `sstdtc`, `sendtc`, `dcutdtc`, `dcutdesc`, `actsub`, `ongosind`, `pipind`,
`pdpstind`, `sdtmver`, `sdtigver`, `sprefid`, `ctaug`, `fdatchsp`, `ct_release`,
`tier3` (elected Tier 3 parameters) and `external_codes`. A config value replaces
a protocol value for the same parameter. A missing config value for a Tier 1
parameter is a FLAG row, except SDTMVER/SDTIGVER, which use the card defaults
2.0/3.4. `dm_path` (deriving SSTDTC/ACTSUB from DM) is not implemented yet.

## Other CT releases

`ct_release` in `study_config.yaml` selects the CDISC SDTM CT release used for every
TSVALCD and TSVCDVER. 2026-09-25 is bundled. For any other release the script:

1. uses `~/.cache/ts-domain/ct/sdtm-ct-<release>.csv` if present and its sha256
   still matches the manifest beside it;
2. otherwise downloads the dated NCI EVS file
   (`.../ftp1/CDISC/SDTM/Archive/SDTM Terminology <release>.txt`), or reads the
   file given with `--ct-file` (a `.txt` or `.xlsx` NCI EVS/CDISC Library
   terminology file whose name or content states the release);
3. keeps only the codelists the cards use, caches the subset and a manifest
   (source, hashes, how the release was verified).

A codelist that the release does not have (e.g. a newer one) makes that
parameter a FLAG row instead of failing the build. If the download fails (no
network, firewall), the build stops with exit 2 and says where to get the file
for `--ct-file`. `TS_DOMAIN_CACHE` moves the cache; `TS_DOMAIN_CT_URL` (a URL
template with `{release}`) points to a company mirror. No model is involved.

## Output

- **TS**: STUDYID, DOMAIN, TSSEQ, TSGRPID, TSPARMCD, TSPARM, TSVAL, TSVAL1…n,
  TSVALNF, TSVALCD, TSVCDREF, TSVCDVER, sorted by TSPARMCD and TSSEQ. TSSEQ counts
  rows within a TSPARMCD in supplied order. Text over 200 characters is split
  between words (SDTMIG Assumption 4, p.418; §4.5.3.2, p.55). The boundary blank
  is dropped, so the parts rejoin with one space.
- **Notes**: TSPARMCD, TSSEQ, Status (`ok`, `derived`, `default`, `config`,
  `FLAG`), Page, Quote (≤ 200 characters), Rule, Flag reason. FLAG rows come first.
- **ts.xpt** (`--xpt`): SAS V5 transport, member TS, written by the script.

## QC

Errors stop the build: quote not in the protocol text (`QUOTE_NOT_FOUND`) or not on
the cited page (`QUOTE_PAGE`); invalid entry (`INVALID_INPUT`); unknown or non-elected parameter; value not in the
parameter's own codelist; code supplied for a CT parameter; malformed external
code; invalid ISO 8601 date or duration; non-numeric
count; TSVALNF without a rule; default that differs from the card; several
rows for a single-row parameter; duplicate values; NARMS ≠ number of arms; CT
release in config ≠ pinned release; missing STUDYID; text over 200 characters
with no word boundary.

FLAG rows are written: a Tier 1 parameter not supplied; a config value missing;
an external code not verified; a parameter without pinned response terminology;
ACTSUB above 1.5 × PLANSUB; PDSTIND = Y with AGEMIN ≥ P18Y; a required
dependent parameter missing (ADDON = Y → CURTRT; RANDOM = Y → RANDQT;
HLTSUBJI = N → TDIGRP; STYPE = INTERVENTIONAL → INTMODEL, INTTYPE, TRT);
anything Claude flagged. A randomized study without STRATFCT gets a note.
