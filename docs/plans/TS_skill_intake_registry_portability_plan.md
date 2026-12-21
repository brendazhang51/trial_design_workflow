# Plan: one-time intake, ClinicalTrials.gov sourcing, and a model-agnostic ts-domain skill

Repo: `brendazhang51/trial_design_workflow` · base `main` @ `a0f776f` · drafted 2026-12-21
Implementer: Claude Code. Read `AGENTS.md`, `skill/ts-domain/SKILL.md` and
`skill/ts-domain/reference/build.md` before changing code.

---

## 0. Goal

Today a programmer has to copy `study_config.yaml` and fill it by hand. After this plan:

- The programmer **never edits YAML**. They invoke the skill on a protocol, answer
  **one short round of questions** (or skip it), and get `ts.xlsx`.
- Facts that ClinicalTrials.gov holds (NCT ID, countries, actual enrollment, dates,
  status) are **fetched by a script**, not asked and not guessed.
- The programmer is asked only for **study rules** nobody else can know, and
  **uploads the dictionaries**: the CDISC CT file of the study and a SNOMED
  codelist. The skill never downloads CT or SNOMED (user decision 2026-12-21).
  Typed answers: SDTMIG/SDTM version, data cutoff, DUNS.
- The skill works in **Claude Code, Codex CLI and the ChatGPT desktop app** (open
  agent-skills format). Nothing in it depends on a Claude-only tool.
- The skill writes `study_config.yaml` itself, with the source of every value, so a
  second run of the same study asks nothing.

Principles that stay unchanged: every code comes from a pinned or verified file,
never from the model; no fuzzy matching of codes; a value that cannot be verified
becomes a FLAG row, never a guess; byte-identical output for identical inputs.

## 1. Work order (one PR per milestone, branch `intake-registry`)

| # | Milestone | Depends on |
|---|---|---|
| M0 | Apply the CT-release patch; remove its download path (upload only) | — |
| M1 | Fixes from the install/usage test (quote check etc.) | M0 |
| M2 | Model-agnostic skill (wording, paths, runner, install docs) | M1 |
| M3 | `registry.py`: ClinicalTrials.gov fetch + mapping + cross-check | M1 |
| M4 | Intake: `reference/intake.yaml` + `make_config.py` + SKILL.md step 0 | M3 |
| M5 | Source tracking in Notes; precedence rules | M4 |
| M6 | Uploaded dictionaries: SNOMED codelist (+ optional UNII / MED-RT lists) | M4 |
| M7 | End-to-end tests, docs, Codex run | all |

## M0 · Apply the CT-release work, upload only

The file `0001-ct-release-fetch.patch` (delivered with this plan) adds
`ts_fetch.py`: read a CDISC CT release file, verify which release it is, keep the
codelists the cards use, and cache the subset with a sha256 manifest; a codelist
missing from an older release makes that parameter a FLAG row. It also contains a
download path. **User decision 2026-12-21: CT is uploaded by the user, never
fetched.**

1. `git checkout -b intake-registry main && git am 0001-ct-release-fetch.patch`
2. Remove the download path: `URL_TEMPLATES`, `templates()`, `download()`,
   `TS_DOMAIN_CT_URL`, and the tests that use them. Rename `ts_fetch.py` →
   `ts_ct.py` (and `ensure_ct` → `load_ct`) so nothing suggests fetching.
3. Input: the uploaded file is given by `study_config.yaml` `ct_file` (written by
   `make_config.py`, M4) or `--ct-file`. Accept the NCI EVS / CDISC Library
   terminology layouts (`.txt` tab-delimited, `.xlsx` "Terminology" sheet). The
   release is taken from the file's own content when it states it, else from a
   date in the file name; if neither, ask the user for the release once (intake
   question) and record "release stated by user" in the manifest. A stated
   `ct_release` that contradicts the file is a QC error.
4. No upload → use the bundled release (2026-09-25) and say so in the summary and
   Notes.
5. Error messages must not mention downloading; they say which file to upload.

**Acceptance:** builds with an uploaded `.txt` and `.xlsx` (synthetic, in tests);
no network call anywhere in CT handling; all tests pass.

## M1 · Fixes found in the 2026-12-17 install and usage test

1. **Quote verification (most important).** `build_ts.py` never checks that a
   `status: ok` quote is in the protocol; a non-verbatim quote passed. Add
   `--text protocol.txt` (required when any value has `status: ok`). Match after
   collapsing whitespace (spaces, line breaks, hyphenation at line end) on both
   sides; also require the quote to be on the stated page. Failure is a QC error
   `QUOTE_NOT_FOUND`. Update SKILL.md and build.md commands.
