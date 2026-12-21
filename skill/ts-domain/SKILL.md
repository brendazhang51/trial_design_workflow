---
name: ts-domain
description: Drafts the SDTM Trial Summary (TS) domain (TSPARMCD, TSVAL, TSVALCD) as ts.xlsx from a clinical study protocol PDF, with codes attached by scripts from CDISC CT, FDA sdTCG v6.3 Tier 1/2 parameters, a source for every value and a short list of rows that need a human. Use when a statistical programmer asks to create, draft or populate the TS dataset or trial summary parameters from a protocol.
---

# TS domain from a protocol

You read the protocol and choose each TS value. `scripts/build_ts.py` attaches every
code, formats and checks the rows and writes `ts.xlsx`. The result is a draft for
programmer review, never a submission-ready or validated dataset.

## Before you start

`<skill_dir>` is the folder that contains this file; find its absolute path first. The
`scripts/`, `reference/` and `templates/` paths below are inside it. Write outputs to the user's working folder,
never into the skill folder. Run the scripts with
[uv](https://docs.astral.sh/uv/) as shown; it installs their locked Python packages on
the first run. Without uv, create a virtual environment (Python 3.11 or later) in the
output folder, install `scripts/requirements.txt` into it, and replace
`uv run --locked --script` with that environment's `python`. If the packages cannot be
installed (no network), say so and stop.

1. Get the protocol PDF path, an optional `study_config.yaml`, and a **new** output
   folder (default `outputs/ts-<studyid>/`). The protocol must be a local file the
   user is allowed to use. Do not upload it or paste large parts of it anywhere.
2. Without a config, copy `templates/study_config.yaml` to the output folder, fill
   what the user tells you, and leave the rest `null`. Missing config values become
   flagged rows; do not ask about them one by one.
3. In the skill's development repository (`trial_design_workflow`), Study B
   (`data/source_documents/study_b_*`) is a held-out evaluation case. Do not run on
   it there unless the user explicitly says so.

## Steps

1. **Text.** `uv run --locked --script "<skill_dir>/scripts/protocol_text.py" --pdf "<protocol.pdf>" --output "<out>/protocol.txt"`.
   Each page starts with `=== PDF page n (printed p) ===`. Cite the printed page
   when there is one, otherwise `PDF n`.
   Then, when the protocol gives an NCT number, read its public record:
   `uv run --locked --script "<skill_dir>/scripts/registry.py" --nct <NCT number> --out "<out>/registry.json"`.
2. **Read by section.** Use the table of contents and `reference/sections.md` to
   find the synopsis, objectives/endpoints, design, eligibility, treatment and
   statistics sections. Read those, not the whole protocol.
3. **Fill `<out>/params.json`.** For every card in `reference/parameters.yaml` with
   tier 1, every tier 2 card whose condition holds, and every tier 3 card listed in
   the config `tier3`, follow the card's `guidance`. The format is in
   `reference/build.md`. List the planned arms in `arms`.
4. **Build.** `uv run --locked --script "<skill_dir>/scripts/build_ts.py" --params "<out>/params.json" --config "<out>/study_config.yaml" --text "<out>/protocol.txt" --output "<out>/ts.xlsx"`
   (add `--xpt` if asked).
5. **Fix once.** Exit 2 prints JSON errors. Correct `params.json` once (e.g. pick the
   CT submission value, fix an ISO 8601 duration) and rebuild. If it still fails,
   stop and report the errors. All errors are listed at once, so fix every one before
   rebuilding. For `QUOTE_NOT_FOUND`, copy the sentence again from protocol.txt; if
   the protocol does not say it, the value has no evidence, so drop the quote and
   flag the row. Never pick an unrelated sentence just to pass.
6. **Report** in four lines: rows written, Tier 1 coverage, quotes verified, number
   of flags. Then
   list each flag (parameter and reason) in one line each.

## Decision policy

Decide; don't ask. For each value use the first that applies:

1. **Explicit protocol statement** → `status: ok` with `page` and an exact `quote`
   (copied from protocol.txt, at most a sentence).
2. **Derivation rule** on the card (NARMS, PDSTIND, RANDQT) → `status: derived`
   with the `rule` you applied.
3. **Default rule** on the card (`default`: ADAPT, ADDON, EXTTIND, RDIND = N; SEXPOP =
   BOTH) when the protocol is silent → `status: default`.
4. **Flag** → `status: flag` with `flag_reason`, only when:
   - two protocol statements conflict (use the synopsis value and flag);
   - a value the protocol should give cannot be found;
   - an external code (UNII, SNOMED, MED-RT) is not in the config and cannot be
     verified by an exact lookup.

Tier 2 parameters are included only when their condition holds (FDA note on the
card: e.g. INTMODEL when STYPE = INTERVENTIONAL, ECG parameters only for QTc studies).

## Codes: never from memory

- Never write TSVALCD, TSVCDREF or TSVCDVER. For CT parameters give the CT
  submission value as `tsval`; the script finds the code in
  `reference/ct/sdtm-ct-2026-09-25.csv`. Search that file when unsure of the term
  (e.g. `QW` is not a CT term). When two terms fit, take the one whose preferred term
  matches the protocol's words: "once weekly" is `1 TIME PER WEEK` (Once Weekly), "every
  week" or "weekly" is `EVERY WEEK` (Weekly).
- External codes come from `study_config.yaml` `external_codes` or `sponsor_duns`.
  Only if web access is available may you look up a UNII, SNOMED CT or MED-RT code
  by **exact name match**, and then give `external_code` and `code_source` (the
  URL). Otherwise leave the code out; the row is flagged.
- Placebo comparator: COMPTRT `PLACEBO` with no code.
- `TSVALNF` only as the cards say: AGEMAX `PINF` when there is no upper age limit;
  INDIC `NA` for a healthy-volunteer study without an indication.

## Output

`ts.xlsx` with two sheets: **TS** (submission columns, SDTMIG v3.4 order) and
**Notes** (status, page, quote, rule and flag reason per row, flags first).
`params.json` is kept; rebuilding from it gives the identical workbook. Do not
claim the result is approved, validated, complete or submission-ready.