2. `protocol_text.py` floods the console with pypdf "fontTools is required…"
   warnings. Add `fonttools` to its script dependencies (or lower the pypdf logger
   to ERROR); regenerate its lock file.
3. Printed-page detection misses common footers such as `- 3 -` and
   `Page 7` / `Document Page 7`. Extend the patterns; add tests.
4. Leading/trailing blanks in a `tsval` fail at the pydantic schema step, which
   hides all other QC errors. Report them as the existing `WHITESPACE` QC error
   instead, so one build lists every problem.
5. SKILL.md / cards: the DOSFRQ example "weekly is EVERY WEEK, not QW" is
   misleading — CT has both `EVERY WEEK` (C67069) and `1 TIME PER WEEK` (C64526,
   preferred term "Once Weekly"). Say: choose the term that matches the protocol
   wording; both are valid.
6. Card rules the user must confirm (see §5, D1–D2): ADAPT and LENGTH.

## M2 · Model-agnostic skill

The skill folder must work unchanged as an Agent Skill in Claude Code
(`~/.claude/skills/`), Codex CLI and the ChatGPT desktop app (`~/.agents/skills/`
or `<repo>/.agents/skills/`).

1. **Wording:** replace "Claude" with "the agent" in SKILL.md and reference files
   (keep it in README where it names the product being tested).
2. **Frontmatter:** keep only `name` and `description` in SKILL.md; no host-specific
   keys. Front-load trigger words in `description` (TS, Trial Summary, SDTM,
   protocol, TSPARMCD).
3. **Paths:** no hard-coded `~/.claude/skills/...` in SKILL.md or build.md. Refer to
   `<skill_dir>` = the folder containing SKILL.md, and tell the agent to resolve it.
4. **Runner:** keep `uv run --locked --script …` as the first choice. Add a fallback
   for hosts without uv: `python <skill_dir>/scripts/build_ts.py …` with
   `scripts/requirements.txt` (pinned to the versions in the lock files). Scripts
   must not assume uv-only behaviour.
5. **No host tools named.** SKILL.md never names AskUserQuestion or any other host
   tool; see M4 for how questions are asked.
6. **Network may be off** (ChatGPT sandbox, Codex default sandbox, company
   firewalls). The only network step is the registry (M3); it must fail into a
   clear offline route (`--registry-file`, or the affected rows become FLAG rows),
   never a crash and never a guess.
7. **README install section** for three hosts: Claude Code, Codex CLI, ChatGPT
   desktop. Say plainly which host was actually tested and on which OS.

**Acceptance:** `grep -ri claude skill/ts-domain` finds nothing host-specific; the
skill runs with plain `python` in a fresh venv from `requirements.txt`.

## M3 · `scripts/registry.py` (ClinicalTrials.gov API v2, no model)

```
registry.py --nct NCT04074161 --out work/registry.json
registry.py --org-id "NN9536-4576" --out work/registry.json   # when the protocol has no NCT
registry.py --registry-file saved.json --out work/registry.json  # offline: user-saved API JSON
```

1. Fetch `https://clinicaltrials.gov/api/v2/studies/{nct}` (JSON). For `--org-id`,
   search the API by the sponsor's protocol ID; accept only a single exact match on
   `orgStudyIdInfo.id` (or a secondary ID); otherwise report "not found / ambiguous".
   **Verify parameter and field names against the live API and its documentation
   before coding;** the field paths below are the expected ones.
2. Save the raw API response (`registry-raw.json`) and its sha256, the retrieval
   date and the record's last-update date, so the run is reproducible offline.
3. Write `registry.json`: proposed TS values, each with `source`
   (`ClinicalTrials.gov NCT…, field <path>, retrieved <date>`) and, where needed,
   a `flag` reason.

| TS | Registry field (expected path) | Rule |
|---|---|---|
| REGID | `identificationModule.nctId` (+ `secondaryIdInfos` of registry types such as EudraCT/CTIS) | use; DICTNAM per existing REGID rules |
| FCNTRY | unique `contactsLocationsModule.locations[].country` | map names to alpha-3 with the pinned ISO file; an unmapped name is a FLAG |
| ACTSUB | `designModule.enrollmentInfo.count` | only when `type = ACTUAL`; else omit (stays a config FLAG) |
| SENDTC | `statusModule.completionDateStruct` | only `type = ACTUAL` and a full date; else omit |
| SSTDTC | `statusModule.startDateStruct` | fallback only: use when ACTUAL and a full date, **always FLAG**: "registry start date is not the earliest informed-consent date (sdTCG); confirm with DM.RFICDTC" |
| ONGOSIND | `statusModule.overallStatus` + dates | with a data cutoff: Y if ACTUAL completion date > cutoff or no completion date; N otherwise. Without a cutoff: COMPLETED/TERMINATED/WITHDRAWN → N; RECRUITING/ACTIVE_NOT_RECRUITING/ENROLLING_BY_INVITATION/NOT_YET_RECRUITING → Y. Note the rule in Notes |

4. **Cross-checks (protocol vs registry).** Compare, after normalising, the
   protocol-derived values with: phase (`designModule.phases`), masking
   (`designInfo.maskingInfo.masking`), allocation (→ RANDOM), intervention model,
   planned enrollment (ESTIMATED count vs PLANSUB), min/max age, sex, healthy
   volunteers, lead sponsor name, number of arm groups (vs NARMS). A difference is
   **a note** in a new Notes column `Registry check` (e.g. "registry: PHASE2"), not
   a FLAG and not an override. Protocol stays the source for these.
5. Tests use a **real saved API response** for a public study (e.g. NCT04074161)
   committed under `tests/fixtures/registry/`, plus synthetic edge cases (no
   locations, ESTIMATED enrollment, month-only dates, unknown country name,
   ambiguous org-id search). No network in tests.

**Acceptance:** for the fixture study, REGID/FCNTRY/ACTSUB/SENDTC come from the
registry with sources; SSTDTC is flagged; cross-check notes appear only where the
fixture really differs.

## M4 · One-time intake and `make_config.py`

### 4.1 `reference/intake.yaml` (single source of truth for the questions)

Machine-readable so every host asks the same thing:

```yaml
- id: ct_file
  ask: "Upload the CDISC SDTM CT file for this study (NCI EVS/CDISC Library .txt or .xlsx; the release in define.xml)."
  default: skip → bundled CT 2026-09-25
  upload: true
- id: snomed_file
  ask: "Upload your SNOMED CT codelist for INDIC/TDIGRP (columns: term, concept ID, version), or skip."
  shows: the INDIC/TDIGRP terms found in the protocol
  default: skip → rows flagged
  upload: true
- id: sdtm_versions
  ask: "SDTMIG and SDTM versions?"
  default: {sdtigver: "3.4", sdtmver: "2.0"}
  options: ["3.4 / 2.0", "3.3 / 1.7"]
- id: data_cutoff_and_duns
  ask: "Data cutoff for this delivery (date + purpose), and the sponsor's D-U-N-S number — give either, or skip."
  default: no cutoff; DUNS flagged
```

An upload question accepts a file attached in the chat or a path in the working
folder. If the host cannot take files, the user can name the path in text.

Tier 3 elections, PIPIND and PDPSTIND are **not** asked: Tier 3 uses the default list
(or an existing config); PIPIND/PDPSTIND = N by a documented rule when AGEMIN ≥ P18Y,
otherwise FLAG.

### 4.2 SKILL.md step 0 (host-agnostic wording)

1. If `study_config.yaml` exists in the working/output folder: use it, ask nothing,
   and say "Using existing settings: CT …, SDTMIG …".
2. Otherwise first extract the protocol text, find the NCT ID (title page/synopsis),
   run `registry.py`, and read the protocol — so the questions can show what was
   found (e.g. the INDIC term that needs a SNOMED code).
3. Then ask the intake questions **once, in one turn**: "If your host offers a
   multiple-choice question tool, use it with the defaults pre-selected; otherwise
   send one message with the numbered questions and defaults, and accept a free-text
   reply such as 'CT 2025-03-28, no cutoff, codes later'." Never ask again in that
   run. A skipped or unanswered question takes its default.
4. If no NCT ID is found and the org-id search fails, add one question: "NCT ID?
   (skip to leave REGID/FCNTRY flagged)".

### 4.3 `scripts/make_config.py` (deterministic config writer)

The agent passes the answers as arguments; the script validates and writes YAML.
The model never writes `study_config.yaml` directly.

```
make_config.py --out work/study_config.yaml \
  --studyid ABC-123 --ct-file "uploads/SDTM Terminology 2025-03-28.txt" \
  --sdtigver 3.4 --sdtmver 2.0 [--snomed-file uploads/snomed_codes.xlsx] \
  [--cutoff-date 2026-06-30 --cutoff-desc "PRIMARY ANALYSIS"] [--duns 123456789] \
  [--registry work/registry.json] [--tier3 DOSE,DOSU,...]
```

- Validates every value (dates, versions against the CT codelists, DUNS 9 digits),
  checks that uploaded files exist and parse, and records each file's name, sha256
  and the CT release found in it.
- Merges registry values; writes a **comment on every line with its source**:
  `# user answer`, `# ClinicalTrials.gov NCT…, retrieved …`, `# default`, `# rule: …`.
- If a config already exists, only adds missing keys; never overwrites a user value.
- Uploaded files are referenced by path and hash; a later run with a changed file
  (hash differs) stops and says which file changed.
- Output is byte-stable for identical inputs (sorted keys, fixed comment format).
- Remove the "copy the template and fill it in" instructions from SKILL.md/README;
  keep `templates/study_config.yaml` only as documentation of the fields.

## M5 · Sources and precedence

1. Precedence for any value: **user answer > existing study_config.yaml > registry >
   protocol > rule/default**. A higher source replacing a lower one is recorded in
   Notes `Rule` ("registry value replaces protocol value …").
2. Notes `Status` gains `user` and `registry`; keep `ok`, `derived`, `default`,
   `config`, `FLAG`. Add the `Registry check` column (M3.4). Keep FLAG rows first.
3. The three-line summary adds one line: `Sources: protocol n, registry n, user n,
   default n`.

## M6 · Uploaded dictionaries (no lookups online)

1. **SNOMED (INDIC, TDIGRP).** `--snomed-file` / config `snomed_file`: `.csv` or
   `.xlsx` with columns for term, concept ID and (optional) version; detect columns
   by header names (`term`/`description`, `concept id`/`code`/`sctid`, `version`),
   and fail clearly if they cannot be found. Match the protocol term to the file
   **exactly after case/whitespace normalisation only**; one hit → TSVALCD =
   concept ID, TSVCDREF = `SNOMED`, TSVCDVER = version (file column or a version
   given in the intake answer). Zero or several hits → FLAG naming the term. The
   agent may choose which listed term matches the protocol meaning only if the
   file's term text appears in the protocol quote; otherwise FLAG.
2. Validate concept IDs with the existing SNOMED pattern in `EXTERNAL_REF`.
3. The same loader also accepts optional **UNII** (TRT/COMPTRT/CURTRT) and
   **MED-RT** (PCLAS) lists (`--unii-file`, `--medrt-file`), same rules. Not asked
   in the intake; documented for sponsors who keep such lists. No online lookups.
4. `external_codes` typed in config keep working and win over a file entry.
5. Tests: synthetic SNOMED/UNII lists, exact and normalised hits, ambiguity,
   missing term, bad column headers, bad concept ID.

## M7 · Tests, docs, real runs

1. Unit tests for every new script (no network). Keep all existing tests green;
   `ruff check` and `ruff format --check` clean.
2. End-to-end test: synthetic protocol text + saved registry fixture + a scripted
   set of intake answers → `make_config.py` → `build_ts.py --text …` → expected
   `ts.xlsx` (byte-stable).
3. Real runs (record results in README):
   - Claude Code on macOS with an uploaded CT file and a small SNOMED list: Study A
     (NCT04074161) and the public CDISC Pilot
     (`cdiscpilot01.pdf` from `cdisc-org/sdtm-adam-pilot-project`) — note it has no
     NCT, so it exercises the no-registry path.
   - **Codex CLI** with the skill in `~/.agents/skills/ts-domain`, same Study A run,
     to show the skill is model-agnostic. Record any differences.
4. Update README ("How to use" = one sentence + the question round), SKILL.md,
   build.md, known-limitations (registry start date ≠ consent date; network-off
   behaviour; which hosts were tested).

## 5. Decisions for the user (ask; do not guess)

- **D1 · ADAPT.** Proposed rule: Y when the protocol prospectively plans changes
  based on interim data (sample-size re-estimation, dropping arms for futility or
  efficacy, adaptive randomization). A safety-only DSMB that may stop the study is
  a stopping rule (STOPRULE), not adaptive. Confirm before changing the card.
- **D2 · LENGTH.** Proposed rule (current card): planned time per subject from
  screening to the last planned visit. The CDISC Pilot TS used treatment duration
  only. Confirm which convention to use.
- **D3 · Committing a real registry response** for NCT04074161 as a test fixture
  (public data). Confirm.

## 6. Out of scope

TA/TE/TV/TI; downloading CT or any dictionary; online SNOMED/UNII/MED-RT lookups; deriving SSTDTC/ACTSUB from SDTM DM
(`dm_path`) — keep as a later milestone; any web UI.

## 7. Kickoff prompt for Claude Code

```
Read AGENTS.md, skill/ts-domain/SKILL.md, skill/ts-domain/reference/build.md and
docs/plans/TS_skill_intake_registry_portability_plan.md in full.
Create branch intake-registry from main and apply 0001-ct-release-fetch.patch
with git am (it is in docs/plans/). Then work milestones M0–M7 in order, one PR each.
CT and SNOMED are uploaded by the user: remove the CT download path (M0), and add
no online lookups for any dictionary. The only network call is ClinicalTrials.gov
(M3): verify its API parameters and field names against the live API before coding
and tell me what you checked. Tests must not use the network. Never write a code from memory.
Stop and ask me on D1, D2 and D3. Run the full test suite and ruff before each PR.
```
